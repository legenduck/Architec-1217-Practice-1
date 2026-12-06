"""실행 준비: 주차 레포를 새로 복사하고 AGENTS.md를 넣는다.

Codex에게 가는 글은 세 가지다.
  1. 시스템 프롬프트: 어떤 방식으로 일하든 똑같이 들어가는 고정 부분(역할, 작업 환경, 꼭 지킬 것). 수강생에게는 보이지 않는다.
  2. 작업 지침: 일하는 방식(문서를 어떻게 읽을지, 테스트를 어떻게 돌릴지). 수강생이 보고 고치는 부분이다.
  3. 테스트 요청: 이번에 만들 것(tasks/<과제>/request.md).
1과 2를 이어 붙여 AGENTS.md 하나로 작업 폴더에 넣는다. 실행 기록에는 2만 따로 남긴다.

실행마다 새 복사본에서 시작하므로, 앞 실행에서 Codex가 고친 코드가 다음 실행에 섞이지 않는다.
"""

from __future__ import annotations

import secrets
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import STAGES, STEP3_START, SYSTEM_PROMPT, Paths, Stage

# 복사할 필요가 없는 것(실행하면서 생긴 찌꺼기).
IGNORED = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc", ".venv", ".mypy_cache", ".ruff_cache")


class NotReady(RuntimeError):
    """실행에 필요한 파일이 없다."""


@dataclass(frozen=True)
class Run:
    """실행 하나. folder 아래에 이 실행의 모든 것이 모인다."""

    id: str
    stage: Stage
    folder: Path

    @property
    def workspace(self) -> Path:
        """Codex가 작업하는 주차 레포 복사본."""
        return self.folder / "workspace"

    @property
    def instructions(self) -> Path:
        """이 실행에 쓴 작업 지침의 사본. 시스템 프롬프트는 들어 있지 않다."""
        return self.folder / "AGENTS.md"

    @property
    def request(self) -> Path:
        return self.folder / "request.md"

    @property
    def events(self) -> Path:
        return self.folder / "events.jsonl"

    @property
    def stderr(self) -> Path:
        return self.folder / "codex-stderr.txt"

    @property
    def last_message(self) -> Path:
        return self.folder / "last-message.txt"

    @property
    def grade(self) -> Path:
        return self.folder / "grade.json"

    @property
    def summary(self) -> Path:
        return self.folder / "summary.json"


def new_run_id(now: datetime | None = None) -> str:
    """시간순으로 정렬되는 실행 ID."""
    moment = now or datetime.now()
    return moment.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


def my_instructions(paths: Paths) -> Path:
    """수강생의 작업 지침 파일. 아직 없으면 3단계 시작본을 복사해 만든다."""
    target = paths.my_agents_md
    if not target.exists():
        start = paths.agents_md / STEP3_START
        if not start.exists():
            raise NotReady(f"처음 지침 파일이 없습니다: {start}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(start, target)
    return target


def instructions_for(paths: Paths, stage: Stage) -> Path:
    if stage.instructions is None:
        return my_instructions(paths)
    source = paths.agents_md / stage.instructions
    if not source.exists():
        raise NotReady(f"지침 파일이 없습니다: {source}")
    return source


def system_prompt_for(paths: Paths) -> Path:
    source = paths.agents_md / SYSTEM_PROMPT
    if not source.exists():
        raise NotReady(f"실습 파일이 없습니다: {source}")
    return source


def compose_agents_md(system_prompt: str, work_instructions: str) -> str:
    """Codex가 읽는 AGENTS.md: 시스템 프롬프트를 앞에 두고 그 뒤에 작업 지침을 붙인다."""
    return system_prompt.rstrip("\n") + "\n\n" + work_instructions.lstrip("\n")


def request_for(paths: Paths, stage: Stage) -> Path:
    source = paths.tasks / stage.task / "request.md"
    if not source.exists():
        raise NotReady(f"과제 파일이 없습니다: {source}")
    return source


def prepare_run(paths: Paths, stage_key: str, run_id: str | None = None) -> Run:
    """실행 폴더를 만들고 주차 레포, AGENTS.md(시스템 프롬프트 + 작업 지침), 테스트 요청을 넣는다."""
    if stage_key not in STAGES:
        raise ValueError(f"모르는 단계입니다: {stage_key!r} (가능한 값: {', '.join(STAGES)})")
    stage = STAGES[stage_key]
    if not paths.parking_repo.is_dir():
        raise NotReady(f"프로젝트 폴더가 없습니다: {paths.parking_repo}")
    # 폴더를 만들기 전에 필요한 파일부터 확인한다. 준비가 안 됐으면 흔적을 남기지 않는다.
    system_prompt = system_prompt_for(paths)
    instructions = instructions_for(paths, stage)
    request = request_for(paths, stage)

    identifier = run_id or new_run_id()
    run = Run(id=identifier, stage=stage, folder=paths.run_history / identifier)
    run.folder.mkdir(parents=True, exist_ok=False)
    shutil.copytree(paths.parking_repo, run.workspace, ignore=IGNORED)
    agents_md = compose_agents_md(system_prompt.read_text(encoding="utf-8"), instructions.read_text(encoding="utf-8"))
    (run.workspace / "AGENTS.md").write_text(agents_md, encoding="utf-8")
    shutil.copyfile(instructions, run.instructions)
    shutil.copyfile(request, run.request)
    return run
