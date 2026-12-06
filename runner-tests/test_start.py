"""start.py: Codex 확인, 샌드박스 확인과 샌드박스 없이 진행하는 폴백."""

from __future__ import annotations

import os
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest

import start
from conftest import FAKE_CODEX
from runner.config import Settings

FAKE = [sys.executable, str(FAKE_CODEX)]


def test_sandbox_check_uses_the_same_sandbox_as_a_real_run(tmp_path: Path) -> None:
    settings = Settings()  # workspace-write, Windows unelevated
    python = Path("C:/practice/.venv/Scripts/python.exe")
    command = start.sandbox_check_command(["codex"], settings, tmp_path, python, os_name="nt")
    assert command[:4] == ["codex", "sandbox", "-c", "windows.sandbox=unelevated"]
    assert command[command.index("-P") + 1] == ":workspace"
    assert command[command.index("-C") + 1] == str(tmp_path)
    assert "--include-managed-config" in command
    assert command[command.index("--") + 1 :][:3] == [str(python), "-m", "pytest"]
    # Windows가 아니면 Windows 샌드박스 설정을 붙이지 않는다.
    posix = start.sandbox_check_command(["codex"], settings, tmp_path, python, os_name="posix")
    assert "windows.sandbox=unelevated" not in posix


def test_sandbox_that_works_keeps_the_settings(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    settings = Settings()
    asked = []
    chosen = start.check_sandbox(FAKE, settings, tmp_path / "run-history", ask=lambda prompt: asked.append(prompt) or True)
    assert chosen == settings
    assert asked == []
    assert "샌드박스 안에서 명령이 실행됩니다" in capsys.readouterr().out
    # 확인용 임시 폴더는 남기지 않는다.
    assert list((tmp_path / "run-history").iterdir()) == []


def test_sandbox_failure_and_yes_runs_without_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "sandbox-fail")
    chosen = start.check_sandbox(FAKE, Settings(), tmp_path, ask=lambda prompt: True)
    assert chosen.sandbox == "danger-full-access"
    assert chosen.windows_sandbox is None
    assert (chosen.model, chosen.reasoning_effort) == (Settings().model, Settings().reasoning_effort)
    out = capsys.readouterr().out
    assert "샌드박스를 만들 수 없습니다" in out  # 무엇이 안 됐는지 보여 준다
    assert "샌드박스 없이 진행합니다" in out


def test_sandbox_failure_and_no_stops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "sandbox-fail")
    with pytest.raises(start.Stop):
        start.check_sandbox(FAKE, Settings(), tmp_path, ask=lambda prompt: False)


def test_no_sandbox_in_settings_skips_the_check(tmp_path: Path) -> None:
    settings = replace(Settings(), sandbox="danger-full-access")
    # Codex를 부르지 않으므로 없는 명령이어도 된다.
    assert start.check_sandbox(["no-such-codex"], settings, tmp_path, ask=lambda prompt: False) == settings


@pytest.mark.parametrize("answer", ["y", "Y", "yes", " y ", "ㅛ"])
def test_yes_answers(answer: str) -> None:
    assert start.ask_yes("? ", read=lambda prompt: answer, interactive=True)


@pytest.mark.parametrize("answer", ["", "n", "no", "아니요", "yy"])
def test_other_answers_are_no(answer: str) -> None:
    assert not start.ask_yes("? ", read=lambda prompt: answer, interactive=True)


def test_no_terminal_means_no() -> None:
    def read(prompt: str) -> str:
        raise AssertionError("입력을 기다리면 안 된다")

    assert not start.ask_yes("? ", read=read, interactive=False)


def test_end_of_input_means_no() -> None:
    def read(prompt: str) -> str:
        raise EOFError

    assert not start.ask_yes("? ", read=read, interactive=True)


def test_codex_and_login(capsys: pytest.CaptureFixture) -> None:
    codex = start.check_codex(Settings(codex_command=tuple(FAKE)))
    start.check_login(codex)
    out = capsys.readouterr().out
    assert "codex-cli 0.0.0-fake" in out
    assert "로그인되어 있습니다" in out


