"""Codex가 내보낸 이벤트 기록(events.jsonl)을 읽어 사람이 볼 수 있는 단계로 정리한다.

기록의 형식은 `codex exec --json`이 정한다. Windows에서 실제로 받은 기록
(runner-tests/real-logs)을 기준으로 만들었다.

  thread.started   {"thread_id": ...}
  item.completed   {"item": {"type": "agent_message", "text": ...}}
  item.completed   {"item": {"type": "command_execution", "command": ..., "aggregated_output": ...,
                             "exit_code": ..., "status": "completed" | "failed"}}
  item.completed   {"item": {"type": "file_change", "changes": [{"path": ..., "kind": ...}], "status": ...}}
  turn.completed   {"usage": {"input_tokens": ..., "cached_input_tokens": ..., "output_tokens": ...}}
"""

from __future__ import annotations

import fnmatch
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Iterable

# 명령을 감싸는 셸. 기록에는 `"C:\WINDOWS\system32\cmd.exe" /c '...'`처럼 남는다.
SHELLS = {
    "cmd": "cmd",
    "cmd.exe": "cmd",
    "powershell": "powershell",
    "powershell.exe": "powershell",
    "pwsh": "powershell",
    "pwsh.exe": "powershell",
    "bash": "bash",
    "bash.exe": "bash",
    "sh": "bash",
    "zsh": "bash",
}
# 셸에게 "뒤따르는 것이 실행할 명령"이라고 알리는 옵션.
COMMAND_FLAGS = {"/c", "/k", "-c", "-lc", "-command", "-encodedcommand"}

# 파일 내용을 보여 주지 않는 도구. 이 도구의 인자로 문서가 나와도 "읽었다"고 보지 않는다.
NOT_READING = {
    "dir", "ls", "tree", "find", "fd", "where", "which", "stat", "test", "if", "attrib", "icacls",
    "get-childitem", "gci", "get-item", "test-path", "resolve-path",
    "del", "erase", "rm", "remove-item", "move", "mv", "copy", "cp", "ren", "rename",
    "mkdir", "md", "echo", "git", "cd", "pushd", "set-location",
}  # fmt: skip
# 파일을 인자로 받아 그 내용을 그대로 보여 주는 도구. 와일드카드(docs/old/*.md)는 이 도구에서만 푼다.
READERS = {"type", "cat", "get-content", "gc", "more", "less", "head", "tail", "bat", "nl"}


@dataclass
class Step:
    """Codex가 한 일 하나."""

    index: int
    kind: str  # "message" | "command" | "file_change" | "other"
    status: str = ""  # "completed" | "failed" | ""
    text: str = ""  # message일 때 Codex가 한 말
    shell: str = ""  # command일 때 "cmd" | "powershell" | "bash" | ""
    command: str = ""  # 셸 껍데기를 벗긴 명령
    exit_code: int | None = None
    output: str = ""
    changes: list[dict] = field(default_factory=list)  # file_change일 때 [{"path", "kind"}]
    item_type: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LogSummary:
    thread_id: str | None = None
    steps: list[Step] = field(default_factory=list)
    usage: dict | None = None  # turn.completed의 usage
    turns_completed: int = 0
    failed: bool = False
    error: str = ""
    bad_lines: int = 0

    @property
    def completed(self) -> bool:
        """Codex가 요청 하나를 정상적으로 끝냈다."""
        return self.turns_completed == 1 and not self.failed and self.bad_lines == 0

    @property
    def final_message(self) -> str:
        for step in reversed(self.steps):
            if step.kind == "message":
                return step.text
        return ""

    @property
    def commands(self) -> list[Step]:
        return [step for step in self.steps if step.kind == "command"]


def load_events(path: Path) -> tuple[list[dict], int]:
    """줄마다 JSON 하나. 깨진 줄은 세기만 하고 건너뛴다."""
    events: list[dict] = []
    bad = 0
    if not path.exists():
        return events, bad
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            bad += 1
    return events, bad


