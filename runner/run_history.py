"""실행 기록: 실행마다의 요약을 저장하고 다시 읽는다. 지침에서 무엇을 고쳤는지도 뽑는다."""

from __future__ import annotations

import difflib
import json
from pathlib import Path

from .config import STEP3_START, Paths


def save_summary(run_folder: Path, summary: dict) -> None:
    """쓰는 도중에 읽혀도 깨진 파일이 보이지 않도록 임시 파일에 쓴 뒤 바꿔치기한다."""
    target = run_folder / "summary.json"
    temporary = run_folder / "summary.json.tmp"
    temporary.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)


def load_summary(run_folder: Path) -> dict | None:
    path = run_folder / "summary.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def list_runs(paths: Paths) -> list[dict]:
    """실행 기록 전부, 오래된 것부터. 실행 ID가 시각으로 시작하므로 이름순이 곧 시간순이다."""
    if not paths.run_history.is_dir():
        return []
    runs = []
    for folder in sorted(paths.run_history.iterdir()):
        if folder.is_dir():
            summary = load_summary(folder)
            if summary is not None:
                runs.append(summary)
    return runs


def changed_sentences(before: str, after: str) -> dict:
    """지침에서 고친 문장. 빈 줄과 앞뒤 공백의 차이는 무시한다."""
    old = [line.strip() for line in before.splitlines() if line.strip()]
    new = [line.strip() for line in after.splitlines() if line.strip()]
    added: list[str] = []
    removed: list[str] = []
    for line in difflib.ndiff(old, new):
        if line.startswith("+ "):
            added.append(line[2:])
        elif line.startswith("- "):
            removed.append(line[2:])
    return {"added": added, "removed": removed}


def compare_with_previous(paths: Paths, run_id: str, instructions: str) -> dict:
    """수강생의 지침이 직전에 실행한 수강생의 지침에서 어떻게 달라졌는지.

    직전 실행이 없으면 3단계 시작본과 비교한다.
    """
    previous = None
    for summary in list_runs(paths):
        if summary.get("id") == run_id:
            break
        if summary.get("uses_my_instructions"):
            previous = summary
    if previous is not None:
        source = paths.run_history / previous["id"] / "AGENTS.md"
        compared_with = previous["id"]
    else:
        source = paths.agents_md / STEP3_START
        compared_with = "start"
    try:
        before = source.read_text(encoding="utf-8")
    except OSError:
        return {"compared_with": None, "added": [], "removed": []}
    return {"compared_with": compared_with, **changed_sentences(before, instructions)}
