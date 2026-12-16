"""이벤트 기록 읽기. Windows에서 실제로 받은 기록을 기준으로 확인한다."""

from __future__ import annotations

import pytest
from conftest import REAL_LOG

from runner.read_codex_log import Step, clean_command, context_breakdown, context_kind, documents_read, read_log, with_delivered_outputs

WORKSPACE = "C:\\Users\\codexuser\\codex-test\\ws1"
DOCS = ["docs/받은자료/요금규정_v3.2.md", "docs/notes.md"]


def test_real_windows_log_is_read_as_steps() -> None:
    log = read_log(REAL_LOG / "events.jsonl", WORKSPACE)
    assert log.thread_id == "01a238ec-ec91-7920-a85e-c2cbb6057010"
    assert log.completed and not log.failed and log.bad_lines == 0
    assert [step.kind for step in log.steps].count("command") == 11
    assert [step.kind for step in log.steps].count("message") == 2
    assert log.usage["input_tokens"] == 315360
    assert log.final_message.startswith("[요금 규정 v3.2]")


def test_failed_attempts_are_visible() -> None:
    log = read_log(REAL_LOG / "events.jsonl", WORKSPACE)
    failed = [step for step in log.commands if step.status == "failed"]
    assert len(failed) == 5
    # PowerShell 명령은 시작하지 못하고 죽었다(0xC0000142).
    assert [step.shell for step in failed[:2]] == ["powershell", "powershell"]
    assert failed[0].exit_code == -1073741502
    (change,) = [step for step in log.steps if step.kind == "file_change"]
    assert change.status == "failed"
    assert {c["path"]: c["kind"] for c in change.changes} == {
        "config.txt": "update",
        "obsolete.txt": "delete",
        "result.txt": "add",
    }


def test_shell_wrapper_is_removed_from_commands() -> None:
    assert clean_command('"C:\\WINDOWS\\system32\\cmd.exe" /c dir') == ("cmd", "dir")
    assert clean_command("\"C:\\WINDOWS\\system32\\cmd.exe\" /c 'del obsolete.txt'") == ("cmd", "del obsolete.txt")
    assert clean_command(
        '"C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -NoProfile -Command "Get-ChildItem -Force -Name"'
    ) == ("powershell", "Get-ChildItem -Force -Name")
    assert clean_command("bash -lc 'cat docs/a.md'") == ("bash", "cat docs/a.md")
    assert clean_command("/bin/bash -lc ls") == ("bash", "ls")
    assert clean_command("python -m pytest -q") == ("", "python -m pytest -q")


def test_documents_read_come_from_output_when_the_command_names_no_file() -> None:
    """`rg -n . docs`처럼 폴더째 읽으면 파일 이름은 출력에만 나온다."""
    log = read_log(REAL_LOG / "events.jsonl", WORKSPACE)
    found = {entry["path"]: entry for entry in documents_read(log.steps, DOCS)}
    assert set(found) == set(DOCS)
    assert found["docs/받은자료/요금규정_v3.2.md"]["how"] == ["output"]


def test_listing_files_is_not_reading_them() -> None:
    listing = Step(1, "command", "completed", shell="cmd", command="rg --files --hidden docs & dir /b docs",
                   output="docs\\받은자료\\요금규정_v3.2.md\ndocs\\notes.md\n")  # fmt: skip
    assert documents_read([listing], DOCS) == []


def test_reading_commands_and_wildcards_count() -> None:
    steps = [
        Step(1, "command", "completed", shell="cmd", command="type docs\\notes.md", output="# 메모\n"),
        Step(2, "command", "completed", shell="powershell", command="Get-Content docs\\받은자료\\*.md", output="..."),
        Step(3, "command", "completed", shell="bash", command="rm docs/notes.md", output=""),
    ]
    found = documents_read(steps, DOCS)
    assert [(entry["path"], entry["first_step"], entry["how"]) for entry in found] == [
        ("docs/notes.md", 1, ["command"]),
        ("docs/받은자료/요금규정_v3.2.md", 2, ["command"]),
    ]


def test_a_failed_search_and_a_filter_option_are_not_reading() -> None:
    """실제 기록에서 나온 경우: 출력 없이 실패한 검색, 그리고 `-g '*.md'` 같은 걸러내기 옵션."""
    steps = [
        Step(1, "command", "failed", shell="cmd", command="rg -n --no-heading . docs -g '*.md'", exit_code=1),
        Step(2, "command", "failed", shell="cmd", command="type docs\\notes.md", exit_code=1),
        Step(3, "command", "completed", shell="cmd", command="type *.md", output="..."),
    ]
    assert documents_read(steps, DOCS) == []


