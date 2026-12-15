"""실습 시작 프로그램. start.bat이 찾은 Python으로 이 파일을 실행한다(직접 실행해도 된다).

하는 일 (순서대로):
  1. Python 버전을 다시 확인한다. 누가 이 파일을 직접 실행한 경우를 대비한다.
     실습 사이트가 이미 실행 중이면 그 사이트를 열고 멈춘다(start.bat을 두 번 실행한 경우).
  2. 실습 폴더 안에 가상환경(.venv)을 만들고 requirements.txt(pytest)를 설치한다. 이미 있으면 건너뛴다.
     윈도우면 테스트 임시 폴더가 샌드박스에서 막히지 않게 하는 조치도 한다: 이 Python의 mkdir(mode=0o700)이
     "만든 사람만 접근" 폴더를 만들면 runner/venv_sitecustomize.py를 가상환경에 넣고, 막힌 채 남은 테스트 임시 폴더를 지운다.
     관리자 권한으로 잠겨 지울 수 없으면 실습 전용 작업 공간을 쓸지 묻고, y를 누르면 그렇게 진행한다.
  3. 가상환경의 Python으로 이 파일을 다시 실행한다.
  4. Codex가 설치되어 있는지, 로그인되어 있는지 확인한다.
  5. Codex 샌드박스 안에서 명령이 실행되는지 확인한다. 모델은 부르지 않는다.
     안 되면 샌드박스 없이 진행할지 묻고, y를 누르면 이번 실행에 한해 샌드박스 없이 진행한다.
  6. 4, 5에서 막히면 무엇이 안 됐고 무엇을 해야 하는지 알려 주고 멈춘다.
  7. 빈 포트에 사이트를 열고 브라우저를 띄운다.
  8. 창에서 Ctrl+C를 누르면 실행 중인 Codex를 멈추고 사이트를 닫는다.

종료 코드: 0 정상 종료 또는 취소 / 2 이유와 할 일을 안내하고 멈춤(start.bat은 창만 멈춰 둔다) /
그 밖의 코드는 예상하지 못한 오류다.

1번이 오래된 Python에서도 안내를 띄울 수 있도록, 이 파일은 Python 3.8에서도 읽히는 문법만 쓴다.
"""

import argparse
import os
import platform
import secrets
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from typing import Callable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 10)
VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
# 설치를 마친 requirements.txt의 내용. 목록이 바뀌면 다시 설치한다.
INSTALLED = VENV / "practice-requirements.txt"
STEPS = 5
INDENT = " " * 8

# Codex 실행 조건(--sandbox)과 같은 범위의 샌드박스 프로필.
SANDBOX_PROFILES = {"workspace-write": ":workspace", "read-only": ":read-only"}
SANDBOX_TIMEOUT = 180
# 샌드박스 안에서 실제 실행과 같은 일을 해 본다: 가상환경의 Python으로 pytest를 돌리고,
# 그 테스트가 작업 폴더에 파일을 쓰고 읽고 지운 뒤, pytest의 임시 폴더(tmp_path)에도 쓰고 읽는다.
# 임시 폴더까지 써 보는 것은 1단계의 테스트 임시 폴더 조치가 실제 샌드박스 안에서 통하는지 보려는 것이다.
# 통하지 않으면 PermissionError로 실패하고, 화면에 그 오류가 나온다.
SANDBOX_TEST = '''from pathlib import Path


def test_sandbox_check(tmp_path):
    path = Path("sandbox-check.txt")
    path.write_text("ok", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == "ok"
    path.unlink()
    probe = tmp_path / "probe.txt"
    probe.write_text("ok", encoding="utf-8")
    assert probe.read_text(encoding="utf-8") == "ok"
'''
SANDBOX_PASSED = "1 passed"
# ㅛ: 한글 입력 상태에서 y 키를 누르면 이렇게 들어온다.
YES = ("y", "yes", "ㅛ")


class Stop(Exception):
    """이유와 할 일을 안내하고 멈춘다. 인자는 화면에 보일 줄의 목록이다."""

    def __init__(self, lines: List[str]) -> None:
        super().__init__("\n".join(lines))
        self.lines = lines


