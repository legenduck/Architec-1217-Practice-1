"""run_codex: Codex를 띄우는 방식과, 멈추라는 요청이 있었을 때의 기록."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from runner.run_codex import process_group_options, run_codex


def test_codex_runs_in_its_own_process_group() -> None:
    # 윈도우: 창의 Ctrl+C가 Codex에 바로 가지 않게 새 프로세스 그룹으로 띄운다(CREATE_NEW_PROCESS_GROUP = 0x200).
    assert process_group_options("nt") == {"creationflags": 0x200}
    assert process_group_options("posix") == {"start_new_session": True}


def quick_run(tmp_path: Path, stop: threading.Event | None):
    return run_codex(
        [sys.executable, "-c", "print('done')"],
        prompt="",
        workspace=tmp_path,
        events_path=tmp_path / "events.jsonl",
        stderr_path=tmp_path / "stderr.txt",
        timeout_seconds=30,
        stop_event=stop,
    )


def test_stop_request_is_recorded_as_stopped_even_if_codex_ended_first(tmp_path: Path) -> None:
    # 창의 Ctrl+C가 Codex에도 전달돼 Codex가 먼저 꺼져도, 멈추라는 요청이 있었으면 "중단"이다.
    stop = threading.Event()
    stop.set()
    assert quick_run(tmp_path, stop).status == "stopped"


def test_run_without_stop_request_is_finished(tmp_path: Path) -> None:
    assert quick_run(tmp_path, threading.Event()).status == "finished"
    assert quick_run(tmp_path, None).status == "finished"
