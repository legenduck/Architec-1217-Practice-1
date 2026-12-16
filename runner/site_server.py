"""로컬 사이트 서버: 화면을 띄우고, 실행 요청을 받고, 진행 상황을 넘긴다.

이 PC 안에서만 접속된다(127.0.0.1). 화면은 외부의 글꼴이나 스크립트를 부르지 않는다.
바깥으로 나가는 연결은 하나뿐이다: 수강생이 리더보드에서 강사 PC의 주소를 넣었을 때 그 서버에 다녀온다(runner/leaderboard.py).

실행:  python -m runner.site_server
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import leaderboard
from .config import STAGES, STEP3_START, Paths, Settings, load_settings
from .count_tokens import CREDITS_PER_USD, estimated_cost, final_context, find_session_file, read_session_calls, spent
from .prepare_run import NotReady, Run, instructions_for, my_instructions, request_for, system_prompt_for
from .read_codex_log import context_breakdown, documents_read, read_log, summarize
from .run_history import list_runs, load_summary
from .run_stage import delivered_steps, list_documents, run_stage

# 화면에 그대로 보이는 문장. 실습안에서 온 것만 여기에 둔다.
# 소개 페이지의 나머지 글(첫 문단, 시나리오, 진행 규칙, 학습할 내용)은 site/app.js의 INTRO에 있다.
# 실습안의 "의도"(지침으로 읽는 범위를 정할 수 있다, 줄이면 싸지지만 너무 줄이면 틀린다)는 화면에 넣지 않는다.
# 그것은 만든 쪽이 노린 것이고, 수강생이 실행해서 알게 될 내용이다.
PRACTICE = {
    "title": "실습 1: Coding Agent의 효율적인 작업 방식 설계",
}
# 방식마다의 질문(questions)은 두 종류다. 둘 다 실행 화면에서 답을 적어 볼 수 있다.
#   answer가 있는 것: 해설이 있는 질문. 해설은 결과를 보고 다음 방식으로 넘어갈 때 팝업으로 보여 준다.
#   answer가 없는 것: 정답이 없는, 생각해 볼 질문.
STAGE_TEXT = {
    "step1": {
        "name": "기본 방식",
        "prompt": "문서를 모두 읽은 뒤에 시작하는, 가장 기본적인 작업 방식입니다.",
        # 지침 화면에서 한 줄 설명 아래에 붙는 글. 실행하면 나올 결과와 장단점은 적지 않는다(장단점은 질문으로 묻는다).
        "about": [
            "아래는 이 방식을 작업 지침으로 적은 것입니다. 이 지침은 Codex가 작업을 시작할 때 읽는 AGENTS.md에 들어가, 모델을 부를 때마다 함께 입력됩니다. 실행해서 Codex가 어떻게 일하고 비용이 얼마나 드는지 관찰해 봅시다.",
        ],
        "does": "Codex가 모든 문서를 검토하고 작업합니다. 빠짐없이 읽었으니 구현도 가장 정확할 것이라 기대됩니다.",
        "questions": [
            {"key": "strength", "text": "이 방식에는 어떤 장점이 있을까요?",
             "answer": [
                 "모든 문서를 확인하므로 필요한 내용을 빠뜨릴 가능성이 낮습니다.",
                 "어떤 문서가 중요한지 몰라도 쓸 수 있습니다.",
                 "문서가 바뀌거나 늘어도 지침을 고칠 필요가 없습니다.",
             ]},
            {"key": "weakness", "text": "이 방식에는 어떤 단점이 있을까요?",
             "answer": [
                 "과제와 관련 없는 문서까지 context를 차지합니다.",
                 "예전 버전의 문서가 섞이면 Codex가 혼동할 수 있습니다.",
                 "문서가 늘어날수록 비용과 시간도 함께 늘어납니다.",
             ]},
            {"key": "repeat", "text": "문서는 한 번 읽었는데 왜 비용이 계속 들까요?",
             "answer": [
                 "모델은 호출할 때마다 그때까지의 context를 통째로 다시 입력받습니다.",
                 "처음에 읽은 문서도 작업이 끝날 때까지 매번 들어갑니다.",
                 "cache로 재사용되면 단가는 낮아지지만, 입력에서 빠지는 것은 아닙니다.",
             ]},
            {"key": "fit", "text": "이렇게 모두 읽게 하는 것이 나은 업무는 어떤 업무일까요?"},
            {"key": "team-docs", "text": "우리 팀 문서를 전부 읽게 한다면 무엇이 문제가 될까요?"},
        ],
    },
    "step2": {
        "name": "수정 예시",
        "title": "수정 예시: On-Demand Loading 방식",  # 화면 맨 위의 제목. 없으면 name을 쓴다(메뉴와 그래프에는 언제나 name)
        "prompt": "목차로 어떤 문서가 있는지 먼저 확인하고, 상세 내용은 필요한 시점에 조회하는 방식입니다.",
        "about": [
            "아래는 이 방식을 작업 지침으로 적은 것입니다. 실행해서 기본 방식과 무엇이 달라지는지 관찰해 봅시다.",
        ],
        "does": "강의에서 배운 On-Demand Loading을 적용한 예시입니다. 목차만 먼저 읽고 상세 내용은 필요한 시점에 조회해도 정확하게 구현할 것이라 기대됩니다.",
        "questions": [
            {"key": "strength", "text": "이 방식에는 어떤 장점이 있을까요?",
             "answer": [
                 "필요한 문서만 context에 들어옵니다.",
                 "문서가 늘어도 처음에 읽는 것은 목차뿐입니다.",
                 "관련 없는 내용이 적어 Codex가 필요한 내용에 집중하기 쉽습니다.",
             ]},
            {"key": "weakness", "text": "이 방식에는 어떤 단점이 있을까요?",
             "answer": [
                 "목차의 설명이 부실하면 필요한 문서를 놓칠 수 있습니다.",
                 "문서가 바뀔 때마다 목차도 함께 고쳐야 합니다.",
                 "필요하다고 미리 알기 어려운 내용은 지나치기 쉽습니다.",
             ]},
            {"key": "left", "text": "기본 방식에서 바뀌지 않고 남아 있는 낭비는 무엇일까요?",
             "answer": [
                 "테스트 출력이 그대로 남아 있습니다. 바꾼 것은 문서를 읽는 방식뿐입니다.",
                 "상세 로그를 켜고 전체 테스트를 돌려, 한 번에 3만 자 가까운 출력이 나옵니다.",
                 "코드를 고칠 때마다 다시 돌리면 비슷한 출력이 여러 번 쌓입니다.",
             ]},
            {"key": "index", "text": "목차를 누가, 어떻게 관리해야 이 방식이 계속 통할까요?"},
            {"key": "notice", "text": "Codex가 문서를 놓쳤다는 것을 팀은 어떻게 알아챌 수 있을까요?"},
        ],
    },
    "step3": {
        "name": "직접 설계",
        "prompt": "강의에서 배운 기법을 활용해 Codex의 작업 방식을 직접 설계합니다.",
        "about": [
            "문서를 읽는 방식은 TODO로 비워 두었습니다. 이 부분을 채우고 나머지도 원하는 대로 고쳐서, 정확도를 지키면서 비용을 얼마나 줄일 수 있는지 확인해 봅시다.",
        ],
        "does": "이제 여러분이 설계합니다. 강의에서 배운 기법을 참고해, 정확도는 지키면서 더 효율적인 방식을 찾아봅니다.",
        "questions": [
            {"key": "tests", "text": "테스트 출력은 어떻게 줄일 수 있을까요?",
             "answer": [
                 "긴 출력은 파일에 저장하고, 축약된 결과를 먼저 봅니다.",
                 "실패했을 때만 로그에서 해당 부분을 엽니다.",
                 "고치는 동안은 관련 테스트만, 전체 테스트는 마지막에 한 번 돌립니다.",
             ]},
            {"key": "more-calls", "text": "읽는 양을 줄였는데 총 입력 token이 늘어날 수도 있을까요?",
             "answer": [
                 "늘어날 수 있습니다. 총 입력 token은 호출마다의 입력을 모두 더한 값입니다.",
                 "조금씩 나눠 읽어 호출이 늘면, 그만큼 context가 더 여러 번 들어갑니다.",
                 "함께 필요한 파일은 한 번에 읽고, 수정도 모아서 하면 호출을 줄일 수 있습니다.",
             ]},
            {"key": "less", "text": "적게 읽을수록 좋을까요?",
             "answer": [
                 "아닙니다. 필요한 내용을 놓쳐 요금이 틀리면 비용이 낮아도 의미가 없습니다.",
                 "잘못 구현해 다시 작업하면 아낀 것보다 비용이 더 들 수 있습니다.",
                 "줄일 것은 읽는 양 자체가 아니라 과제에 필요 없는 부분입니다.",
             ]},
            # per_run: 실행할 때마다 답이 다르므로 그 실행의 기록에 남긴다. 나머지 질문의 답은 방식마다 하나다.
            {"key": "change", "text": "이번에는 지침에서 무엇을, 왜 고쳤나요?", "per_run": True},
            {"key": "transfer", "text": "이 지침을 다른 과제에 그대로 써도 될까요?"},
            {"key": "tradeoff", "text": "비용을 얼마나 줄이면 정확도의 위험을 감수할 만할까요?"},
        ],
    },
    "new-task": {
        "name": "일반화 과제",
        "prompt": "직접 설계한 작업 지침을 다른 과제에 그대로 적용합니다.",
        "does": "직접 설계한 지침을 주차장이 아닌 다른 과제에 적용해, 다른 작업에서도 유용한지 평가합니다.",
        # 아직 준비되지 않은 동안, 이 단계를 누르면 뜨는 안내
        "notice": [
            "지침이 할인 쿠폰 과제에만 맞춰지면 이후의 다른 작업에는 다시 쓰기 어렵습니다.",
            "그래서 이 단계에서는 직접 설계한 지침을 주차장이 아닌 다른 과제에 그대로 적용해, 다른 작업에서도 유용한지 평가합니다.",
        ],
    },
}

# 화면에 보이지 않는 단계. 코드와 문구는 남겨 두고 화면(단계 목록)에서만 뺀다.
HIDDEN_STAGES = ("new-task",)
# 실행마다 따로 남기는 답. 실행 폴더 안에 있다.
RUN_ANSWERS = "my-answers.json"
RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}\Z")
RAW_FILES = ("events.jsonl", "codex-stderr.txt", "last-message.txt", "request.md", "AGENTS.md")
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
MAX_BODY = 2_000_000
MAX_OUTPUT_CHARS = 4000  # 화면에 보내는 명령 출력의 길이. 전체는 원본 로그에서 본다.


class Busy(RuntimeError):
    """이미 실행 중이다."""


@dataclass
class LiveRun:
    """지금 돌고 있는 실행."""

    stage_key: str
    lines: list[str] = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)
    prepared: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    run: Run | None = None
    summary: dict | None = None
    error: str = ""
    started: float = field(default_factory=time.monotonic)


# 주차 레포의 기존 테스트 수. 소개 페이지에 적는다. 채점이 돌리는 기존 테스트 수와 같아야 한다(test_grade가 확인한다).
EXISTING_TESTS = 110


class Practice:
    """서버가 들고 있는 실습 상태. 한 번에 실행 하나만 돈다."""

    allow_any_host = False  # 데모 모드만 True

    def __init__(self, paths: Paths, settings: Settings) -> None:
        self.paths = paths
        self.settings = settings
        self.lock = threading.Lock()
        self.live: LiveRun | None = None
        self._answers_lock = threading.Lock()
        self._contexts: dict[tuple[str, int], dict | None] = {}  # _final_context()가 구해 둔 것

    # -- 화면에 처음 보내는 것 ------------------------------------------------

    def _ready(self, stage_key: str) -> tuple[bool, str]:
        stage = STAGES[stage_key]
        try:
            request_for(self.paths, stage)
            system_prompt_for(self.paths)
            if stage.instructions is not None:
                instructions_for(self.paths, stage)
        except NotReady as error:
            return False, str(error)
        if not (self.paths.tasks / stage.task / "grading.py").exists():
            return False, "채점 검사가 아직 없습니다."
        return True, ""

    def state(self, visitor: "DemoVisitor | None" = None) -> dict:
        stages = []
        for key, stage in STAGES.items():
            if key in HIDDEN_STAGES:
                continue
            ready, reason = self._ready(key)
            stages.append(
                {
                    "key": key,
                    **STAGE_TEXT[key],
                    "task": stage.task,
                    "editable": key == "step3",
                    "uses_my_instructions": stage.instructions is None,
                    "ready": ready,
                    "not_ready_reason": reason,
                }
            )
        documents = []
        for path in list_documents(self.paths.parking_repo):
            try:
                chars = len((self.paths.parking_repo / path).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                chars = 0
            documents.append({"path": path, "chars": chars})
        return {
            "practice": PRACTICE,
            "stages": stages,
            "conditions": self.settings.for_record(),
            "documents": documents,
            # 소개 페이지의 "프로젝트 폴더"에 적는 숫자. 문서 수는 지금 폴더에서 센다(docs 아래만).
            "project": {
                "documents": sum(1 for document in documents if document["path"].startswith("docs/")),
                "tests": EXISTING_TESTS,
            },
            "running": self._running_id(),
        }

    # -- 지침과 요청문 --------------------------------------------------------

    def instructions(self, stage_key: str, visitor: "DemoVisitor | None" = None) -> dict:
        stage = self._stage(stage_key)
        path = instructions_for(self.paths, stage)
        text = path.read_text(encoding="utf-8")
        return {
            "stage": stage_key,
            "text": text,
            "editable": stage_key == "step3",
            "lines": len(text.splitlines()),
            "chars": len(text),
            # 화면에 보이는 이름. 파일 이름(step1-…)은 내부 용어라 보여 주지 않는다.
            "file": "작업 지침 (AGENTS.md)",
        }

    def save_instructions(self, text: str, visitor: "DemoVisitor | None" = None) -> dict:
        target = my_instructions(self.paths)
        target.write_text(text, encoding="utf-8")
        return {"saved": True, "lines": len(text.splitlines()), "chars": len(text)}

    # -- 생각해 볼 질문의 답 ----------------------------------------------------

    @staticmethod
    def _read_answers(path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _write_answers(target: Path, data: dict) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        # 쓰다가 꺼져도 앞서 적은 답이 깨지지 않게, 다 쓴 다음에 바꿔 놓는다.
        draft = target.with_suffix(".tmp")
        draft.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        draft.replace(target)

    def _run_answers(self, run_id: str) -> dict:
        """그 실행에서만 적은 답. 실행 기록과 함께 남아서 다음 실행의 답에 덮이지 않는다."""
        return self._read_answers(self._run_folder(run_id) / RUN_ANSWERS)

    def _check_run(self, stage_key: str, run_id: str) -> None:
        if (load_summary(self._run_folder(run_id)) or {}).get("stage") != stage_key:
            raise KeyError(run_id)

    def answers(self, stage_key: str, run_id: str | None = None, visitor: "DemoVisitor | None" = None) -> dict:
        if stage_key not in STAGES:
            raise KeyError(stage_key)
        answers = dict(self._read_answers(self.paths.my_answers).get(stage_key, {}))
        if run_id is not None:
            self._check_run(stage_key, run_id)
            answers.update(self._run_answers(run_id))
        return {"answers": answers}

    def save_answer(self, stage_key: str, question: str, text: str, run_id: str | None = None, visitor: "DemoVisitor | None" = None) -> dict:
        questions = {item["key"]: item for item in STAGE_TEXT.get(stage_key, {}).get("questions", [])}
        if question not in questions:
            raise ValueError("모르는 질문입니다.")
        with self._answers_lock:
            if questions[question].get("per_run"):
                if run_id is None:
                    raise ValueError("어느 실행의 답인지 알 수 없습니다.")
                self._check_run(stage_key, run_id)
                self._write_answers(self._run_folder(run_id) / RUN_ANSWERS, {**self._run_answers(run_id), question: text})
            else:
                data = self._read_answers(self.paths.my_answers)
                data.setdefault(stage_key, {})[question] = text
                self._write_answers(self.paths.my_answers, data)
        return {"saved": True}

    def reset_instructions(self, visitor: "DemoVisitor | None" = None) -> dict:
        target = my_instructions(self.paths)
        shutil.copyfile(self.paths.agents_md / STEP3_START, target)
        return self.instructions("step3")

    def request_text(self, stage_key: str) -> str:
        return request_for(self.paths, self._stage(stage_key)).read_text(encoding="utf-8")

    # -- 실행 -----------------------------------------------------------------

    def _stage(self, stage_key: str):
        if stage_key not in STAGES:
            raise ValueError(f"모르는 단계입니다: {stage_key!r}")
        return STAGES[stage_key]

    def running_id(self, visitor: "DemoVisitor | None" = None) -> str | None:
        return self._running_id()

    def _running_id(self) -> str | None:
        live = self.live
        if live is not None and live.run is not None and not live.done.is_set():
            return live.run.id
        return None

    def start(self, stage_key: str, visitor: "DemoVisitor | None" = None) -> str:
        """실행을 시작하고 실행 ID를 돌려준다. Codex는 뒤에서 계속 돈다."""
        self._stage(stage_key)
        ready, reason = self._ready(stage_key)
        if not ready:
            raise NotReady(reason)
        with self.lock:
            if self.live is not None and not self.live.done.is_set():
                raise Busy("이미 실행 중입니다. 끝난 뒤에 다시 실행하세요.")
            live = LiveRun(stage_key)
            self.live = live

        def on_prepared(run: Run) -> None:
            live.run = run
            live.prepared.set()

        def work() -> None:
            try:
                live.summary = run_stage(
                    stage_key,
                    paths=self.paths,
                    settings=self.settings,
                    on_line=live.lines.append,
                    on_prepared=on_prepared,
                    stop_event=live.stop,
                )
            except Exception as error:  # 화면에 이유를 보여 준다.
                live.error = str(error) or error.__class__.__name__
            finally:
                live.prepared.set()
                live.done.set()

        threading.Thread(target=work, daemon=True, name="practice-run").start()
        live.prepared.wait(timeout=180)
        if live.run is None:
            raise RuntimeError(live.error or "실행을 준비하지 못했습니다.")
        return live.run.id

    def stop(self, visitor: "DemoVisitor | None" = None) -> bool:
        live = self.live
        if live is None or live.done.is_set():
            return False
        live.stop.set()
        return True

    def wait(self, timeout: float | None = None) -> None:
        """테스트용: 지금 실행이 끝날 때까지 기다린다."""
        live = self.live
        if live is not None:
            live.done.wait(timeout)

    # -- 실행 기록 ------------------------------------------------------------

    def _patched(self, summary: dict) -> dict:
        """서버가 꺼져서 끝맺지 못한 실행을 '실행 중'으로 보이지 않게 한다."""
        if summary.get("status") == "running" and summary.get("id") != self._running_id():
            summary = {**summary, "status": "stopped", "status_message": "끝맺지 못하고 중단된 실행입니다."}
        return summary

    def runs(self, visitor: "DemoVisitor | None" = None) -> list[dict]:
        return [{**self._patched(summary), "final_context": self._final_context(summary)} for summary in list_runs(self.paths)]

    def _final_context(self, summary: dict) -> dict | None:
        """끝난 실행의 최종 context 구성. 실행 기록을 다시 읽어야 해서, 한 번 구한 것은 기억해 둔다."""
        per_call = (summary.get("tokens") or {}).get("per_call")
        if not per_call or summary.get("id") == self._running_id():
            return None
        folder = self._run_folder(summary["id"])
        key = (summary["id"], (folder / "summary.json").stat().st_mtime_ns)
        if key not in self._contexts:
            workspace = folder / "workspace"
            # 읽은 문서와 context는 모델이 실제로 받은 출력(잘린 뒤)으로 센다.
            steps = delivered_steps(read_log(folder / "events.jsonl", workspace))
            read = documents_read(steps, list_documents(workspace), workspace) if workspace.is_dir() else []
            self._contexts[key] = final_context(per_call, context_breakdown(steps, read, workspace if workspace.is_dir() else None))
        return self._contexts[key]

    def run_detail(self, run_id: str, after: int = 0, visitor: "DemoVisitor | None" = None) -> dict:
        folder = self._run_folder(run_id)
        live = self.live
        running = live is not None and live.run is not None and live.run.id == run_id and not live.done.is_set()
        workspace = folder / "workspace"
        if running:
            events = []
            for line in list(live.lines):
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    events.append(event)
            log = summarize(events, workspace=workspace)
        else:
            log = read_log(folder / "events.jsonl", workspace)
        summary = load_summary(folder) or {"id": run_id, "status": "running", "status_message": "준비 중입니다."}
        # 읽은 문서와 context는 모델이 실제로 받은 출력(잘린 뒤)으로 센다. 화면에 보여 주는 출력은 전체 그대로다.
        counted = delivered_steps(log)
        received = {step.index: len(step.output) for step in counted}
        read = documents_read(counted, list_documents(workspace), workspace) if workspace.is_dir() else []
        context = context_breakdown(counted, read, workspace if workspace.is_dir() else None)
        kinds = context.pop("by_step")
        steps = []
        for step in log.steps:
            if step.index <= after:
                continue
            data = step.to_dict()
            data["output_chars"] = received.get(step.index, len(step.output))
            data["output"] = step.output[:MAX_OUTPUT_CHARS]
            data["context_kind"] = kinds.get(step.index)  # 명령일 때만: docs, tests, code, other
            steps.append(data)
        detail = {
            "summary": self._patched(summary),
            "running": running,
            "steps": steps,
            "step_count": len(log.steps),
            "documents_read": read,
            "answers": self._run_answers(run_id),  # 이 실행에서만 적은 답
            # 지금까지 명령 출력으로 context에 들어온 양(글자 수)을 종류별로. 실행 화면의 막대가 이것이다.
            "context": context,
            # 끝난 실행에서 마지막 호출의 입력이 무엇으로 채워져 있었는지(token). 결과 화면의 도넛이 이것이다.
            "final_context": None if running else final_context((summary.get("tokens") or {}).get("per_call"), context),
            # 끝난 실행을 OpenAI API 요금으로 계산하면 얼마인지. 결과 화면의 "예상 비용"이 이것이다.
            "cost": None if running else estimated_cost((summary.get("tokens") or {}).get("per_call"), (summary.get("conditions") or {}).get("model")),
            "elapsed": round(time.monotonic() - live.started, 1) if running else summary.get("elapsed_seconds"),
            "tokens_live": self._tokens_so_far(log.thread_id) if running else None,
        }
        return detail

    @staticmethod
    def _tokens_so_far(thread_id: str | None) -> dict | None:
        """실행 중에 Codex의 세션 기록을 따라 읽어 지금까지의 token을 구한다. 안 되면 None."""
        session = find_session_file(thread_id)
        calls = read_session_calls(session) if session else None
        if not calls:
            return None
        cached = sum(call["cached_input"] or 0 for call in calls)
        total = calls[-1]["input_so_far"]
        return {
            "calls": len(calls),
            "input_total": total,
            "cached_input": cached,
            "new_input": total - cached,
            "output": sum(call["output"] or 0 for call in calls),
            "per_call": [
                {"input": call["input"], "cached_input": call["cached_input"], "output": call["output"]}
                for call in calls
            ],
        }

    # -- 누적 예상 크레딧: 이 실습 폴더에서 모델을 부른 만큼 --

    def usage(self, visitor: "DemoVisitor | None" = None) -> dict:
        """화면 오른쪽 위의 "누적 예상 크레딧". 실행 기록마다의 사용량을 모두 더해 달러로 내고, 크레딧(달러 × 25)으로 바꾼다.

        더하는 것: 끝난 실행과 끝내지 못한 실행(시간 초과, 중단)이 쓴 것, 지금 돌고 있는 실행이 지금까지 쓴 것.
        사용량을 모르는 실행은 더하지 않고 개수만 센다. 실습 2의 같은 값과 계산이 같다."""
        usd = 0.0
        unknown = 0
        running = self._running_id()
        for summary in list_runs(self.paths):
            if summary.get("id") == running or summary.get("status") == "running":
                continue
            # 예전 기록에는 spent가 없다. 호출별 token이 남아 있으면 그것으로 계산한다.
            used = summary.get("spent") or estimated_cost((summary.get("tokens") or {}).get("per_call"), (summary.get("conditions") or {}).get("model"))
            if used:
                usd += used["usd"]
            else:
                unknown += 1
        usd += self._running_usd() or 0.0
        return {"usd": round(usd, 4), "credits": round(usd * CREDITS_PER_USD, 2), "unknown": unknown}

    def _running_usd(self) -> float | None:
        """지금 돌고 있는 실행이 지금까지 쓴 환산 비용. 돌고 있는 것이 없거나 모르면 None."""
        live = self.live
        if live is None or live.done.is_set():
            return None
        thread_id = None
        for line in list(live.lines)[:50]:
            if '"thread_id"' not in line:
                continue
            try:
                thread_id = json.loads(line).get("thread_id")
            except (ValueError, AttributeError):
                continue
            if thread_id:
                break
        used = spent(thread_id, self.settings.model) if thread_id else None
        return used["usd"] if used else None

    def _run_folder(self, run_id: str) -> Path:
        if not RUN_ID.fullmatch(run_id):
            raise KeyError(run_id)
        folder = self.paths.run_history / run_id
        if not folder.is_dir():
            raise KeyError(run_id)
        return folder

    def raw_file(self, run_id: str, name: str, visitor: "DemoVisitor | None" = None) -> str:
        if name not in RAW_FILES:
            raise KeyError(name)
        path = self._run_folder(run_id) / name
        if not path.exists():
            raise KeyError(name)
        return path.read_text(encoding="utf-8", errors="replace")

    # -- 리더보드(강사 PC의 서버). 주소와 이름은 화면이 기억했다가 요청마다 보낸다 --

    def board(self, host: object, port: object, name: object, visitor: "DemoVisitor | None" = None) -> dict:
        return leaderboard.fetch(host, port, name)

    def board_upload(self, host: object, port: object, name: object, run_id: object, visitor: "DemoVisitor | None" = None) -> dict:
        summary = load_summary(self._run_folder(str(run_id)))
        if summary is None:
            raise KeyError(run_id)
        return leaderboard.upload(host, port, name, self._patched(summary))



# ---------------------------------------------------------------------------
# 데모 모드
# ---------------------------------------------------------------------------

DEMO_COOKIE = "practice_demo"
DEMO_SPEED = 10
DEMO_VISITOR_LIMIT = 5000
DEMO_NO_RUN = "데모 페이지에서는 동작하지 않습니다."  # 기록이 없는 방식(직접 설계)에서 실행을 누르면
DEMO_READ_ONLY = "데모에서는 지침을 바꿀 수 없습니다."
DEMO_NO_BOARD = "데모 페이지에서는 리더보드를 쓸 수 없습니다."
DEMO_NOTICE = "이 페이지는 데모입니다. 실제로 테스트한 결과를 리플레이해 보여 주는 사이트입니다."
DEMO_HIDDEN_STAGES = HIDDEN_STAGES  # 데모에서는 실행 요청도 받지 않는다


@dataclass
class DemoVisitor:
    """데모 방문자 한 명의 상태. 서버 메모리에만 있고 파일로 남기지 않는다."""

    revealed: list[str] = field(default_factory=list)  # 이 방문자가 "실행"해서 볼 수 있게 된 기록
    replay_id: str | None = None  # 지금 다시 보여 주는 기록
    replay_started: float = 0.0
    answers: dict = field(default_factory=dict)  # 방식마다의 답
    run_answers: dict = field(default_factory=dict)  # 실행마다의 답
    seen: float = 0.0


class DemoPractice(Practice):
    """데모 모드: Codex를 새로 실행하지 않고, 미리 돌려 둔 실행 기록을 방문자마다 빨리 감아 다시 보여 준다.

    - "실행"을 누르면 그 방식의 기록을 speed배 빠르게, 실행 중인 것처럼 보여 준다.
    - 실행 목록과 결과에는 그 방문자가 실행한 방식의 기록만 보인다.
    - 지침 저장은 막고, 질문의 답은 방문자 메모리에만 둔다. 실행 기록 폴더는 읽기만 한다.
    - 화면은 Cloudflare 같은 다른 주소로 들어와도 열린다(쓰기가 없으므로 같은 주소에서 온 요청만 확인한다).
    """

    allow_any_host = True

    def __init__(self, paths: Paths, settings: Settings, speed: int = DEMO_SPEED, clock=time.monotonic) -> None:
        super().__init__(paths, settings)
        self.speed = speed
        self.clock = clock
        self._visitors: dict[str, DemoVisitor] = {}
        self._visitors_lock = threading.Lock()
        self._logs: dict[str, object] = {}
        # 방식마다 보여 줄 기록: 그 방식의 마지막 완료된 실행
        self.records: dict[str, dict] = {}
        for summary in list_runs(paths):
            if summary.get("status") == "completed" and summary.get("stage") in STAGES:
                self.records[summary["stage"]] = summary

    def visitor(self, key: str) -> DemoVisitor:
        with self._visitors_lock:
            visitor = self._visitors.get(key)
            if visitor is None:
                if len(self._visitors) >= DEMO_VISITOR_LIMIT:
                    oldest = min(self._visitors, key=lambda name: self._visitors[name].seen)
                    del self._visitors[oldest]
                visitor = self._visitors[key] = DemoVisitor()
            visitor.seen = self.clock()
            return visitor

    # -- 화면에 처음 보내는 것 --

    def _stage(self, stage_key: str):
        if stage_key in DEMO_HIDDEN_STAGES:
            raise ValueError(f"모르는 단계입니다: {stage_key!r}")
        return super()._stage(stage_key)

    def _ready(self, stage_key: str) -> tuple[bool, str]:
        if stage_key not in self.records:
            # 기록이 없는 방식도 화면은 보여 준다. 실행을 누르면 화면이 DEMO_NO_RUN을 띄운다.
            # (기본 확인은 직접 설계의 지침 파일을 만들어 버리므로 부르지 않는다.)
            return True, ""
        return super()._ready(stage_key)

    def state(self, visitor: DemoVisitor | None = None) -> dict:
        data = super().state()
        for stage in data["stages"]:
            if stage["key"] not in self.records:
                stage["demo_no_run"] = DEMO_NO_RUN
        data["running"] = self.running_id(visitor)
        data["demo"] = {"speed": self.speed, "notice": DEMO_NOTICE}
        return data

    # -- 지침: 읽기만 --

    def instructions(self, stage_key: str, visitor: DemoVisitor | None = None) -> dict:
        stage = self._stage(stage_key)
        if stage.instructions is not None:
            return super().instructions(stage_key)
        # 고칠 수는 있지만 서버에 저장하지 않는다(draft_only). 고친 내용은 화면에만 남고, 새로고침하면 처음으로 돌아간다.
        text = (self.paths.agents_md / STEP3_START).read_text(encoding="utf-8")
        return {"stage": stage_key, "text": text, "editable": True, "draft_only": True, "lines": len(text.splitlines()), "chars": len(text), "file": "작업 지침 (AGENTS.md)"}

    def save_instructions(self, text: str, visitor: DemoVisitor | None = None) -> dict:
        raise NotReady(DEMO_READ_ONLY)

    def reset_instructions(self, visitor: DemoVisitor | None = None) -> dict:
        raise NotReady(DEMO_READ_ONLY)

    # -- 질문의 답: 방문자 메모리에만 --

    def _check_visible(self, run_id: str, visitor: DemoVisitor | None, stage_key: str | None = None) -> DemoVisitor:
        if visitor is None or run_id not in visitor.revealed:
            raise KeyError(run_id)
        if stage_key is not None and (load_summary(self._run_folder(run_id)) or {}).get("stage") != stage_key:
            raise KeyError(run_id)
        return visitor

    def answers(self, stage_key: str, run_id: str | None = None, visitor: DemoVisitor | None = None) -> dict:
        if stage_key not in STAGES:
            raise KeyError(stage_key)
        answers = dict((visitor.answers if visitor else {}).get(stage_key, {}))
        if run_id is not None:
            visitor = self._check_visible(run_id, visitor, stage_key)
            answers.update(visitor.run_answers.get(run_id, {}))
        return {"answers": answers}

    def save_answer(self, stage_key: str, question: str, text: str, run_id: str | None = None, visitor: DemoVisitor | None = None) -> dict:
        questions = {item["key"]: item for item in STAGE_TEXT.get(stage_key, {}).get("questions", [])}
        if question not in questions:
            raise ValueError("모르는 질문입니다.")
        if visitor is None:
            raise ValueError("방문자를 알 수 없습니다.")
        if questions[question].get("per_run"):
            if run_id is None:
                raise ValueError("어느 실행의 답인지 알 수 없습니다.")
            self._check_visible(run_id, visitor, stage_key)
            visitor.run_answers.setdefault(run_id, {})[question] = text
        else:
            visitor.answers.setdefault(stage_key, {})[question] = text
        return {"saved": True}

    # -- 실행: 기록을 다시 보여 준다 --

    def _progress(self, visitor: DemoVisitor) -> float | None:
        """지금 다시 보여 주는 기록이 어디까지 왔는지(0~1). 끝났으면 None."""
        if visitor.replay_id is None:
            return None
        summary = load_summary(self._run_folder(visitor.replay_id)) or {}
        length = max(float(summary.get("elapsed_seconds") or 0), 1.0)
        progress = (self.clock() - visitor.replay_started) * self.speed / length
        if progress >= 1:
            visitor.replay_id = None
            return None
        return progress

    def running_id(self, visitor: DemoVisitor | None = None) -> str | None:
        if visitor is None or self._progress(visitor) is None:
            return None
        return visitor.replay_id

    def start(self, stage_key: str, visitor: DemoVisitor | None = None) -> str:
        self._stage(stage_key)
        ready, reason = self._ready(stage_key)
        if not ready:
            raise NotReady(reason)
        if stage_key not in self.records:
            raise NotReady(DEMO_NO_RUN)
        if visitor is None:
            raise RuntimeError("방문자를 알 수 없습니다.")
        if self._progress(visitor) is not None:
            raise Busy("이미 실행 중입니다. 끝난 뒤에 다시 실행하세요.")
        run_id = self.records[stage_key]["id"]
        if run_id not in visitor.revealed:
            visitor.revealed.append(run_id)
        visitor.replay_id = run_id
        visitor.replay_started = self.clock()
        return run_id

    def stop(self, visitor: DemoVisitor | None = None) -> bool:
        if visitor is None or self._progress(visitor) is None:
            return False
        visitor.replay_id = None  # 기록이라서, 멈추면 끝까지 돈 모습이 된다
        return True

    @staticmethod
    def _running_summary(summary: dict) -> dict:
        """실행 중일 때의 요약: 실제 실행이 막 시작했을 때 남기는 항목만."""
        keep = ("id", "stage", "label", "task", "started_at", "conditions", "uses_my_instructions", "instructions")
        return {**{key: summary[key] for key in keep if key in summary}, "status": "running", "status_message": "실행 중입니다."}

    def runs(self, visitor: DemoVisitor | None = None) -> list[dict]:
        if visitor is None:
            return []
        replaying = self.running_id(visitor)
        shown = []
        for summary in super().runs():
            if summary["id"] not in visitor.revealed:
                continue
            if summary["id"] == replaying:
                summary = {**self._running_summary(summary), "final_context": None}
            shown.append(summary)
        # 기록을 만든 시각이 아니라 이 방문자가 실행한 순서로 보여 준다.
        shown.sort(key=lambda summary: visitor.revealed.index(summary["id"]))
        return shown

    def _log(self, run_id: str):
        if run_id not in self._logs:
            folder = self._run_folder(run_id)
            self._logs[run_id] = read_log(folder / "events.jsonl", folder / "workspace")
        return self._logs[run_id]

    def run_detail(self, run_id: str, after: int = 0, visitor: DemoVisitor | None = None) -> dict:
        visitor = self._check_visible(run_id, visitor)
        progress = self._progress(visitor) if visitor.replay_id == run_id else None
        if progress is None:
            detail = super().run_detail(run_id, after)
            detail["answers"] = dict(visitor.run_answers.get(run_id, {}))
            return detail
        folder = self._run_folder(run_id)
        workspace = folder / "workspace"
        shown = self._log(run_id).steps[: math.ceil(progress * len(self._log(run_id).steps))]
        read = documents_read(shown, list_documents(workspace), workspace) if workspace.is_dir() else []
        context = context_breakdown(shown, read, workspace if workspace.is_dir() else None)
        kinds = context.pop("by_step")
        steps = []
        for step in shown:
            if step.index <= after:
                continue
            data = step.to_dict()
            data["output_chars"] = len(step.output)
            data["output"] = step.output[:MAX_OUTPUT_CHARS]
            data["context_kind"] = kinds.get(step.index)
            steps.append(data)
        summary = load_summary(folder) or {}
        per_call = (summary.get("tokens") or {}).get("per_call") or []
        calls = per_call[: math.ceil(progress * len(per_call))]
        tokens = None
        if calls:
            total = sum(call.get("input") or 0 for call in calls)
            cached = sum(call.get("cached_input") or 0 for call in calls)
            tokens = {
                "calls": len(calls),
                "input_total": total,
                "cached_input": cached,
                "new_input": total - cached,
                "output": sum(call.get("output") or 0 for call in calls),
                "per_call": [{"input": call.get("input"), "cached_input": call.get("cached_input"), "output": call.get("output")} for call in calls],
            }
        return {
            "summary": self._running_summary(summary),
            "running": True,
            "steps": steps,
            "step_count": len(shown),
            "documents_read": read,
            "answers": dict(visitor.run_answers.get(run_id, {})),
            "context": context,
            "final_context": None,
            "cost": None,
            "elapsed": round(progress * max(float(summary.get("elapsed_seconds") or 0), 1.0), 1),
            "tokens_live": tokens,
        }

    def raw_file(self, run_id: str, name: str, visitor: DemoVisitor | None = None) -> str:
        self._check_visible(run_id, visitor)
        return super().raw_file(run_id, name)

    def usage(self, visitor: DemoVisitor | None = None) -> dict:
        """데모는 기록을 다시 보여 줄 뿐 모델을 부르지 않는다. 누적 예상 크레딧을 보여 주지 않는다."""
        return {"usd": None, "credits": None, "unknown": 0}

    def board(self, host: object, port: object, name: object, visitor: DemoVisitor | None = None) -> dict:
        raise leaderboard.BoardError(DEMO_NO_BOARD)

    def board_upload(self, host: object, port: object, name: object, run_id: object, visitor: DemoVisitor | None = None) -> dict:
        raise leaderboard.BoardError(DEMO_NO_BOARD)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def make_handler(practice: Practice, site_dir: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "PracticeSite"
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # 요청마다 터미널에 찍지 않는다.
            return

        # -- 응답 --

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if self._new_cookie:
                self.send_header("Set-Cookie", f"{DEMO_COOKIE}={self._new_cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800")
                self._new_cookie = None
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: object, status: int = 200) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _error(self, status: int, message: str) -> None:
            self._json({"error": message}, status)

        # -- 이 PC의 이 화면에서 온 요청만 받는다 --

        _new_cookie: str | None = None

        def _visitor(self) -> DemoVisitor | None:
            """데모 모드에서만: 쿠키로 방문자를 찾는다. 처음 온 방문자에게는 쿠키를 새로 준다."""
            self._new_cookie = None
            if not isinstance(practice, DemoPractice):
                return None
            key = ""
            try:
                morsel = SimpleCookie(self.headers.get("Cookie") or "").get(DEMO_COOKIE)
                key = morsel.value if morsel else ""
            except CookieError:
                key = ""
            if not re.fullmatch(r"[0-9a-f]{32}", key):
                key = secrets.token_hex(16)
                self._new_cookie = key
            return practice.visitor(key)

        def _allowed(self) -> bool:
            if practice.allow_any_host:
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    self._error(403, "다른 사이트에서 보낸 요청은 받지 않습니다.")
                    return False
                return True
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host not in ("127.0.0.1", "localhost"):
                self._error(403, "이 PC에서만 접속할 수 있습니다.")
                return False
            origin = self.headers.get("Origin")
            if origin:
                parsed = urlparse(origin)
                if parsed.hostname not in ("127.0.0.1", "localhost") or parsed.netloc != self.headers.get("Host"):
                    self._error(403, "다른 사이트에서 보낸 요청은 받지 않습니다.")
                    return False
            return True

        def _body(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                self._error(413, "요청이 너무 큽니다.")
                return None
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                self._error(400, "요청을 읽을 수 없습니다.")
                return None
            if not isinstance(data, dict):
                self._error(400, "요청 형식이 올바르지 않습니다.")
                return None
            return data

        # -- GET --

        def do_GET(self) -> None:
            if not self._allowed():
                return
            visitor = self._visitor()
            url = urlparse(self.path)
            query = parse_qs(url.query)
            parts = [part for part in url.path.split("/") if part]
            try:
                if parts[:1] != ["api"]:
                    self._static(url.path)
                elif parts == ["api", "state"]:
                    self._json(practice.state(visitor))
                elif parts == ["api", "usage"]:
                    self._json(practice.usage(visitor))
                elif parts == ["api", "instructions"]:
                    self._json(practice.instructions(query.get("stage", ["step1"])[0], visitor))
                elif parts == ["api", "answers"]:
                    self._json(practice.answers(query.get("stage", ["step1"])[0], query.get("run", [None])[0], visitor))
                elif parts == ["api", "request"]:
                    self._json({"text": practice.request_text(query.get("stage", ["step1"])[0])})
                elif parts == ["api", "runs"]:
                    self._json({"runs": practice.runs(visitor), "running": practice.running_id(visitor)})
                elif parts == ["api", "board"]:
                    self._json(practice.board(query.get("host", [None])[0], query.get("port", [None])[0], query.get("name", [None])[0], visitor))
                elif len(parts) == 3 and parts[:2] == ["api", "runs"]:
                    after = int(query.get("after", ["0"])[0])
                    self._json(practice.run_detail(parts[2], after, visitor))
                elif len(parts) == 5 and parts[:2] == ["api", "runs"] and parts[3] == "raw":
                    text = practice.raw_file(parts[2], parts[4], visitor)
                    self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")
                else:
                    self._error(404, "없는 주소입니다.")
            except KeyError:
                self._error(404, "찾을 수 없습니다.")
            except leaderboard.BoardError as error:
                self._error(502, str(error))
            except (ValueError, NotReady) as error:
                self._error(400, str(error))

        def _static(self, url_path: str) -> None:
            relative = "index.html" if url_path in ("", "/") else url_path.lstrip("/")
            target = (site_dir / relative).resolve()
            if not target.is_relative_to(site_dir.resolve()) or not target.is_file():
                self._error(404, "없는 주소입니다.")
                return
            content_type = CONTENT_TYPES.get(target.suffix.lower())
            if content_type is None:
                self._error(404, "없는 주소입니다.")
                return
            self._send(200, target.read_bytes(), content_type)

        # -- POST / PUT --

        def do_POST(self) -> None:
            if not self._allowed():
                return
            visitor = self._visitor()
            parts = [part for part in urlparse(self.path).path.split("/") if part]
            data = self._body()
            if data is None:
                return
            try:
                if parts == ["api", "runs"]:
                    stage = str(data.get("stage", ""))
                    if stage == "step3" and isinstance(data.get("instructions"), str):
                        practice.save_instructions(data["instructions"], visitor)
                    self._json({"id": practice.start(stage, visitor)}, 201)
                elif parts == ["api", "stop"]:
                    self._json({"stopping": practice.stop(visitor)})
                elif parts == ["api", "instructions", "reset"]:
                    self._json(practice.reset_instructions(visitor))
                elif parts == ["api", "board"]:
                    self._json(practice.board_upload(data.get("host"), data.get("port"), data.get("name"), data.get("run_id"), visitor))
                else:
                    self._error(404, "없는 주소입니다.")
            except KeyError:
                self._error(404, "찾을 수 없습니다.")
            except leaderboard.BoardError as error:
                self._error(502, str(error))
            except Busy as error:
                self._error(409, str(error))
            except (ValueError, NotReady, RuntimeError) as error:
                self._error(400, str(error))

        def do_PUT(self) -> None:
            if not self._allowed():
                return
            visitor = self._visitor()
            parts = [part for part in urlparse(self.path).path.split("/") if part]
            data = self._body()
            if data is None:
                return
            if parts == ["api", "instructions"]:
                text = data.get("text")
                if not isinstance(text, str):
                    self._error(400, "지침 내용이 없습니다.")
                    return
                try:
                    self._json(practice.save_instructions(text, visitor))
                except (OSError, NotReady) as error:
                    self._error(400, str(error))
            elif parts == ["api", "answers"]:
                values = [data.get(name) for name in ("stage", "question", "text")]
                run_id = data.get("run")
                if not all(isinstance(value, str) for value in values) or not isinstance(run_id, (str, type(None))):
                    self._error(400, "답의 형식이 올바르지 않습니다.")
                    return
                try:
                    self._json(practice.save_answer(*values, run_id, visitor))
                except KeyError:
                    self._error(404, "없는 실행입니다.")
                except (OSError, ValueError) as error:
                    self._error(400, str(error))
            else:
                self._error(404, "없는 주소입니다.")

    return Handler


class PracticeServer(ThreadingHTTPServer):
    """포트를 혼자만 쓰는 서버.

    윈도우에서는 HTTPServer의 기본 설정(allow_reuse_address)이 이미 쓰고 있는 포트를 다른 프로그램도
    열 수 있게 해 준다. 그러면 start.bat을 두 번 실행했을 때 두 사이트가 같은 포트에 떠서 요청이 아무
    쪽으로나 간다. 윈도우에서는 그 설정을 끄고 배타적으로 열어서, 두 번째 서버가 포트를 열지 못하게 한다.
    """

    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(practice: Practice, port: int = 0) -> ThreadingHTTPServer:
    """127.0.0.1에만 여는 서버. port가 0이면 빈 포트를 고른다."""
    return PracticeServer(("127.0.0.1", port), make_handler(practice, practice.paths.root / "site"))


def serve(
    port: int = 8765,
    open_browser: bool = True,
    paths: Paths | None = None,
    settings: Settings | None = None,
    demo_speed: int | None = None,
) -> int:
    """settings를 주면 그대로 쓴다(start.py가 샌드박스 확인 결과를 반영해 넘긴다). 없으면 settings.json을 읽는다.

    demo_speed를 주면 데모 모드로 연다: Codex를 실행하지 않고 paths.run_history의 기록을 그 배속으로 다시 보여 준다.
    """
    paths = paths or Paths.for_root()
    if settings is None:
        try:
            settings = load_settings(paths)
        except ValueError as error:
            print(f"설정을 읽지 못했습니다: {error}", file=sys.stderr)
            return 2
    practice = DemoPractice(paths, settings, speed=demo_speed) if demo_speed else Practice(paths, settings)
    if demo_speed:
        shown = ", ".join(f"{key} {summary['id']}" for key, summary in practice.records.items()) or "없음"
        print(f"데모 모드: 새 실행 없이 기록을 {demo_speed}배속으로 다시 보여 줍니다. 기록: {shown}")
    server = None
    for candidate in range(port, port + 20):
        try:
            server = make_server(practice, candidate)
            break
        except OSError:
            continue
    if server is None:
        print(f"사이트를 열 포트를 찾지 못했습니다({port}~{port + 19}).", file=sys.stderr)
        return 2
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"실습 사이트: {address}")
    if open_browser:
        print("브라우저가 열리지 않으면 위 주소를 브라우저 주소창에 붙여 넣으세요.")
    print("이 창을 닫으면 사이트도 꺼집니다. 끝내려면 이 창에서 Ctrl+C를 누르세요.", flush=True)
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        if practice.stop():
            print("실행 중인 Codex를 멈추는 중...", flush=True)
            practice.wait(15)
        server.server_close()
        print("사이트를 닫았습니다.", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="실습 사이트를 이 PC에서 연다.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="브라우저를 자동으로 열지 않는다")
    parser.add_argument("--demo", metavar="폴더", help="데모 모드: 이 폴더 안 run-history의 기록을 다시 보여 준다(새 실행 없음)")
    parser.add_argument("--speed", type=int, default=DEMO_SPEED, help=f"데모 모드의 재생 배속(기본 {DEMO_SPEED})")
    args = parser.parse_args(argv)
    if args.demo:
        paths = Paths.for_root(work_root=Path(args.demo))
        if not paths.run_history.is_dir():
            print(f"기록 폴더가 없습니다: {paths.run_history}", file=sys.stderr)
            return 2
        return serve(args.port, not args.no_browser, paths=paths, demo_speed=max(1, args.speed))
    return serve(args.port, not args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