def say(text: str = "") -> None:
    print(text, flush=True)


def step(number: int, text: str) -> None:
    say(f"  [{number}/{STEPS}] {text}")


def result(text: str) -> None:
    say(INDENT + text)


def last_lines(text: str, count: int = 12) -> List[str]:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    return lines[-count:]


def _runs(*command: object) -> bool:
    """명령이 오류 없이 끝나는지만 본다."""
    try:
        done = subprocess.run(
            [str(part) for part in command],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _capture(command: List[str], timeout: int, env: Optional[dict] = None, cwd: Optional[Path] = None) -> Tuple[int, str]:
    """명령을 실행하고 (종료 코드, 출력)을 돌려준다. 실행하지 못하면 종료 코드 -1과 그 이유."""
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, env=env, cwd=cwd)
    except subprocess.TimeoutExpired:
        return -1, f"{timeout}초 안에 끝나지 않았습니다."
    except OSError as error:
        return -1, str(error)
    output = done.stdout + b"\n" + done.stderr
    return done.returncode, output.decode("utf-8", errors="replace").strip()


# ---------------------------------------------------------------------------
# 1~3. Python과 가상환경
# ---------------------------------------------------------------------------


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def in_venv() -> bool:
    """지금 실습 폴더의 가상환경 안에서 실행 중인가."""
    return VENV.exists() and Path(sys.prefix).resolve() == VENV.resolve()


def environment_ready(python: Path) -> bool:
    if not python.exists() or not INSTALLED.exists():
        return False
    if INSTALLED.read_text(encoding="utf-8") != REQUIREMENTS.read_text(encoding="utf-8"):
        return False
    return _runs(python, "-c", "import pytest")


def prepare_environment(show_when_ready: bool = True) -> Path:
    """가상환경을 만들고 requirements.txt를 설치한다. 이미 되어 있으면 건너뛴다."""
    python = venv_python()
    if environment_ready(python):
        if show_when_ready:
            step(1, "실습용 Python 환경을 확인하는 중...")
            result("준비되어 있습니다.")
        fix_temp_folders_for_sandbox()
        return python

    step(1, "실습용 Python 환경을 준비하는 중...")
    python = _install_environment(python)
    fix_temp_folders_for_sandbox()
    return python


def _install_environment(python: Path) -> Path:
    # 가상환경이 없거나 망가졌으면 새로 만든다. 그 가상환경 안에서 실행 중이면 지울 수 없으므로 그대로 둔다.
    if not in_venv() and not _runs(python, "-m", "pip", "--version"):
        result("가상환경(.venv)을 만드는 중...")
        try:
            venv.EnvBuilder(with_pip=True, clear=True).create(VENV)
        except (OSError, subprocess.SubprocessError) as error:
            raise Stop([
                "실습 폴더 안에 가상환경(.venv)을 만들지 못했습니다.",
                f"  {error}",
                "실습 폴더에 쓸 수 있는지 확인한 뒤 다시 실행하세요.",
            ]) from None
    result("pytest를 설치하는 중... (인터넷 연결이 필요합니다)")
    try:
        code = subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(REQUIREMENTS)],
            cwd=ROOT,
        ).returncode
    except OSError as error:
        code, detail = -1, str(error)
    else:
        detail = ""
    if code != 0:
        raise Stop([
            "pytest를 설치하지 못했습니다." + (f" ({detail})" if detail else ""),
            "인터넷 연결을 확인한 뒤 다시 실행하세요. 계속 안 되면 위의 메시지를 진행자에게 보여 주세요.",
        ])
    INSTALLED.write_text(REQUIREMENTS.read_text(encoding="utf-8"), encoding="utf-8")
    result("준비했습니다.")
    return python


