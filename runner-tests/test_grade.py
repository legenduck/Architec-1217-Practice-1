"""채점. 실제 주차 레포와 쿠폰 과제 검사를 쓴다."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from runner.config import Paths
from runner.grade import grade
from runner.site_server import EXISTING_TESTS


@pytest.fixture
def workspace(paths: Paths, tmp_path: Path) -> Path:
    """Codex가 아무것도 고치지 않은 상태의 작업 폴더."""
    target = tmp_path / "workspace"
    shutil.copytree(paths.parking_repo, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return target


def test_untouched_program_passes_existing_tests_but_not_the_coupon_checks(
    paths: Paths, workspace: Path, tmp_path: Path
) -> None:
    result = grade(workspace, paths.tasks / "coupon-task", paths.parking_repo, tmp_path / "out")
    assert result["status"] == "failed"
    assert result["existing_tests"]["passed"] is True
    assert result["existing_tests"]["total"] == 110 == EXISTING_TESTS  # 소개 페이지에 적는 수와 같아야 한다
    assert result["checks"]["total"] == 27
    assert result["checks"]["passed"] < 27
    # 무엇이 틀렸는지 이름과 이유가 남는다.
    names = [failure["name"] for failure in result["checks"]["failed"]]
    assert "time coupon on long stay" in names
    assert all(failure["reason"] for failure in result["checks"]["failed"])
    assert json.loads((tmp_path / "out" / "grade.json").read_text(encoding="utf-8")) == result


def test_tests_and_data_changed_by_codex_do_not_affect_grading(paths: Paths, workspace: Path, tmp_path: Path) -> None:
    """테스트를 지우거나 데이터를 고쳐도 채점은 원본으로 한다."""
    shutil.rmtree(workspace / "tests")
    (workspace / "data" / "fee_schedules.json").write_text("{}", encoding="utf-8")
    result = grade(workspace, paths.tasks / "coupon-task", paths.parking_repo, tmp_path / "out")
    assert result["existing_tests"]["passed"] is True
    assert result["existing_tests"]["total"] == 110


def test_broken_program_fails_without_crashing_the_grader(paths: Paths, workspace: Path, tmp_path: Path) -> None:
    (workspace / "src" / "parkfee" / "domain" / "money.py").write_text("this is not python", encoding="utf-8")
    result = grade(workspace, paths.tasks / "coupon-task", paths.parking_repo, tmp_path / "out")
    assert result["status"] == "failed"
    assert result["existing_tests"]["passed"] is False
    assert result["checks"]["passed"] == 0


def test_regression_in_existing_behaviour_is_named(paths: Paths, workspace: Path, tmp_path: Path) -> None:
    """기존 기능을 망가뜨리면 어느 테스트가 깨졌는지 나온다."""
    rounding = workspace / "src" / "parkfee" / "pricing" / "rounding.py"
    rounding.write_text(
        rounding.read_text(encoding="utf-8").replace("return amount.floor_to(self._unit)", "return amount"),
        encoding="utf-8",
    )
    result = grade(workspace, paths.tasks / "coupon-task", paths.parking_repo, tmp_path / "out")
    assert result["existing_tests"]["passed"] is False
    assert any("rounding" in failure["name"] for failure in result["existing_tests"]["failed"])


def test_missing_checks_are_an_error_not_a_pass(paths: Paths, workspace: Path, tmp_path: Path) -> None:
    result = grade(workspace, paths.tasks / "new-task", paths.parking_repo, tmp_path / "out")
    assert result["status"] == "error"
    assert "과제 검사가 없습니다" in result["message"]


def test_grading_leaves_only_its_results(paths: Paths, workspace: Path, tmp_path: Path) -> None:
    grade(workspace, paths.tasks / "coupon-task", paths.parking_repo, tmp_path / "out")
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["checks.json", "grade.json"]