def test_not_logged_in_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "logged-out")
    with pytest.raises(start.Stop) as stopped:
        start.check_login(FAKE)
    assert any("codex login" in line for line in stopped.value.lines)


def test_codex_not_found_stops(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(start.Stop) as stopped:
        start.check_codex(Settings())
    assert "Codex를 찾지 못했습니다." in stopped.value.lines


def test_codex_that_does_not_run_stops(tmp_path: Path) -> None:
    with pytest.raises(start.Stop) as stopped:
        start.check_codex(Settings(codex_command=(str(tmp_path / "codex.exe"),)))
    assert "Codex를 실행하지 못했습니다." in stopped.value.lines


# -- 윈도우에서 하는 테스트 임시 폴더 조치 ------------------------------------------------


@pytest.mark.parametrize("locked", [True, False])
def test_fix_is_decided_by_trying_mkdir(locked: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 버전이 아니라, mkdir(mode=0o700)으로 만든 폴더가 실제로 "만든 사람만 접근"인지로 정한다.
    import tempfile

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    seen = []

    def owner_only(path: Path) -> bool:
        seen.append(path)
        assert path.is_dir() and path.parent == tmp_path
        return locked

    assert start.mkdir_0o700_locks_folders(owner_only) is locked
    assert len(seen) == 1
    assert list(tmp_path.iterdir()) == []  # 시험 폴더는 지운다


def test_install_sitecustomize_copies_once(tmp_path: Path) -> None:
    target = tmp_path / "Lib" / "site-packages" / "sitecustomize.py"
    assert start.install_sitecustomize(target) is True
    assert target.read_bytes() == start.SITECUSTOMIZE_SOURCE.read_bytes()
    assert start.install_sitecustomize(target) is False  # 같은 내용이면 다시 쓰지 않는다
    target.write_text("# 예전 내용\n", encoding="utf-8")
    assert start.install_sitecustomize(target) is True  # 내용이 다르면 바꾼다


def run_sitecustomize(monkeypatch: pytest.MonkeyPatch, platform: str) -> list:
    """sitecustomize를 실행해 os.mkdir이 받는 mode를 기록한다. monkeypatch가 os.mkdir을 되돌린다."""
    calls = []
    monkeypatch.setattr(os, "mkdir", lambda path, mode=0o777, *, dir_fd=None: calls.append(mode))
    monkeypatch.setattr(sys, "platform", platform)
    exec(compile(start.SITECUSTOMIZE_SOURCE.read_text(encoding="utf-8"), "sitecustomize", "exec"), {})
    os.mkdir("a", 0o700)
    os.mkdir("b", 0o755)
    os.mkdir("c")
    return calls


def test_sitecustomize_drops_only_0o700_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_sitecustomize(monkeypatch, "win32") == [0o777, 0o755, 0o777]


def test_sitecustomize_does_nothing_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_sitecustomize(monkeypatch, "linux") == [0o700, 0o755, 0o777]


def test_pytest_temp_root_follows_pytest(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import getpass

    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(tmp_path))
    assert start.pytest_temp_root() == tmp_path / f"pytest-of-{getpass.getuser()}"


def test_pytest_folder_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "pytest-of-learner"
    assert start.pytest_folder_state(folder, owner_only=lambda path: True) == "none"
    folder.mkdir()
    assert start.pytest_folder_state(folder, owner_only=lambda path: False) == "ok"
    assert start.pytest_folder_state(folder, owner_only=lambda path: True) == "locked"
    # 관리자 권한으로 만든 폴더처럼 열 수조차 없으면 막힌 것으로 본다.
    real_listdir = os.listdir

    def denied(path=None):
        if Path(path) == folder:
            raise PermissionError(5, "액세스가 거부되었습니다")
        return real_listdir(path)

    monkeypatch.setattr(os, "listdir", denied)
    assert start.pytest_folder_state(folder, owner_only=lambda path: False) == "locked"


def make_locked_folder(tmp_path: Path) -> tuple:
    environ = {"TEMP": str(tmp_path), "TMP": str(tmp_path)}
    folder = start.pytest_temp_root({start.PYTEST_ROOT_VARIABLE: str(tmp_path)})
    (folder / "pytest-0").mkdir(parents=True)
    return environ, folder


def never_ask(prompt: str) -> bool:
    raise AssertionError("묻지 않아야 한다")


def test_locked_folder_that_can_be_deleted_is_deleted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    environ, folder = make_locked_folder(tmp_path)
    monkeypatch.setattr(start, "pytest_temp_root", lambda environ=None: folder)
    start.check_pytest_folder(ask=never_ask, environ=environ, owner_only=lambda path: True, own_root=tmp_path / "own")
    assert not folder.exists()
    assert start.PYTEST_ROOT_VARIABLE not in environ  # 지웠으니 전용 공간은 쓰지 않는다


def test_folder_without_problem_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    environ, folder = make_locked_folder(tmp_path)
    monkeypatch.setattr(start, "pytest_temp_root", lambda environ=None: folder)
    start.check_pytest_folder(ask=never_ask, environ=environ, owner_only=lambda path: False, own_root=tmp_path / "own")
    assert folder.exists()
    assert start.PYTEST_ROOT_VARIABLE not in environ


def test_undeletable_folder_and_yes_uses_own_space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    environ, folder = make_locked_folder(tmp_path)
    monkeypatch.setattr(start, "pytest_temp_root", lambda environ=None: folder)
    monkeypatch.setattr(start.shutil, "rmtree", lambda path, ignore_errors=False: None)  # 관리자 권한 폴더처럼 지워지지 않음
    own = tmp_path / "own"
    start.check_pytest_folder(ask=lambda prompt: True, environ=environ, owner_only=lambda path: True, own_root=own)
    assert environ[start.PYTEST_ROOT_VARIABLE] == str(own)
    assert own.is_dir()
    assert "관리자 권한으로 잠겨" in capsys.readouterr().out


def test_undeletable_folder_and_no_stops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    environ, folder = make_locked_folder(tmp_path)
    monkeypatch.setattr(start, "pytest_temp_root", lambda environ=None: folder)
    monkeypatch.setattr(start.shutil, "rmtree", lambda path, ignore_errors=False: None)
    with pytest.raises(start.Stop) as stopped:
        start.check_pytest_folder(ask=lambda prompt: False, environ=environ, owner_only=lambda path: True, own_root=tmp_path / "own")
    assert any(str(folder) in line for line in stopped.value.lines)
    assert start.PYTEST_ROOT_VARIABLE not in environ


def test_own_space_already_chosen_skips_the_check(tmp_path: Path) -> None:
    # start.py는 두 번 돈다(처음 Python, 가상환경 Python). 처음에 정했으면 두 번째에는 다시 묻지 않는다.
    environ = {start.PYTEST_ROOT_VARIABLE: str(tmp_path / "own")}
    start.check_pytest_folder(ask=never_ask, environ=environ, owner_only=lambda path: True)
    assert environ == {start.PYTEST_ROOT_VARIABLE: str(tmp_path / "own")}


# -- 실습 사이트가 이미 떠 있을 때 (start.bat을 두 번 실행) -----------------------------------


def serve_in_background(server) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def test_running_site_is_found(paths, settings) -> None:
    from runner.site_server import Practice, make_server

    server = make_server(Practice(paths, settings))
    serve_in_background(server)
    try:
        port = server.server_address[1]
        assert start.running_site(port) == f"http://127.0.0.1:{port}/"
    finally:
        server.shutdown()
        server.server_close()


def test_other_program_on_the_port_is_not_our_site() -> None:
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Other(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"hello": "world"}')

        def log_message(self, *args) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Other)
    serve_in_background(server)
    try:
        assert start.running_site(server.server_address[1]) is None
    finally:
        server.shutdown()
        server.server_close()


def test_nothing_on_the_port() -> None:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert start.running_site(port) is None


def test_second_start_stops_and_points_to_the_first(paths, settings, capsys: pytest.CaptureFixture) -> None:
    from runner.site_server import Practice, make_server

    server = make_server(Practice(paths, settings))
    serve_in_background(server)
    try:
        port = server.server_address[1]
        assert start.main(["--port", str(port), "--no-browser"]) == 2
        assert "실습 사이트가 이미 실행 중입니다" in capsys.readouterr().out
    finally:
        server.shutdown()
        server.server_close()