# ---------------------------------------------------------------------------
# 윈도우에서 하는 테스트 임시 폴더 조치. Codex가 돌리는 테스트와 채점이 권한 오류로 막히지 않게 한다.
#   1. 이 Python의 mkdir(mode=0o700)이 "만든 사람만 접근" 폴더를 만들면 가상환경에 sitecustomize.py를 넣는다.
#      버전으로 정하지 않고 직접 만들어 보고 정한다(3.12.10과 3.14에서 이렇게 동작하는 것을 확인했다).
#      까닭은 runner/venv_sitecustomize.py에 적었다.
#   2. 테스트 프로그램(pytest)이 사용자마다 같이 쓰는 임시 폴더(%TEMP%\pytest-of-<사용자>)를 점검한다.
#      샌드박스에서 쓸 수 없게 막혀 있으면 지우고, 관리자 권한으로 잠겨 지울 수 없으면
#      실습 전용 작업 공간을 만들어 쓸지 묻는다.
# ---------------------------------------------------------------------------

SITECUSTOMIZE_SOURCE = ROOT / "runner" / "venv_sitecustomize.py"
# pytest가 임시 폴더를 만들 위치를 바꾸는 환경 변수. 여기에 넣으면 Codex 실행과 채점이 물려받는다.
PYTEST_ROOT_VARIABLE = "PYTEST_DEBUG_TEMPROOT"
OWN_PYTEST_FOLDER = "practice1-pytest"


def mkdir_0o700_locks_folders(owner_only: Optional[Callable[[Path], bool]] = None) -> bool:
    """이 Python의 mkdir(mode=0o700)이 "만든 사람만 접근" 폴더를 만드는가(sitecustomize.py가 필요한가). 윈도우 전용.

    가상환경에 sitecustomize.py가 들어간 뒤의 가상환경 Python에서는 False가 나온다. 이미 조치된 상태라서다.
    """
    import tempfile

    owner_only = owner_only or _owner_only
    probe = Path(tempfile.gettempdir()) / f"practice1-mkdir-check-{secrets.token_hex(4)}"
    try:
        os.mkdir(probe, 0o700)
    except OSError:
        return False
    try:
        return owner_only(probe)
    finally:
        shutil.rmtree(probe, ignore_errors=True)


def venv_sitecustomize() -> Path:
    return VENV / "Lib" / "site-packages" / "sitecustomize.py"


def install_sitecustomize(target: Path) -> bool:
    """가상환경에 sitecustomize.py를 넣는다. 새로 넣었거나 내용을 바꿨으면 True."""
    source = SITECUSTOMIZE_SOURCE.read_bytes()
    if target.exists() and target.read_bytes() == source:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source)
    return True


def pytest_temp_root(environ: Optional[dict] = None) -> Path:
    """pytest가 tmp_path를 만드는 폴더(%TEMP%\\pytest-of-<사용자>). pytest와 같은 방법으로 구한다."""
    import getpass
    import tempfile

    environ = os.environ if environ is None else environ
    base = environ.get(PYTEST_ROOT_VARIABLE) or tempfile.gettempdir()
    try:
        user = getpass.getuser()
    except (ImportError, OSError, KeyError):
        user = "unknown"
    return Path(base) / f"pytest-of-{user}"


def own_pytest_root() -> Path:
    """실습 전용 작업 공간. %TEMP% 안이라서 Codex 샌드박스도 쓸 수 있다."""
    import tempfile

    return Path(tempfile.gettempdir()) / OWN_PYTEST_FOLDER


def _owner_only(folder: Path) -> bool:
    """위 폴더의 권한을 물려받지 않게 막혀 있는가(mkdir(mode=0o700)으로 만든 폴더가 이렇다). 윈도우 전용."""
    import ctypes
    import ctypes.wintypes as w

    advapi = ctypes.WinDLL("advapi32")
    kernel = ctypes.WinDLL("kernel32")
    advapi.GetNamedSecurityInfoW.argtypes = [
        w.LPCWSTR, ctypes.c_int, w.DWORD,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi.GetSecurityDescriptorControl.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD)]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    # SE_FILE_OBJECT = 1, DACL_SECURITY_INFORMATION = 4
    if advapi.GetNamedSecurityInfoW(str(folder), 1, 4, None, None, None, None, ctypes.byref(descriptor)) != 0:
        return False
    try:
        control, revision = w.WORD(), w.DWORD()
        if not advapi.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            return False
        return bool(control.value & 0x1000)  # SE_DACL_PROTECTED
    finally:
        kernel.LocalFree(descriptor)