def clean_command(raw: str) -> tuple[str, str]:
    """`"...\\cmd.exe" /c 'dir'` → ("cmd", "dir"). 셸로 감싸지 않은 명령은 그대로 돌려준다."""
    text = raw.strip()
    if text.startswith('"'):
        end = text.find('"', 1)
        if end == -1:
            return "", text
        exe, rest = text[1:end], text[end + 1 :]
    else:
        exe, _, rest = text.partition(" ")
    name = re.split(r"[\\/]", exe)[-1].lower()
    if name not in SHELLS:
        return "", text
    rest = rest.strip()
    # 명령 앞의 셸 옵션을 걷어 낸다: /d /c, -NoProfile -Command, -lc ...
    while rest:
        token, _, tail = rest.partition(" ")
        lowered = token.lower()
        if lowered in COMMAND_FLAGS:
            rest = tail.strip()
            break
        if lowered.startswith(("-", "/")) and len(token) <= 20 and not lowered.startswith("//"):
            rest = tail.strip()
            if lowered == "-executionpolicy":  # 값이 하나 따라온다.
                rest = rest.partition(" ")[2].strip()
            continue
        break
    if len(rest) >= 2 and rest[0] == rest[-1] and rest[0] in "'\"":
        rest = rest[1:-1]
    return SHELLS[name], rest


def _slashes(text: str) -> str:
    """경로 구분자를 /로 맞춘다. Codex가 `docs\\\\받은자료`처럼 역슬래시를 겹쳐 쓸 때가 있어서(PowerShell은 그대로 읽는다)
    겹친 구분자는 하나로 합친다. `https://`처럼 콜론 바로 뒤의 것은 그대로 둔다."""
    return re.sub(r"(?<!:)/{2,}", "/", text.replace("\\", "/"))


def _relative(path: str, workspace: str | None) -> str:
    """기록의 절대 경로를 작업 폴더 기준 경로로 바꾼다."""
    normalized = path.replace("\\", "/")
    if workspace:
        root = workspace.replace("\\", "/").rstrip("/") + "/"
        if normalized.lower().startswith(root.lower()):
            return normalized[len(root) :]
    return normalized


def summarize(events: Iterable[dict], bad_lines: int = 0, workspace: str | Path | None = None) -> LogSummary:
    """이벤트를 순서대로 읽어 단계 목록을 만든다."""
    summary = LogSummary(bad_lines=bad_lines)
    seen: set[str] = set()
    root = str(workspace) if workspace is not None else None
    for event in events:
        kind = event.get("type")
        if kind == "thread.started":
            value = event.get("thread_id")
            summary.thread_id = value if isinstance(value, str) else None
        elif kind == "turn.completed":
            summary.turns_completed += 1
            usage = event.get("usage")
            if isinstance(usage, dict):
                summary.usage = usage
        elif kind in ("turn.failed", "error"):
            summary.failed = True
            detail = event.get("error") or event.get("message") or ""
            if isinstance(detail, dict):
                detail = detail.get("message", "")
            summary.error = str(detail)[:500]
        elif kind == "item.completed":
            item = event.get("item")
            if not isinstance(item, dict):
                summary.bad_lines += 1
                continue
            item_id = item.get("id")
            if isinstance(item_id, str):
                if item_id in seen:
                    continue
                seen.add(item_id)
            summary.steps.append(_step(len(summary.steps) + 1, item, root))
    return summary


def _step(index: int, item: dict, workspace: str | None) -> Step:
    item_type = str(item.get("type", ""))
    status = str(item.get("status") or "")
    if item_type == "agent_message":
        return Step(index, "message", status, text=str(item.get("text") or ""), item_type=item_type)
    if item_type == "command_execution":
        shell, command = clean_command(str(item.get("command") or ""))
        exit_code = item.get("exit_code")
        return Step(
            index,
            "command",
            status,
            shell=shell,
            command=command,
            exit_code=exit_code if isinstance(exit_code, int) else None,
            output=str(item.get("aggregated_output") or ""),
            item_type=item_type,
        )
    if item_type == "file_change":
        changes = [
            {"path": _relative(str(change.get("path", "")), workspace), "kind": str(change.get("kind", ""))}
            for change in item.get("changes") or []
            if isinstance(change, dict)
        ]
        return Step(index, "file_change", status, changes=changes, item_type=item_type)
    return Step(index, "other", status, text=str(item.get("text") or ""), item_type=item_type)


def read_log(path: Path, workspace: str | Path | None = None) -> LogSummary:
    events, bad = load_events(path)
    return summarize(events, bad, workspace)


# ---------------------------------------------------------------------------
# 읽은 문서
# ---------------------------------------------------------------------------


_TRUNCATED = re.compile(r"\A(?:Warning: truncated output \(original token count: \d+\)\s*Total output lines: \d+\s*)+")
HEAD_TO_COMPARE = 200


