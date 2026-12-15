"""채점: Codex가 고친 주차 프로그램이 맞게 동작하는지 수강생 PC에서 바로 확인한다.

보는 것은 두 가지다.
  1. 기존 테스트: 주차 레포에 원래 있던 테스트가 고친 코드에서도 모두 통과하는가.
  2. 과제 검사:   과제 폴더의 grading.py가 요금을 직접 계산시켜 본 결과가 규정과 맞는가.

Codex가 테스트나 데이터를 고쳐서 통과시키는 일을 막기 위해, 테스트와 데이터는 원본을 쓰고
Codex가 고친 것 중에서는 프로그램 코드(src)만 가져온다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

TESTS_TIMEOUT = 300
CHECKS_TIMEOUT = 600


def _environment(source: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    env.update(
        PYTHONPATH=str(source),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    return env


def _run(command: list[str], cwd: Path, env: dict[str, str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
    )


def _build_grading_folder(workspace: Path, parking_repo: Path, folder: Path) -> None:
    """원본 테스트·데이터 + Codex가 고친 src."""
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc")
    shutil.copytree(parking_repo / "tests", folder / "tests", ignore=ignore)
    shutil.copytree(parking_repo / "data", folder / "data", ignore=ignore)
    for name in ("pyproject.toml",):
        if (parking_repo / name).exists():
            shutil.copyfile(parking_repo / name, folder / name)
    shutil.copytree(workspace / "src", folder / "src", ignore=ignore)


def _existing_tests(folder: Path, python: str) -> dict:
    report = folder / "existing-tests.xml"
    try:
        done = _run(
            [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml", str(report), "tests"],
            folder,
            _environment(folder / "src"),
            TESTS_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return {"passed": False, "total": 0, "failed": [], "message": "기존 테스트가 제한 시간 안에 끝나지 않았습니다."}
    total = failures = 0
    failed: list[dict] = []
    if report.exists():
        try:
            root = ET.parse(report).getroot()
        except ET.ParseError:
            root = None
        if root is not None:
            for suite in root.iter("testsuite"):
                total += int(suite.get("tests", 0))
                failures += int(suite.get("failures", 0)) + int(suite.get("errors", 0))
            for case in root.iter("testcase"):
                problem = case.find("failure")
                if problem is None:
                    problem = case.find("error")
                if problem is not None:
                    message = (problem.get("message") or "").strip().splitlines()
                    failed.append(
                        {
                            "name": f"{case.get('classname', '')}::{case.get('name', '')}",
                            "reason": message[0][:300] if message else "",
                        }
                    )
    result = {"passed": done.returncode == 0 and total > 0, "total": total, "failed_count": failures, "failed": failed}
    if total == 0:
        # 테스트를 하나도 모으지 못했다: 코드가 아예 불러와지지 않는 경우 등.
        result["message"] = (done.stdout + "\n" + done.stderr).strip()[-800:]
    return result


def _labels(task_dir: Path) -> dict:
    """검사의 한글 이름(없으면 검사 이름을 그대로 쓴다)."""
    try:
        data = json.loads((task_dir / "check-labels.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _task_checks(folder: Path, task_dir: Path, python: str, output: Path) -> dict:
    script = task_dir / "grading.py"
    if not script.exists():
        return {"passed": 0, "total": 0, "failed": [], "message": f"과제 검사가 없습니다: {script}", "error": True}
    if output.exists():
        output.unlink()
    try:
        done = _run([python, str(script), str(folder), "--output", str(output)], folder, _environment(folder / "src"), CHECKS_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"passed": 0, "total": 0, "failed": [], "message": "과제 검사가 제한 시간 안에 끝나지 않았습니다.", "error": True}
    if not output.exists():
        return {
            "passed": 0,
            "total": 0,
            "failed": [],
            "message": "과제 검사가 결과를 남기지 않았습니다.\n" + (done.stdout + "\n" + done.stderr).strip()[-800:],
            "error": True,
        }
    report = json.loads(output.read_text(encoding="utf-8"))
    checks = report.get("checks", [])
    labels = _labels(task_dir)

    def entry(check: dict, detailed: bool) -> dict:
        name = check.get("name", "")
        row = {"name": name, "label": labels.get(name, name), "passed": bool(check.get("passed"))}
        if detailed:
            # 무엇을 계산시켰고(case) 무엇을 기대했는데(expected) 무엇이 나왔는지(actual)
            row.update({key: check.get(key) for key in ("reason", "case", "expected", "actual")})
        return row

    return {
        "passed": sum(1 for check in checks if check.get("passed")),
        "total": len(checks),
        "failed": [entry(check, True) for check in checks if not check.get("passed")],
        "all": [entry(check, False) for check in checks],
    }


def grade(workspace: Path, task_dir: Path, parking_repo: Path, out_dir: Path, *, python: str = sys.executable) -> dict:
    """채점 결과를 돌려주고 out_dir/grade.json에도 남긴다.

    status: "passed" 모두 통과 / "failed" 틀린 것이 있음 / "error" 채점 자체를 못 함
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict = {"status": "error", "message": "", "existing_tests": None, "checks": None}
    folder = out_dir / "grading"
    try:
        if not (workspace / "src").is_dir():
            raise FileNotFoundError("작업 폴더에 src가 없습니다.")
        probe = subprocess.run([python, "-m", "pytest", "--version"], capture_output=True, text=True, timeout=60)
        if probe.returncode != 0:
            raise RuntimeError("pytest가 설치되어 있지 않아 채점할 수 없습니다.")
        _build_grading_folder(workspace, parking_repo, folder)
        tests = _existing_tests(folder, python)
        checks = _task_checks(folder, task_dir, python, out_dir / "checks.json")
        result["existing_tests"] = tests
        result["checks"] = checks
        if checks.get("error"):
            result["message"] = checks.get("message", "")
        else:
            passed = tests["passed"] and checks["total"] > 0 and checks["passed"] == checks["total"]
            result["status"] = "passed" if passed else "failed"
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        result["message"] = str(error)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    (out_dir / "grade.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