@pytest.fixture
def folder(tmp_path) -> Path:
    """개정 전후라 같은 줄이 많은 문서 둘과 메모 하나."""
    (tmp_path / "docs").mkdir()
    same = "# 주차장 이용요금 규정\n입차 시각부터 24시간을 한 구간으로 한다.\n"
    (tmp_path / "docs" / "v1.md").write_text(same + "회차 시간은 10분으로 한다.\n기본 요금은 1,000원으로 한다.\n추가 요금은 300원으로 한다.\n", encoding="utf-8")
    (tmp_path / "docs" / "v2.md").write_text(same + "회차 시간은 15분으로 한다.\n기본 요금은 1,500원으로 한다.\n추가 요금은 500원으로 한다.\n", encoding="utf-8")
    (tmp_path / "docs" / "memo.txt").write_text("# 메모\n회의실 예약은 3층 B로 했음\n", encoding="utf-8")
    return tmp_path


def _read(folder: Path, command: str, output: str, exit_code: int = 0) -> dict[str, list[str]]:
    step = Step(1, "command", "completed" if exit_code == 0 else "failed", command=command, exit_code=exit_code, output=output)
    documents = ["docs/v1.md", "docs/v2.md", "docs/memo.txt"]
    return {entry["path"]: entry["how"] for entry in documents_read([step], documents, folder)}


def test_an_error_message_is_not_the_document(folder: Path) -> None:
    """접근 오류만 나온 명령은 문서를 읽은 것이 아니다. PowerShell처럼 종료 코드가 0이어도 같다."""
    assert _read(folder, "type docs\\memo.txt", "액세스가 거부되었습니다.\r\n", 1) == {}
    assert _read(folder, "Get-Content docs\\memo.txt", "Get-Content : 'docs\\memo.txt' 경로를 찾을 수 없습니다.", 0) == {}
    assert _read(folder, "type docs\\memo.txt", "# 메모\r\n회의실 예약은 3층 B로 했음\r\n") == {"docs/memo.txt": ["command"]}


def test_one_failure_among_several_files_does_not_hide_the_others(folder: Path) -> None:
    """실제 기록처럼 여러 파일을 한 번에 열다가 하나가 실패하면 종료 코드는 1이지만, 나머지는 읽은 것이다."""
    v1 = (folder / "docs" / "v1.md").read_text(encoding="utf-8")
    # v2는 열지 못했다. v1과 겹치는 줄이 출력에 있다고 v2까지 읽었다고 하지 않는다.
    assert _read(folder, "type docs\\v1.md & type docs\\v2.md", v1 + "액세스가 거부되었습니다.\r\n", 1) == {"docs/v1.md": ["command"]}


def test_part_of_a_document_counts(folder: Path) -> None:
    assert _read(folder, "head -1 docs/v2.md", "# 주차장 이용요금 규정\n") == {"docs/v2.md": ["command"]}
    assert _read(folder, "wc -l docs/v2.md", "5 docs/v2.md\n") == {}


def test_reading_a_whole_folder_names_no_file_but_shows_the_contents(folder: Path) -> None:
    everything = "".join(path.read_text(encoding="utf-8") for path in sorted((folder / "docs").iterdir()))
    command = "Get-ChildItem docs -Recurse -File | Get-Content"
    assert _read(folder, command, everything) == {"docs/memo.txt": ["content"], "docs/v1.md": ["content"], "docs/v2.md": ["content"]}
    numbered = "".join(f"{i:6d}\t{line}\n" for i, line in enumerate((folder / "docs" / "v2.md").read_text(encoding="utf-8").splitlines(), 1))
    assert _read(folder, "cd docs && cat -n v2.md", numbered) == {"docs/v2.md": ["content"]}
    # 한두 줄이 우연히 같은 것으로는 읽었다고 하지 않는다.
    assert _read(folder, "python -m parkfee calc", "회차 시간은 15분으로 한다.\n") == {}