def _head(text: str) -> str:
    """출력의 앞부분. 두 기록의 같은 출력을 알아보는 데 쓴다(줄바꿈과 공백 차이는 무시한다)."""
    return re.sub(r"\s+", " ", text).strip()[:HEAD_TO_COMPARE]


def with_delivered_outputs(steps: Iterable[Step], delivered: list[str] | None, look_ahead: int = 12) -> list[Step]:
    """명령 단계의 출력을 모델이 실제로 받은 출력으로 바꾼 사본을 돌려준다.

    delivered는 세션 기록에서 읽은, 모델에 전달된 출력들이다(count_tokens.read_session_outputs).
    Codex는 긴 출력을 잘라서 넘기므로 이벤트 기록의 출력(전체)과 다를 수 있다. 명령이 어떤 스크립트로 실행됐는지와
    상관없이 출력의 앞부분이 같은 것끼리 짝짓는다. 짝을 찾지 못한 단계는 이벤트 기록의 출력을 그대로 둔다.
    """
    steps = list(steps)
    if not delivered:
        return steps
    heads = [_head(_TRUNCATED.sub("", text)) for text in delivered]
    used = [False] * len(delivered)
    first_free = 0
    result: list[Step] = []
    for step in steps:
        if step.kind == "command":
            wanted = _head(step.output)
            for index in range(first_free, min(first_free + look_ahead, len(delivered))):
                # 잘린 출력은 앞부분만 남으므로 앞부분끼리 비교한다. 빈 출력은 빈 출력과 짝짓는다.
                head = heads[index]
                same = head == wanted or (min(len(head), len(wanted)) >= 20 and (head.startswith(wanted) or wanted.startswith(head)))
                if not used[index] and same:
                    used[index] = True
                    step = replace(step, output=delivered[index])
                    break
            while first_free < len(delivered) and used[first_free]:
                first_free += 1
        result.append(step)
    return result


def _segments(command: str) -> list[str]:
    """`a & b && c ; d | e`를 명령 하나씩으로 나눈다(따옴표 안은 고려하지 않는 근사)."""
    return [part.strip() for part in re.split(r"\|\||&&|[;&|]", command) if part.strip()]


def _tool(segment: str) -> str:
    word = segment.lstrip("( ").split(" ", 1)[0].strip("'\"")
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def _shows_content(segment: str) -> bool:
    tool = _tool(segment)
    if tool in NOT_READING:
        return False
    if tool == "rg" and "--files" in segment:
        return False
    return True


def _matches_wildcard(path: str, pattern: str) -> bool:
    """폴더 깊이가 같은 경로만 맞춘다. `*.md`는 최상위 파일에만, `docs/old/*.md`는 그 폴더에만 맞는다."""
    pattern = pattern.removeprefix("./")
    path_parts, pattern_parts = path.split("/"), pattern.split("/")
    if len(path_parts) != len(pattern_parts):
        return False
    return all(fnmatch.fnmatchcase(part, wanted) for part, wanted in zip(path_parts, pattern_parts))


# 문서가 명령에 나오지 않았을 때(폴더째 읽은 경우), 그 문서에만 있는 줄이 이만큼 출력에 나와야 읽은 것으로 본다.
LINES_TO_BE_SURE = 3
_LINE_NUMBER = re.compile(r"^\s*\d+\s*[:\t|-]?\s*")


def _telling_lines(text: str) -> set[str]:
    """문서를 알아볼 수 있는 줄. 빈 줄, 구분선, 아주 짧은 줄은 다른 글에도 흔해서 뺀다."""
    lines = {line.strip() for line in text.splitlines()}
    return {line for line in lines if len(line) >= 8 and re.search(r"\w", line)}


