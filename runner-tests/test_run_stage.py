"""단계 하나를 끝까지 실행. 가짜 Codex로 실제 실행 경로를 탄다."""

from __future__ import annotations

import dataclasses
import json
import threading

import pytest

from runner.config import CodexNotFound, Paths, Settings
from runner.run_codex import build_command
from runner.run_history import list_runs, load_summary
from runner.run_stage import list_documents, run_stage


def test_a_finished_run_is_measured_and_graded(paths: Paths, settings: Settings) -> None:
    lines: list[str] = []
    summary = run_stage("step2", paths=paths, settings=settings, on_line=lines.append)
    assert summary["status"] == "completed"
    assert summary["label"].startswith("수정 예시")
    assert summary["conditions"]["model"] == "gpt-5.6-terra"
    assert summary["conditions"]["codex_version"] == "codex-cli 0.0.0-fake"
    # token 숫자 넷. 가짜 Codex는 세션 기록을 남기지 않으므로 호출 수는 알 수 없다.
    assert summary["tokens"]["new_input"] == 400
    assert summary["tokens"]["cached_input"] == 600
    assert summary["tokens"]["output"] == 50
    assert summary["tokens"]["calls"] is None
    assert summary["activity"] == {"steps": 5, "commands": 2, "failed_commands": 0, "file_changes": 1, "failed_file_changes": 0}
    # 목록만 본 문서는 빼고, 내용을 읽은 문서만 남는다.
    assert [entry["path"] for entry in summary["documents_read"]] == ["docs/할인감면규정_v2.3.md"]
    assert summary["documents_total"] == 43  # docs 아래 41개(목차 포함) + 최상위 README, CHANGELOG
    # 가짜 Codex는 쿠폰을 구현하지 않았으므로 채점은 실패다.
    assert summary["grade"]["status"] == "failed"
    assert summary["grade"]["existing_tests"]["passed"] is True
    assert summary["grade"]["checks"]["total"] == 24
    # 진행 상황이 실행 중에 한 줄씩 전달된다.
    assert json.loads(lines[0])["type"] == "thread.started"
    assert json.loads(lines[-1])["type"] == "turn.completed"
    # 같은 내용이 파일로 남는다.
    assert load_summary(paths.run_history / summary["id"]) == summary
    folder = paths.run_history / summary["id"]
    for name in ("AGENTS.md", "request.md", "events.jsonl", "codex-stderr.txt", "last-message.txt", "grade.json"):
        assert (folder / name).is_file(), name


def test_a_run_that_changed_nothing_is_not_graded(paths, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "no-change")
    summary = run_stage("step1", paths=paths, settings=settings)
    assert summary["status"] == "no-change"
    assert summary["grade"] is None
    assert summary["tokens"]["new_input"] == 400  # 측정값은 남긴다.


def test_a_failed_codex_run_keeps_its_logs(paths, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "fail")
    summary = run_stage("step1", paths=paths, settings=settings)
    assert summary["status"] == "codex-failed"
    assert summary["exit_code"] == 3
    assert summary["error"] == "가짜 실패"
    assert summary["grade"] is None
    assert (paths.run_history / summary["id"] / "events.jsonl").stat().st_size > 0


def test_unreadable_output_is_not_treated_as_success(paths, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "garbage")
    summary = run_stage("step1", paths=paths, settings=settings)
    assert summary["status"] == "codex-failed"


def test_time_limit_stops_the_run(paths, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "slow")
    summary = run_stage("step1", paths=paths, settings=dataclasses.replace(settings, timeout_seconds=2))
    assert summary["status"] == "timeout"
    assert summary["elapsed_seconds"] < 30
    assert summary["grade"] is None
    assert summary["activity"]["commands"] == 2  # 멈추기 전까지 한 일은 남는다.


def test_the_learner_can_stop_a_run(paths, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "slow")
    stop = threading.Event()
    threading.Timer(1.0, stop.set).start()
    summary = run_stage("step1", paths=paths, settings=settings, stop_event=stop)
    assert summary["status"] == "stopped"
    assert summary["elapsed_seconds"] < 30


def test_own_instructions_record_what_changed(paths: Paths, settings: Settings) -> None:
    first = run_stage("step3", paths=paths, settings=settings)
    assert first["uses_my_instructions"] is True
    assert first["instructions"]["changes"] == {"compared_with": "start", "added": [], "removed": []}
    paths.my_agents_md.write_text(
        paths.my_agents_md.read_text(encoding="utf-8") + "\n- 쿠폰 작업은 할인 규정만 볼 것\n", encoding="utf-8"
    )
    second = run_stage("step3", paths=paths, settings=settings)
    assert second["instructions"]["changes"] == {
        "compared_with": first["id"],
        "added": ["- 쿠폰 작업은 할인 규정만 볼 것"],
        "removed": [],
    }
    assert [run["id"] for run in list_runs(paths)] == [first["id"], second["id"]]


def test_missing_codex_is_reported_before_anything_is_created(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    with pytest.raises(CodexNotFound):
        run_stage("step1", paths=paths, settings=Settings())
    assert not paths.run_history.exists()


def test_a_codex_that_cannot_start_is_an_error(paths: Paths) -> None:
    summary = run_stage("step1", paths=paths, settings=Settings(codex_command=("no-such-program-here",)))
    assert summary["status"] == "error"
    assert "실행하지 못했습니다" in summary["error"]


def test_command_line_matches_what_was_tried_on_windows(tmp_path) -> None:
    settings = Settings()
    command = build_command(["codex.exe"], settings, tmp_path / "ws", tmp_path / "last.txt", os_name="nt")
    assert command == [
        "codex.exe", "-c", "windows.sandbox=unelevated",
        "exec", "--json", "--sandbox", "workspace-write", "--skip-git-repo-check",
        "-C", str(tmp_path / "ws"), "-o", str(tmp_path / "last.txt"),
        "--model", "gpt-5.6-terra", "-c", "model_reasoning_effort=medium", "-",
    ]  # fmt: skip
    # Windows가 아니면 Windows 샌드박스 옵션을 넘기지 않는다.
    assert "windows.sandbox=unelevated" not in build_command(["codex"], settings, tmp_path, tmp_path / "l", os_name="posix")
    # null이면 PC의 Codex 설정을 따른다.
    relaxed = dataclasses.replace(settings, windows_sandbox=None)
    assert "-c" not in build_command(["codex.exe"], relaxed, tmp_path, tmp_path / "l", os_name="nt")[:3]


def test_documents_are_everything_under_docs_plus_top_level_markdown(paths: Paths) -> None:
    documents = list_documents(paths.parking_repo)
    assert "docs/할인감면규정_v2.3.md" in documents
    assert "CHANGELOG.md" in documents and "README.md" in documents
    assert "AGENTS.md" not in documents
