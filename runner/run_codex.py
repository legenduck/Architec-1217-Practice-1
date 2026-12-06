"""Codex를 사람 없이 한 번 실행하고, 내보내는 이벤트를 줄 단위로 기록한다.

Codex가 이벤트를 내보내는 즉시 파일에 쓰고 on_line으로도 넘기므로,
사이트가 실행 중에 진행 상황을 그릴 수 있다.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import Settings


@dataclass(frozen=True)
class CodexResult:
    """실행이 어떻게 끝났는지. 과제를 잘했는지는 여기서 판단하지 않는다."""

    # finished: Codex가 스스로 끝남 / timeout: 제한 시간 초과로 중단 /
    # stopped: 사용자가 중단 / start-failed: 실행 자체를 못 함
    status: str
    exit_code: int | None
    elapsed_seconds: float
    error: str = ""


def build_command(
    codex: list[str],
    settings: Settings,
    workspace: Path,
    last_message: Path,
    *,
    os_name: str = os.name,
) -> list[str]:
    """codex exec 명령을 만든다. 요청문은 표준 입력으로 넘긴다(마지막의 '-')."""
    command = list(codex)
    if os_name == "nt" and settings.windows_sandbox:
        command += ["-c", f"windows.sandbox={settings.windows_sandbox}"]
    command += [
        "exec",
        "--json",  # 진행 상황을 한 줄에 이벤트 하나씩 출력
        "--sandbox",
        settings.sandbox,
        "--skip-git-repo-check",  # 작업 폴더가 Git 저장소가 아니어도 실행(Git 설치 불필요)
        "-C",
        str(workspace),
        "-o",
        str(last_message),
    ]
    if settings.model:
        command += ["--model", settings.model]
    if settings.reasoning_effort:
        command += ["-c", f"model_reasoning_effort={settings.reasoning_effort}"]
    command.append("-")
    return command


def child_environment() -> dict[str, str]:
    """Codex와 그 안에서 실행되는 명령이 쓸 환경 변수.

    PC의 인증 정보와 설정은 건드리지 않는다. 바꾸는 것은 두 가지뿐이다.
    - 지금 이 러너를 실행 중인 파이썬(테스트 도구가 설치된 것)을 PATH 맨 앞에 둔다.
    - 파이썬 프로그램의 출력을 UTF-8로 맞춘다(Windows에서 한글이 깨지지 않게).
    """
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    if sys.prefix != sys.base_prefix:
        env["VIRTUAL_ENV"] = sys.prefix
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def process_group_options(os_name: str = os.name) -> dict:
    """Codex를 실습 창과 다른 프로세스 그룹으로 띄운다.

    창에서 누른 Ctrl+C가 Codex에 바로 가지 않고 러너만 받게 하려는 것이다. 그래야 러너가 Codex를
    멈추고 "중단"으로 기록할 수 있다. 멈출 때는 _stop_process_tree가 Codex와 그 아래 명령을 함께 끝낸다.
    """
    if os_name == "nt":
        # 윈도우에만 있는 이름이라, 다른 OS에서 이 함수를 시험할 때를 위해 값(0x200)도 적어 둔다.
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}
    return {"start_new_session": True}


def _stop_process_tree(process: subprocess.Popen) -> None:
    """Codex와 Codex가 띄운 명령을 함께 끝낸다."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def run_codex(
    command: list[str],
    prompt: str,
    workspace: Path,
    events_path: Path,
    stderr_path: Path,
    timeout_seconds: int,
    *,
    on_line: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
    env: dict[str, str] | None = None,
) -> CodexResult:
    """Codex를 실행하고 끝날 때까지 기다린다."""
    started = time.monotonic()
    events_path.parent.mkdir(parents=True, exist_ok=True)
    with events_path.open("wb") as events_file, stderr_path.open("wb") as stderr_file:
        try:
            process = subprocess.Popen(
                command,
                cwd=workspace,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr_file,
                env=env if env is not None else child_environment(),
                **process_group_options(),
            )
        except OSError as error:
            return CodexResult("start-failed", None, 0.0, f"Codex를 실행하지 못했습니다: {error}")

        def pump() -> None:
            assert process.stdout is not None
            for raw in process.stdout:
                events_file.write(raw)
                events_file.flush()
                if on_line is not None:
                    try:
                        on_line(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
                    except Exception:  # 화면 쪽 오류가 실행을 멈추게 두지 않는다.
                        pass

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        try:
            assert process.stdin is not None
            process.stdin.write(prompt.encode("utf-8"))
            process.stdin.close()
        except OSError:
            pass  # Codex가 입력을 읽기 전에 끝난 경우. 종료 코드로 드러난다.

        status = "finished"
        deadline = started + timeout_seconds
        while True:
            try:
                process.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if stop_event is not None and stop_event.is_set():
                    status = "stopped"
                elif time.monotonic() >= deadline:
                    status = "timeout"
                else:
                    continue
                _stop_process_tree(process)
                break
            except KeyboardInterrupt:
                status = "stopped"
                _stop_process_tree(process)
                break
        reader.join(timeout=10)
    if status == "finished" and stop_event is not None and stop_event.is_set():
        # 멈추라는 요청이 있었는데 Codex가 먼저 끝난 경우(예: Ctrl+C가 Codex에도 전달됨)도 중단으로 기록한다.
        status = "stopped"
    return CodexResult(status, process.returncode, round(time.monotonic() - started, 1))


def codex_version(codex: list[str]) -> str | None:
    """실행 조건을 기록하려고 버전을 읽는다. 못 읽어도 실행은 계속한다."""
    try:
        done = subprocess.run(codex + ["--version"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None