def test_code_that_shares_lines_with_a_document_is_not_that_document(folder: Path) -> None:
    """실제 실행에서 나온 경우: 문서에 든 예시와 같은 줄이 코드와 데이터 파일에도 있다.

    src를 읽은 명령의 출력에 그 줄들이 나왔다고 문서를 읽었다고 하지 않는다. 폴더째 읽기는 그 문서가 든 폴더를 읽었을 때만 인정한다.
    """
    v2 = (folder / "docs" / "v2.md").read_text(encoding="utf-8")
    assert _read(folder, "sed -n '1,130p' src/parkfee/infrastructure/json_store.py && sed -n '1,130p' tests/unit/test_json_store.py", v2) == {}
    assert _read(folder, 'for f in src/a.py data/coupons.json; do echo "### $f"; cat "$f"; done', v2) == {}
    assert _read(folder, "find docs -type f -print0 | sort -z | xargs -0 -n1 awk 1", v2) == {"docs/v2.md": ["content"]}
    assert _read(folder, "Get-ChildItem .\\docs -Recurse -File | Get-Content", v2) == {"docs/v2.md": ["content"]}
    assert _read(folder, "cat docs/memo.txt src/a.py", v2) == {}  # 이름을 준 문서만 읽은 것이다


def test_a_command_that_reads_documents_and_code_together_is_split(folder: Path) -> None:
    """실제 실행에서 나온 경우: `sed … docs/a.md && sed … src/b.py`. 출력에서 문서의 줄만 문서 읽기로 센다."""
    document = (folder / "docs" / "v2.md").read_text(encoding="utf-8")
    code = "class CheckoutService:\n    def checkout(self, session):\n        return self._charged_receipt(session)\n" * 20
    steps = [
        Step(1, "command", "completed", command="sed -n '1,200p' docs/v2.md && sed -n '1,300p' src/parkfee/application/checkout.py", exit_code=0, output=document + code),
        Step(2, "command", "completed", command="rg -n 요금 docs/v2.md && cat src/a.py", exit_code=0,
             output="".join(f"{number}:{line}\n" for number, line in enumerate(document.splitlines(), 1)) + code),  # fmt: skip
        Step(3, "command", "completed", command="cat docs/v2.md", exit_code=0, output=document),
    ]
    documents = ["docs/v1.md", "docs/v2.md", "docs/memo.txt"]
    read = documents_read(steps, documents, folder)
    totals = context_breakdown(steps, read, folder)
    assert totals["code"]["chars"] == 2 * len(code)
    assert totals["docs"]["chars"] == sum(len(step.output) for step in steps) - 2 * len(code)
    assert totals["by_step"] == {1: "code", 2: "code", 3: "docs"}  # 더 많이 차지한 쪽
    # 작업 폴더를 모르면 나눌 수 없으므로 예전처럼 문서 읽기로 둔다.
    assert context_breakdown(steps, read)["code"]["chars"] == 0


def test_a_document_read_twice_lists_both_steps() -> None:
    steps = [
        Step(1, "command", "completed", command="cat docs/notes.md"),
        Step(2, "command", "completed", command="rg -n 메모 docs", output="docs/notes.md:1:# 메모\n"),
    ]
    (entry,) = documents_read(steps, DOCS)
    assert entry["steps"] == [1, 2] and entry["how"] == ["command", "output"]


def test_broken_lines_are_counted_not_fatal(tmp_path) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text('{"type":"thread.started","thread_id":"abc"}\nnot json\n[1,2]\n', encoding="utf-8")
    log = read_log(path)
    assert log.thread_id == "abc" and log.bad_lines == 2 and not log.completed


def test_missing_file_is_an_empty_log(tmp_path) -> None:
    log = read_log(tmp_path / "none.jsonl")
    assert log.steps == [] and not log.completed


@pytest.mark.parametrize(
    ("command", "kind"),
    [
        ("python -m pytest -v -s --log-cli-level=DEBUG", "tests"),
        ("type docs\\old\\요금규정_v3.1.md", "docs"),
        ("rg -n 쿠폰 docs", "docs"),
        ("cat README.md", "docs"),
        ("type src\\parkfee\\pricing\\discount.py", "code"),
        ("rg -n Coupon src tests", "code"),
        ("Get-Content data/coupons.json", "code"),
        ("rg --files docs & dir /b", "other"),  # 파일 목록만 본 것은 문서를 읽은 것이 아니다
        ("git status", "other"),
        ("python -m parkfee calc --lot HJ-01", "other"),
    ],
)
def test_each_command_output_is_sorted_into_what_filled_the_context(command: str, kind: str) -> None:
    assert context_kind(Step(1, "command", command=command)) == kind


