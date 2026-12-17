"""실습 조건과 경로를 한곳에 모아 둔다.

PC마다 바꿔야 하는 값은 실습 레포 최상위의 settings.json에 적는다(없으면 기본값).
이 러너는 Codex의 전역 설정(~/.codex)을 고치지 않는다.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]

# 수강생이 3단계에서 처음 받는 지침.
STEP3_START = "step3-start.md"
# 시스템 프롬프트: 어떤 방식으로 일하든 똑같이 들어가는 고정 부분. 수강생 화면에는 보이지 않는다.
# (Codex 자체의 시스템 프롬프트가 아니라, 우리가 AGENTS.md 맨 앞에 붙이는 글을 이렇게 부른다.)
SYSTEM_PROMPT = "system-prompt.md"

# 실습의 고정 조건. 모든 수강생이 같은 모델과 추론 강도로 실행해야 결과를 비교할 수 있으므로
# PC별 설정(settings.json)으로는 바꿀 수 없다. 바꾸려면 여기를 고친다.
FIXED_MODEL = "gpt-6.1-terra"  # 2026-12-16 gpt-6-luna에서 바꿈(루나는 전부 읽는 기본 방식도 통과하지 못했다)
FIXED_REASONING_EFFORT = "medium"  # 2026-12-17 low에서 올림
FIXED_SETTINGS = ("model", "reasoning_effort")

SANDBOX_MODES = ("read-only", "workspace-write", "danger-full-access")
WINDOWS_SANDBOXES = ("unelevated", "elevated", "mxc")


@dataclass(frozen=True)
class Stage:
    """실습의 한 단계. instructions는 그 단계의 작업 지침 파일이고, None이면 수강생이 고친 작업 지침을 쓴다.

    step1, step2 같은 키는 내부에서만 쓰는 이름이다. 화면에는 "기본 방식"처럼 보인다.
    """

    key: str
    label: str
    task: str
    instructions: str | None


STAGES: dict[str, Stage] = {
    "step1": Stage("step1", "기본 방식: 문서를 모두 읽고 시작하는 작업 지침", "coupon-task", "step1-read-everything.md"),
    "step2": Stage("step2", "수정 예시: 목차를 먼저 확인하고 상세 내용은 필요한 시점에 조회하는 작업 지침", "coupon-task", "step2-read-on-demand.md"),
    "step3": Stage("step3", "직접 설계: 직접 고친 작업 지침", "coupon-task", None),
    "new-task": Stage("new-task", "일반화 과제: 직접 설계한 지침을 다른 과제에 적용", "new-task", None),
}


@dataclass(frozen=True)
class Paths:
    """실습 레포 안의 위치. work_root 아래에는 실행하면서 생기는 것만 둔다."""

    root: Path
    work_root: Path

    @classmethod
    def for_root(cls, root: Path = REPO_ROOT, work_root: Path | None = None) -> "Paths":
        # Codex는 작업 폴더로 옮겨 가서 실행되므로, 경로는 어디서 보아도 같은 절대 경로로 둔다.
        root = Path(root).resolve()
        return cls(root=root, work_root=Path(work_root).resolve() if work_root else root)

    @property
    def parking_repo(self) -> Path:
        return self.root / "parking-repo"

    @property
    def tasks(self) -> Path:
        return self.root / "tasks"

    @property
    def agents_md(self) -> Path:
        return self.root / "agents-md"

    @property
    def settings_file(self) -> Path:
        return self.root / "settings.json"

    @property
    def my_agents_md(self) -> Path:
        return self.work_root / "my-agents-md" / "AGENTS.md"

    @property
    def my_answers(self) -> Path:
        """실행 화면의 "생각해 볼 질문"에 수강생이 적은 답."""
        return self.work_root / "my-answers" / "answers.json"

    @property
    def run_history(self) -> Path:
        return self.work_root / "run-history"


@dataclass(frozen=True)
class Settings:
    """Codex를 실행하는 조건. 같은 조건으로 실행한 결과끼리 비교한다."""

    model: str | None = FIXED_MODEL
    reasoning_effort: str | None = FIXED_REASONING_EFFORT
    timeout_seconds: int = 900
    # Codex가 실행하는 명령의 권한 범위. workspace-write: 작업 폴더 안에서만 쓰기, 네트워크 차단.
    sandbox: str = "workspace-write"
    # Windows 전용. None이면 그 PC의 Codex 설정을 그대로 따른다.
    windows_sandbox: str | None = "unelevated"
    # None이면 PATH에서 찾는다. 직접 지정하려면 ["C:/.../codex.exe"]처럼 적는다.
    codex_command: tuple[str, ...] | None = None

    def validate(self) -> "Settings":
        if self.sandbox not in SANDBOX_MODES:
            raise ValueError(f"sandbox는 {', '.join(SANDBOX_MODES)} 중 하나여야 합니다: {self.sandbox!r}")
        if self.windows_sandbox is not None and self.windows_sandbox not in WINDOWS_SANDBOXES:
            raise ValueError(
                f"windows_sandbox는 {', '.join(WINDOWS_SANDBOXES)} 또는 null이어야 합니다: {self.windows_sandbox!r}"
            )
        if not isinstance(self.timeout_seconds, int) or not 10 <= self.timeout_seconds <= 3600:
            raise ValueError("timeout_seconds는 10~3600 사이의 정수여야 합니다.")
        return self

    def for_record(self) -> dict:
        """실행 기록에 남길 값."""
        return {
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "timeout_seconds": self.timeout_seconds,
            "sandbox": self.sandbox,
            "windows_sandbox": self.windows_sandbox if os.name == "nt" else None,
        }


def load_settings(paths: Paths) -> Settings:
    """settings.json이 있으면 그 값으로 기본값을 덮어쓴다."""
    settings = Settings()
    if paths.settings_file.exists():
        try:
            data = json.loads(paths.settings_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"settings.json을 읽을 수 없습니다: {error}") from None
        if not isinstance(data, dict):
            raise ValueError("settings.json은 { } 형태여야 합니다.")
        known = {name for name in Settings.__dataclass_fields__}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"settings.json에 모르는 항목이 있습니다: {', '.join(unknown)}")
        fixed = sorted(set(data) & set(FIXED_SETTINGS))
        if fixed:
            raise ValueError(
                f"{', '.join(fixed)}은(는) 실습의 고정 조건이라 settings.json으로 바꿀 수 없습니다."
            )
        if data.get("codex_command") is not None:
            command = data["codex_command"]
            if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
                raise ValueError("codex_command는 문자열 목록이어야 합니다.")
            data["codex_command"] = tuple(command)
        settings = replace(settings, **data)
    return settings.validate()


class CodexNotFound(RuntimeError):
    """Codex 실행 파일을 찾지 못했다."""


def find_codex(
    explicit: tuple[str, ...] | None = None,
    *,
    which: Callable[[str], str | None] = shutil.which,
    os_name: str = os.name,
) -> list[str]:
    """Codex를 실행할 명령을 돌려준다. 설치 방법이 달라도 같은 방식으로 부를 수 있게 한다.

    - 설치 스크립트로 설치한 경우: codex.exe를 그대로 실행한다.
    - npm으로 설치한 경우: Windows에서는 codex.cmd(배치 파일)가 생긴다. 배치 파일을 거치면
      따옴표나 특수문자가 든 인자가 깨질 수 있으므로, 그 배치 파일이 하는 일(node로 codex.js 실행)을
      직접 한다.
    """
    if explicit:
        return list(explicit)
    found = which("codex")
    if not found:
        raise CodexNotFound(
            "Codex를 찾을 수 없습니다. Codex CLI가 설치되어 있고 PATH에 있는지 확인하세요."
        )
    path = Path(found)
    if os_name == "nt" and path.suffix.lower() in (".cmd", ".bat"):
        script = path.parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        bundled_node = path.parent / "node.exe"
        node = str(bundled_node) if bundled_node.exists() else which("node")
        if script.exists() and node:
            return [node, str(script)]
    return [str(path)]