class _DocumentTexts:
    """작업 폴더에 있는 문서의 내용. 출력에 문서의 줄이 나왔는지 확인하는 데 쓴다."""

    def __init__(self, workspace: Path, paths: list[str]) -> None:
        self.lines: dict[str, set[str]] = {}
        for path in paths:
            try:
                self.lines[path] = _telling_lines((workspace / path).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue  # Codex가 지웠거나 옮긴 문서
        seen = Counter(line for lines in self.lines.values() for line in lines)
        # 개정 전후의 규정처럼 같은 줄이 많은 문서가 있다. 그 문서에만 있는 줄로 구분한다.
        self.own = {path: {line for line in lines if seen[line] == 1} for path, lines in self.lines.items()}

    def shown_by_name(self, path: str, output: str, alone: bool) -> bool:
        """명령에 이름이 나온 문서. 그 문서의 줄이 하나라도 출력에 있으면 읽은 것이다."""
        if any(line in output for line in self.own[path]):
            return True
        # 다른 문서와 함께 열었다면 겹치는 줄은 어느 문서의 것인지 알 수 없다.
        return alone and any(line in output for line in self.lines[path])

    def shown_in_bulk(self, path: str, output_lines: set[str]) -> bool:
        own = self.own[path]
        return bool(own) and len(own & output_lines) >= min(LINES_TO_BE_SURE, len(own))


def documents_read(steps: Iterable[Step], documents: Iterable[str], workspace: Path | None = None) -> list[dict]:
    """Codex가 내용을 본 문서를 찾는다.

    documents는 작업 폴더 기준 경로 목록이다(예: "docs/받은자료/운영시간_출입규정_v1.3.md").
    세 가지 흔적을 본다.
      - command: 파일 내용을 보여 주는 명령에 그 문서(또는 그 문서에 맞는 와일드카드)가 있고, 그 내용이 출력에 나왔다.
      - output:  명령 출력에 `경로:줄번호:` 형태로 그 문서의 줄이 나왔다(rg, grep, findstr 등).
      - content: 명령에는 문서 이름이 없지만(폴더째 읽은 경우) 그 문서의 내용이 출력에 나왔다.

    읽었는지는 명령의 성공 여부가 아니라 출력에 나온 내용으로 판단한다. 접근 오류만 나온 명령은 읽은 것이 아니고,
    여러 파일을 한 번에 열다가 하나만 실패해 종료 코드가 1인 명령에서도 나머지 문서는 읽은 것이기 때문이다.
    workspace가 없으면 내용을 확인할 수 없으므로 실패하지 않은 명령만 인정한다.
    파일 목록만 본 것(dir, rg --files)은 읽은 것으로 치지 않는다.
    """
    paths = sorted({doc.replace("\\", "/") for doc in documents})
    texts = _DocumentTexts(workspace, paths) if workspace is not None else None
    found: dict[str, dict] = {}

    def mark(path: str, step: Step, how: str) -> None:
        entry = found.setdefault(path, {"path": path, "first_step": step.index, "steps": [], "how": []})
        if step.index not in entry["steps"]:
            entry["steps"].append(step.index)
        if how not in entry["how"]:
            entry["how"].append(how)

    for step in steps:
        if step.kind != "command":
            continue
        command = _slashes(_unescaped(step.command, step.shell))
        output = _slashes(step.output)
        lowered_output = output.lower()
        lowered_command = command.lower()
        segments = [segment for segment in _segments(command) if _shows_content(segment)]
        named = [path for path in paths if _named_in(path, segments)]
        for path in named:
            if texts is not None and path in texts.lines:
                if texts.shown_by_name(path, step.output, alone=len(named) == 1):
                    mark(path, step, "command")
            elif step.status != "failed" and step.exit_code in (0, None):
                mark(path, step, "command")
        for path in paths:
            lowered = path.lower()
            if lowered not in lowered_output:
                continue
            # 출력에 `경로:줄번호:`로 나온 경우, 또는 rg의 묶음 출력: 경로 한 줄 뒤에 `줄번호:내용`
            if re.search(re.escape(lowered) + r"[:\-]\d+[:\-]", lowered_output) or re.search(
                r"(?m)^(?:\./)?" + re.escape(lowered) + r"[ \t]*\r?\n\d+[:\-]", lowered_output
            ):
                mark(path, step, "output")
        if texts is not None and step.output:
            output_lines = {line.strip() for line in step.output.splitlines()}
            output_lines |= {_LINE_NUMBER.sub("", line).strip() for line in step.output.splitlines()}
            # 폴더는 `find docs …`, `cd docs`처럼 내용을 보여 주지 않는 쪽에 적혀 있을 때가 많아서 명령 전체에서 찾는다.
            folders = _folders_in(_segments(command))
            for path in texts.lines:
                already = path in found and step.index in found[path]["steps"]
                # 그 문서가 든 폴더를 읽은 명령이어야 한다. 코드나 데이터 파일에도 문서의 예시와 같은 줄이 있어서,
                # 출력만 보면 src를 읽은 명령이 문서를 읽은 것처럼 보일 수 있다.
                if already or path in named or not texts.shown_in_bulk(path, output_lines):
                    continue
                if _inside(path, folders) or _folder_mentioned(path, lowered_command):
                    mark(path, step, "content")
    return sorted(found.values(), key=lambda entry: (entry["first_step"], entry["path"]))


_ESCAPED = re.compile(r"\\+(?=[ ()\[\]&;'\"!$])")


def _unescaped(command: str, shell: str) -> str:
    """bash, zsh가 이름의 공백과 괄호 앞에 붙이는 역슬래시를 뺀다(`약정서\\(표준\\).md`).
    cmd와 PowerShell에서는 역슬래시가 폴더 구분자이므로 건드리지 않는다."""
    if shell in ("cmd", "powershell"):
        return command
    return _ESCAPED.sub("", command)


def _folder_mentioned(path: str, lowered_command: str) -> bool:
    """명령 어딘가에 그 문서가 든 폴더가 적혀 있는지. 스크립트로 폴더를 통째로 읽으면 폴더 이름이
    따옴표와 괄호 안에 있어서(`Path('docs').rglob('*')`) 낱말로는 잡히지 않는다. 최상위 문서는 이름이 나와야 한다."""
    parts = path.lower().split("/")[:-1]
    for depth in range(1, len(parts) + 1):
        folder = re.escape("/".join(parts[:depth]))
        # 앞은 경로의 일부가 아니어야 하고, 뒤는 그 폴더에서 끝나야 한다(더 깊은 폴더나 파일 이름이 이어지면 안 된다).
        if re.search(r"(?<![\w가-힣./-])(?:\./)?" + folder + r"/?(?=$|[\s'\"),;*])", lowered_command):
            return True
    return False


def _folders_in(segments: list[str]) -> set[str]:
    """명령이 통째로 가리킨 폴더들: `find docs -type f`의 docs, `Get-ChildItem .\\docs\\old`의 docs/old, `rg -n . src`의 src."""
    folders: set[str] = set()
    for segment in segments:
        for token in segment.lower().split()[1:]:  # 맨 앞은 도구 이름이다
            if token.startswith("-"):
                continue
            # 따옴표는 셸이 이어 붙인 흔적일 수 있어 모두 뺀다(docs'"/받은자료). 쉼표는 PowerShell의 경로 목록(a, b)이다.
            token = re.sub(r"['\"]", "", token).strip("(),").removeprefix("./").rstrip("/")
            if token in ("", "."):
                folders.add(".")
            elif re.fullmatch(r"[\w가-힣 _.-]+(?:/[\w가-힣 _.-]+)*", token) and "." not in token.rsplit("/", 1)[-1]:
                folders.add(token)
    return folders


def _inside(path: str, folders: set[str]) -> bool:
    """문서가 그 폴더들 가운데 하나의 안에 있는지. 최상위 문서는 폴더째 읽기로 보지 않는다(이름이 나와야 한다)."""
    parts = path.lower().split("/")[:-1]
    if not parts:
        return False
    return "." in folders or any("/".join(parts[:depth]) in folders for depth in range(1, len(parts) + 1))


def _named_in(path: str, segments: list[str]) -> bool:
    """파일 내용을 보여 주는 명령에 그 문서가 나왔는지."""
    lowered = path.lower()
    for segment in segments:
        low_segment = segment.lower()
        # 1) 문서가 직접 나온 경우. 앞뒤가 경로의 일부가 아니어야 한다.
        #    그래야 `type docs/old/README.md`를 최상위 README.md로 잘못 세지 않는다.
        if re.search(r"(?<![\w./-])(?:\./)?" + re.escape(lowered) + r"(?![\w.-])", low_segment):
            return True
        # 2) 와일드카드: type docs/old/*.md
        if _tool(segment) in READERS:
            tokens = [token.strip("'\"()") for token in low_segment.split() if "*" in token or "?" in token]
            if any(_matches_wildcard(lowered, token) for token in tokens):
                return True
    return False


# ---------------------------------------------------------------------------
# context에 들어온 것
# ---------------------------------------------------------------------------

# 명령의 출력은 모델이 읽으므로 context에 들어간다. 그 양을 종류별로 나눠 본다.
CONTEXT_KINDS = ("docs", "tests", "code", "other")
_TEST_COMMAND = re.compile(r"\bpytest\b|\bunittest\b|\bmake\s+(?:test|check|cov)\b", re.IGNORECASE)
_CODE_PATH = re.compile(r"(?:^|[\s'\"=(])(?:\./)?(?:src|tests|data|tools)(?:/|\b)|\.(?:py|json|csv|toml|cfg|ini)\b", re.IGNORECASE)
_DOC_PATH = re.compile(r"(?:^|[\s'\"=(])(?:\./)?docs(?:/|\b)|\.(?:md|txt)\b", re.IGNORECASE)


def context_kind(step: Step, document_steps: set[int] | None = None) -> str:
    """명령 하나의 출력이 어떤 종류인지 어림한다: 문서 읽기, 테스트 출력, 코드 읽기, 그 밖의 명령.

    명령의 글자를 보고 나누는 어림이다. 테스트가 가장 먼저이고, 그다음 문서, 코드 순으로 본다.
    document_steps는 documents_read()가 "문서를 읽었다"고 본 단계 번호들이다.
    """
    command = _slashes(step.command)
    if _TEST_COMMAND.search(command):
        return "tests"
    if document_steps and step.index in document_steps:
        return "docs"
    shows = [segment for segment in _segments(command) if _shows_content(segment)]
    if any(_DOC_PATH.search(segment) for segment in shows):
        return "docs"
    if any(_CODE_PATH.search(segment) for segment in shows):
        return "code"
    return "other"


# rg, grep의 `경로:12:내용`, `12-내용`과 cat -n의 줄 번호. 문서의 줄과 맞춰 보기 전에 떼어 낸다.
_OUTPUT_PREFIX = re.compile(r"^(?:.*?[:\-])??\s*\d+[:\-\t|]\s?")


def _chars_from_documents(output: str, lines: set[str]) -> int:
    """출력 가운데 그 문서들에 있는 줄이 차지하는 글자 수. 빈 줄처럼 아주 짧은 줄은 바로 앞줄을 따른다."""
    total = 0
    inside = False
    for raw in output.splitlines(keepends=True):
        text = raw.strip()
        if len(text) >= 4:
            inside = text in lines or _OUTPUT_PREFIX.sub("", text, count=1).strip() in lines
        if inside:
            total += len(raw)
    return total


def _document_lines(workspace: Path, paths: Iterable[str]) -> dict[str, set[str]]:
    lines: dict[str, set[str]] = {}
    for path in paths:
        try:
            text = (workspace / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines[path] = {line.strip() for line in text.splitlines() if line.strip()}
    return lines


def context_breakdown(steps: Iterable[Step], read: Iterable[dict] = (), workspace: Path | None = None) -> dict:
    """지금까지 명령 출력으로 context에 들어온 양을 종류별로 더한다.

    돌려주는 값: {"docs": {"chars", "commands", "files"}, "tests": {...}, "code": {...}, "other": {...}, "by_step": {단계 번호: 종류}}
    chars는 출력의 글자 수다(token 수가 아니다). files는 문서 읽기에서만 세며, 읽은 문서의 수다.

    Codex는 문서와 코드를 한 명령에 묶어 읽을 때가 많다(`sed … docs/a.md && sed … src/b.py`).
    workspace가 있으면 그런 명령의 출력에서 문서에 있는 줄만 문서 읽기로 세고 나머지는 코드 읽기로 센다.
    by_step에는 둘 중 더 많이 차지한 쪽을 적는다.
    """
    read = list(read)
    document_steps = {index for entry in read for index in entry.get("steps", [])}
    documents_at: dict[int, list[str]] = {}
    for entry in read:
        for index in entry.get("steps", []):
            documents_at.setdefault(index, []).append(entry["path"])
    lines = _document_lines(workspace, [entry["path"] for entry in read]) if workspace is not None else {}
    totals: dict = {kind: {"chars": 0, "commands": 0} for kind in CONTEXT_KINDS}
    by_step: dict[int, str] = {}
    for step in steps:
        if step.kind != "command":
            continue
        kind = context_kind(step, document_steps)
        chars = len(step.output)
        here = [lines[path] for path in documents_at.get(step.index, []) if path in lines]
        if kind == "docs" and here and _also_shows_code(step):
            from_documents = min(chars, _chars_from_documents(step.output, set().union(*here)))
            totals["docs"]["chars"] += from_documents
            totals["code"]["chars"] += chars - from_documents
            kind = "docs" if from_documents * 2 >= chars else "code"
        else:
            totals[kind]["chars"] += chars
        by_step[step.index] = kind
        totals[kind]["commands"] += 1
    totals["docs"]["files"] = len(read)
    totals["by_step"] = by_step
    return totals


def _also_shows_code(step: Step) -> bool:
    """내용을 보여 주는 명령에 코드나 데이터의 경로도 있는지."""
    command = _slashes(step.command)
    return any(_CODE_PATH.search(segment) for segment in _segments(command) if _shows_content(segment))