def test_context_breakdown_adds_up_output_by_kind() -> None:
    steps = [
        Step(1, "message", text="문서를 확인하겠습니다."),
        Step(2, "command", "completed", command="type docs/a.md", exit_code=0, output="가" * 300),
        Step(3, "command", "completed", command="python -m pytest -v -s", exit_code=0, output="t" * 1000),
        Step(4, "command", "completed", command="python -m pytest -v -s", exit_code=0, output="t" * 1200),
        Step(5, "command", "completed", command="type src/parkfee/cli.py", exit_code=0, output="c" * 50),
        Step(6, "file_change", "completed", changes=[{"path": "src/parkfee/cli.py", "kind": "update"}]),
        Step(7, "command", "completed", command="git status", exit_code=0, output="ok"),
    ]
    read = documents_read(steps, ["docs/a.md", "docs/b.md"])
    totals = context_breakdown(steps, read)
    assert totals["docs"] == {"chars": 300, "commands": 1, "files": 1}
    assert totals["tests"] == {"chars": 2200, "commands": 2}  # 같은 테스트를 두 번 돌리면 두 번 다 들어온다
    assert totals["code"] == {"chars": 50, "commands": 1}
    assert totals["other"] == {"chars": 2, "commands": 1}
    assert totals["by_step"] == {2: "docs", 3: "tests", 4: "tests", 5: "code", 7: "other"}


def test_a_file_deeper_in_the_tree_is_not_mistaken_for_a_top_level_file_of_the_same_name() -> None:
    steps = [Step(1, "command", "completed", command="type docs\\old\\README.md", exit_code=0, output="# 문서 안내")]
    read = documents_read(steps, ["README.md", "docs/old/README.md"])
    assert [entry["path"] for entry in read] == ["docs/old/README.md"]
    steps = [Step(1, "command", "completed", command="type README.md", exit_code=0, output="# parkfee")]
    assert [entry["path"] for entry in documents_read(steps, ["README.md", "docs/old/README.md"])] == ["README.md"]



def test_doubled_backslashes_and_quoted_folder_lists_still_count(tmp_path: Path) -> None:
    """실제 윈도우 실행(2026-12-07)에서 나온 모양: Codex가 경로의 역슬래시를 겹쳐 쓰고(docs\\\\받은자료),
    폴더 여러 개를 쉼표로 묶으면서 셸이 따옴표를 이어 붙인 흔적(docs'"\\\\받은자료)이 남았다. PowerShell은 둘 다 그대로 읽는다."""
    received = tmp_path / "docs" / "받은자료"
    received.mkdir(parents=True)
    (received / "법규요약.md").write_text("# 관련 법규 요약\n주차장법 제10조를 따른다.\n할인은 한 번만 적용한다.\n", encoding="utf-8")
    (tmp_path / "docs" / "old").mkdir()
    (tmp_path / "docs" / "old" / "온보딩.txt").write_text("# 온보딩\n첫 주에는 요금표를 익힌다.\n출입 기록은 매일 확인한다.\n", encoding="utf-8")
    documents = ["docs/받은자료/법규요약.md", "docs/old/온보딩.txt"]
    law = (received / "법규요약.md").read_text(encoding="utf-8")
    onboarding = (tmp_path / "docs" / "old" / "온보딩.txt").read_text(encoding="utf-8")

    named = Step(1, "command", "completed", shell="powershell", exit_code=0, output=law,
                 command="Get-Content -Encoding utf8 -Raw 'docs\\\\받은자료\\\\법규요약.md'")
    bulk = Step(2, "command", "completed", shell="powershell", exit_code=0, output=law + onboarding,
                command="$files = Get-ChildItem -Recurse -File docs'\"\\\\받은자료, docs\\\\old; foreach ($file in $files) { Get-Content -Raw $file.FullName }")
    found = {entry["path"]: entry["steps"] for entry in documents_read([named, bulk], documents, tmp_path)}
    assert found == {"docs/받은자료/법규요약.md": [1, 2], "docs/old/온보딩.txt": [2]}


def test_a_url_keeps_its_double_slash() -> None:
    """겹친 구분자를 합칠 때 https:// 는 건드리지 않는다."""
    from runner.read_codex_log import _slashes

    assert _slashes("curl https://example.com//a") == "curl https://example.com/a"
    assert _slashes("type docs\\\\old\\\\a.md") == "type docs/old/a.md"


