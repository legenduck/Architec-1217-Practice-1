"""러너 테스트 공통 준비."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from runner.config import Paths, Settings  # noqa: E402

REAL_LOG = Path(__file__).parent / "real-logs" / "windows-0.173.0-unelevated-small"
FAKE_CODEX = Path(__file__).parent / "fake_codex.py"


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    """주차 레포·과제·지침은 실제 것을 읽고, 실행하면서 생기는 것은 임시 폴더에 둔다."""
    return Paths.for_root(REPO_ROOT, work_root=tmp_path)


@pytest.fixture
def settings() -> Settings:
    """가짜 Codex를 부르는 설정."""
    return Settings(codex_command=(sys.executable, str(FAKE_CODEX)), timeout_seconds=60)


@pytest.fixture(autouse=True)
def isolated_codex_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """테스트가 이 PC의 실제 Codex 기록을 읽지 않게 한다."""
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("FAKE_CODEX_MODE", raising=False)