def pytest_folder_state(folder: Path, owner_only: Callable[[Path], bool] = _owner_only) -> str:
    """none: 없음 / ok: 써도 됨 / locked: 샌드박스에서 쓸 수 없음."""
    if not folder.is_dir():
        return "none"
    try:
        os.listdir(folder)
    except PermissionError:
        return "locked"  # 지금 권한으로는 열 수조차 없다(관리자 권한으로 만든 폴더)
    return "locked" if owner_only(folder) else "ok"


def check_pytest_folder(
    ask: Optional[Callable[[str], bool]] = None,
    environ: Optional[dict] = None,
    owner_only: Callable[[Path], bool] = _owner_only,
    own_root: Optional[Path] = None,
) -> None:
    """같이 쓰는 테스트 임시 폴더를 점검한다. 문제가 없으면 그냥 넘어간다."""
    ask = ask or ask_yes
    environ = os.environ if environ is None else environ
    if environ.get(PYTEST_ROOT_VARIABLE):
        return  # 이미 다른 위치(실습 전용 작업 공간)를 쓰고 있다
    folder = pytest_temp_root(environ)
    if pytest_folder_state(folder, owner_only) != "locked":
        return
    shutil.rmtree(folder, ignore_errors=True)
    if not folder.exists():
        result(f"샌드박스에서 쓸 수 없게 남아 있던 테스트 임시 폴더를 지웠습니다: {folder}")
        return
    result(f"테스트 임시 폴더가 관리자 권한으로 잠겨 있어 지우지 못했습니다: {folder}")
    say()
    say("  이대로면 Codex가 돌리는 테스트와 채점이 권한 오류로 실패합니다.")
    say("  이 실습만 쓰는 테스트 작업 공간을 따로 만들면, 이 폴더와 상관없이 진행할 수 있습니다.")
    if not ask("  실습 전용 작업 공간을 만들어 진행할까요? (y/n): "):
        raise Stop([
            "실습 전용 작업 공간을 만들지 않기로 해서 멈춥니다.",
            f"관리자 권한으로 이 폴더를 지운 뒤 다시 실행하세요: {folder}",
        ])
    own = own_root or own_pytest_root()
    own.mkdir(parents=True, exist_ok=True)
    environ[PYTEST_ROOT_VARIABLE] = str(own)
    result(f"실습 전용 작업 공간을 씁니다: {own}")


def fix_temp_folders_for_sandbox() -> None:
    if os.name != "nt":
        return
    if mkdir_0o700_locks_folders() and install_sitecustomize(venv_sitecustomize()):
        result("이 Python은 테스트 임시 폴더를 샌드박스에서 쓸 수 없게 만들어서, 그러지 않도록 하는 설정을 넣었습니다.")
    check_pytest_folder()


def run_in_venv(python: Path, argv: List[str]) -> int:
    """가상환경의 Python으로 이 파일을 다시 실행하고, 끝날 때까지 기다린다."""
    env = dict(os.environ)
    env["PATH"] = str(python.parent) + os.pathsep + env.get("PATH", "")
    env["VIRTUAL_ENV"] = str(VENV)
    env.pop("PYTHONHOME", None)
    process = subprocess.Popen([str(python), str(ROOT / "start.py"), *argv], cwd=ROOT, env=env)
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            # Ctrl+C는 가상환경 쪽 프로그램도 함께 받는다. 그쪽이 Codex와 사이트를 정리하고 끝날 때까지 기다린다.
            continue


# ---------------------------------------------------------------------------
# 4~6. Codex 확인
# ---------------------------------------------------------------------------