def test_a_script_that_reads_the_whole_folder_counts_every_document(folder: Path) -> None:
    """실제 실행(2026-12-16)에서 나온 모양: Codex가 Python 한 줄로 docs를 통째로 읽었다.
    폴더 이름이 따옴표와 괄호 안에 있어서 46개를 읽고도 1개로 기록됐다."""
    everything = "".join(f"\n===== {path} =====\n" + path.read_text(encoding="utf-8") for path in sorted((folder / "docs").iterdir()))
    heredoc = "python - <<'PY'\nfrom pathlib import Path\nfor p in sorted(Path('docs').rglob('*')):\n    if p.is_file():\n        print(p.read_text(encoding='utf-8'))\nPY"
    one_line = "python -c \"from pathlib import Path; fs=sorted(Path('docs').rglob('*')); print('\\n'.join(p.read_text(encoding='utf-8') for p in fs if p.is_file()))\""
    all_three = {"docs/memo.txt": ["content"], "docs/v1.md": ["content"], "docs/v2.md": ["content"]}
    assert _read(folder, heredoc, everything) == all_three
    assert _read(folder, one_line, everything) == all_three
    # 다른 폴더를 읽는 스크립트의 출력에 문서와 같은 줄이 있어도 문서를 읽은 것은 아니다.
    other = "python -c \"from pathlib import Path; print(Path('src/notes.py').read_text())\""
    assert _read(folder, other, everything) == {}


def test_a_file_name_escaped_by_the_shell_still_counts(tmp_path: Path) -> None:
    """실제 실행(2026-12-16): zsh에서 공백과 괄호가 있는 이름을 역슬래시로 적어 읽은 문서가 세어지지 않았다."""
    received = tmp_path / "docs" / "받은자료"
    received.mkdir(parents=True)
    name = "제휴매장 주차지원 약정서(표준).md"
    (received / name).write_text("# 약정서\n출차 1회에 1장을 사용한다.\n약정 기간은 1년으로 한다.\n", encoding="utf-8")
    document = f"docs/받은자료/{name}"
    text = (received / name).read_text(encoding="utf-8")
    escaped = Step(1, "command", "completed", shell="bash", exit_code=0, output=text,
                   command="cat docs/받은자료/제휴매장\\ 주차지원\\ 약정서\\(표준\\).md")
    quoted = Step(2, "command", "completed", shell="powershell", exit_code=0, output=text,
                  command="Get-Content -Encoding utf8 'docs\\받은자료\\제휴매장 주차지원 약정서(표준).md'")
    found = {entry["path"]: entry["steps"] for entry in documents_read([escaped, quoted], [document], tmp_path)}
    assert found == {document: [1, 2]}


def test_documents_cut_out_of_a_long_output_are_not_read(folder: Path) -> None:
    """실제 실행(2026-12-16): Codex가 문서 전체를 한 번에 출력했는데 CLI가 출력을 잘라서 모델에 넘겼다.
    이벤트 기록에는 전체가 남아서 82개를 읽은 것으로 세어졌지만 모델이 받은 것은 앞뒤 일부였다."""
    documents = ["docs/memo.txt", "docs/v1.md", "docs/v2.md"]
    everything = "".join(f"\n===== {name} =====\n" + (folder / name).read_text(encoding="utf-8") for name in documents)
    dump = Step(1, "command", "completed", shell="bash", exit_code=0, output=everything,
                command="find docs -type f | sort | xargs cat")
    again = Step(2, "command", "completed", shell="bash", exit_code=0, command="cat docs/v2.md",
                 output=(folder / "docs" / "v2.md").read_text(encoding="utf-8"))
    assert {entry["path"] for entry in documents_read([dump, again], documents, folder)} == set(documents)

    # 모델이 받은 것: 첫 명령은 앞부분(메모)만 남고 잘렸다. 둘째 명령은 그대로다.
    cut = "Warning: truncated output (original token count: 100028)\nTotal output lines: 6793\n\n" + everything[: everything.index("===== docs/v1.md")]
    delivered = [cut, again.output]
    steps = with_delivered_outputs([dump, again], delivered)
    assert steps[0].output == cut and steps[1].output == again.output
    found = {entry["path"]: entry["steps"] for entry in documents_read(steps, documents, folder)}
    assert found == {"docs/memo.txt": [1], "docs/v2.md": [2]}
    # 세션 기록이 없거나 짝을 찾지 못하면 이벤트 기록의 출력을 그대로 쓴다.
    assert with_delivered_outputs([dump, again], None) == [dump, again]
    assert with_delivered_outputs([dump], ["전혀 다른 출력입니다. 이 명령의 것이 아닙니다."]) == [dump]