def check_codex(settings) -> List[str]:
    """Codex를 실행할 명령을 찾고, 실제로 실행되는지 본다."""
    from runner.config import CodexNotFound, find_codex

    step(2, "Codex 설치를 확인하는 중...")
    try:
        codex = find_codex(settings.codex_command)
    except CodexNotFound:
        raise Stop([
            "Codex를 찾지 못했습니다.",
            "Codex CLI를 설치한 뒤 다시 실행하세요. 설치가 어려우면 진행자에게 알려 주세요.",
        ]) from None
    code, output = _capture(codex + ["--version"], timeout=60)
    if code != 0 or not output:
        raise Stop([
            "Codex를 실행하지 못했습니다.",
            *(f"  | {line}" for line in last_lines(output)),
            "Codex CLI를 다시 설치한 뒤 실행하세요. 계속 안 되면 위의 메시지를 진행자에게 보여 주세요.",
        ])
    result(last_lines(output, 1)[0])
    return codex


def check_login(codex: List[str]) -> None:
    step(3, "Codex 로그인을 확인하는 중...")
    code, output = _capture(codex + ["login", "status"], timeout=60)
    if code != 0:
        raise Stop([
            "Codex에 로그인되어 있지 않습니다.",
            *(f"  | {line}" for line in last_lines(output, 3)),
            "명령 프롬프트에서 codex login을 실행해 로그인한 뒤, start.bat을 다시 실행하세요.",
        ])
    result("로그인되어 있습니다.")


def sandbox_name(settings, os_name: str = os.name) -> str:
    if os_name == "nt" and settings.windows_sandbox:
        return f"{settings.sandbox}, Windows {settings.windows_sandbox}"
    return settings.sandbox


def sandbox_check_command(codex: List[str], settings, workspace: Path, python: Path, os_name: str = os.name) -> List[str]:
    """실제 실행(codex exec)과 같은 샌드박스 설정으로, 모델 없이 명령 하나를 실행하는 명령."""
    command = list(codex) + ["sandbox"]
    if os_name == "nt" and settings.windows_sandbox:
        command += ["-c", f"windows.sandbox={settings.windows_sandbox}"]
    command += [
        "--include-managed-config",  # 실제 실행처럼 관리 정책도 적용한다
        "-P",
        SANDBOX_PROFILES[settings.sandbox],
        "-C",
        str(workspace),
        "--",
        str(python),
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "test_sandbox_check.py",
    ]
    return command


def try_sandbox(codex: List[str], settings, under: Path) -> Tuple[bool, List[str]]:
    """샌드박스 안에서 pytest를 돌려 본다. (통과 여부, 출력의 마지막 몇 줄)"""
    from runner.run_codex import child_environment

    under.mkdir(parents=True, exist_ok=True)
    # 실제 실행의 작업 폴더와 같은 곳(run-history 아래)에, 같은 방식(보통의 폴더 만들기)으로 만든다.
    # tempfile로 만들면 Windows의 일부 Python(3.12.10, 3.14에서 확인)에서 "만든 사람만 접근" 권한이 걸려,
    # 샌드박스가 그 폴더를 읽지 못하고 확인이 잘못 실패한다.
    workspace = under / f".sandbox-check-{secrets.token_hex(4)}"
    workspace.mkdir()
    try:
        (workspace / "test_sandbox_check.py").write_text(SANDBOX_TEST, encoding="utf-8")
        command = sandbox_check_command(codex, settings, workspace, Path(sys.executable))
        code, output = _capture(command, timeout=SANDBOX_TIMEOUT, env=child_environment(), cwd=workspace)
    finally:
        # 샌드박스가 만든 파일을 지우지 못하더라도 시작은 계속한다.
        shutil.rmtree(workspace, ignore_errors=True)
    return code == 0 and SANDBOX_PASSED in output, last_lines(output)


def ask_yes(prompt: str, read: Callable[[str], str] = input, interactive: Optional[bool] = None) -> bool:
    if interactive is None:
        interactive = sys.stdin is not None and sys.stdin.isatty()
    if not interactive:
        say(prompt + "(입력을 받을 수 없어 n으로 처리합니다)")
        return False
    try:
        answer = read(prompt)
    except EOFError:
        say()
        return False
    return answer.strip().lower() in YES


def check_sandbox(codex: List[str], settings, under: Path, ask: Callable[[str], bool] = ask_yes):
    """샌드박스를 확인하고, 이번 실행에 쓸 설정을 돌려준다."""
    from dataclasses import replace

    step(4, "Codex 샌드박스를 확인하는 중...")
    if settings.sandbox == "danger-full-access":
        result("settings.json에서 샌드박스를 쓰지 않도록 정해 두어 확인을 건너뜁니다.")
        return settings
    passed, lines = try_sandbox(codex, settings, under)
    if passed:
        result(f"샌드박스 안에서 명령이 실행됩니다. ({sandbox_name(settings)})")
        return settings

    result(f"샌드박스 안에서 명령을 실행하지 못했습니다. ({sandbox_name(settings)})")
    for line in lines:
        result(f"| {line}")
    say()
    say("  샌드박스 없이 진행할 수도 있습니다. 이때는 Codex가 실행하는 명령이 실습 폴더 밖의 파일도 고칠 수 있습니다.")
    if not ask("  샌드박스 없이 진행할까요? (y/n): "):
        raise Stop([
            "샌드박스 없이 진행하지 않기로 해서 멈춥니다.",
            "위의 메시지를 진행자에게 보여 주세요.",
        ])
    result("샌드박스 없이 진행합니다.")
    return replace(settings, sandbox="danger-full-access", windows_sandbox=None)


# ---------------------------------------------------------------------------
# 7~8. 사이트
# ---------------------------------------------------------------------------


def launch(args: argparse.Namespace) -> int:
    from runner.config import Paths, load_settings
    from runner.site_server import serve

    paths = Paths.for_root(ROOT)
    try:
        settings = load_settings(paths)
    except ValueError as error:
        raise Stop([
            "설정 파일(settings.json)을 읽지 못했습니다.",
            f"  {error}",
            "settings.json을 고치거나 지운 뒤 다시 실행하세요.",
        ]) from None
    codex = check_codex(settings)
    check_login(codex)
    settings = check_sandbox(codex, settings, paths.run_history)
    step(5, "실습 사이트를 여는 중...")
    say()
    return serve(args.port, not args.no_browser, paths=paths, settings=settings)


def running_site(port: int) -> Optional[str]:
    """이 PC에서 실습 사이트가 그 포트에 이미 떠 있으면 주소를, 아니면 None을 돌려준다."""
    import json
    import urllib.request

    address = f"http://127.0.0.1:{port}/"
    # 이 PC 안의 주소라서 프록시 설정을 거치지 않게 한다.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(address + "api/state", timeout=2) as response:
            data = json.load(response)
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and "practice" in data and "stages" in data:
        return address
    return None


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if sys.version_info < MIN_PYTHON:
        say(f"이 실습에는 Python 3.10 이상이 필요합니다. 지금 버전: {platform.python_version()}")
        say("Python 3.10 이상을 설치한 뒤 다시 실행하세요. 설치가 어려우면 진행자에게 알려 주세요.")
        return 2
    parser = argparse.ArgumentParser(description="실습 환경을 준비하고 실습 사이트를 연다.")
    parser.add_argument("--port", type=int, default=8765, help="사이트를 열 포트(쓰고 있으면 다음 번호)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저를 자동으로 열지 않는다")
    args = parser.parse_args(argv)
    existing = running_site(args.port)
    if existing:
        say(f"실습 사이트가 이미 실행 중입니다: {existing}")
        say("먼저 연 창에서 계속하세요. 브라우저로 그 사이트를 엽니다.")
        if not args.no_browser:
            import webbrowser

            webbrowser.open(existing)
        return 2
    try:
        if not in_venv():
            say("실습 환경을 준비합니다.")
            python = prepare_environment()
            return run_in_venv(python, argv)
        prepare_environment(show_when_ready=False)
        return launch(args)
    except Stop as stop:
        say()
        for line in stop.lines:
            say(line)
        return 2
    except KeyboardInterrupt:
        say()
        say("시작을 취소했습니다.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
