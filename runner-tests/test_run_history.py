"""실행 기록과 지침에서 고친 문장."""

from __future__ import annotations

from runner.config import Paths
from runner.run_history import changed_sentences, compare_with_previous, list_runs, load_summary, save_summary


def test_changed_sentences_lists_what_was_added_and_removed() -> None:
    before = "# 지침\n\n- 테스트: pytest -v\n- 문서는 필요할 때 읽을 것\n"
    after = "# 지침\n- 테스트: python -m pytest -q\n\n- 문서는 필요할 때 읽을 것\n- 쿠폰 작업은 할인 규정을 볼 것\n"
    changes = changed_sentences(before, after)
    assert changes["removed"] == ["- 테스트: pytest -v"]
    assert changes["added"] == ["- 테스트: python -m pytest -q", "- 쿠폰 작업은 할인 규정을 볼 것"]


def test_blank_lines_and_indentation_are_not_changes() -> None:
    assert changed_sentences("a\n\n  b\n", "a\nb\n\n") == {"added": [], "removed": []}


def test_summaries_are_saved_and_listed_in_time_order(paths: Paths) -> None:
    for run_id in ("20261203-100000-aaaa", "20261203-090000-bbbb"):
        folder = paths.run_history / run_id
        folder.mkdir(parents=True)
        save_summary(folder, {"id": run_id, "status": "completed"})
    assert load_summary(paths.run_history / "20261203-100000-aaaa") == {"id": "20261203-100000-aaaa", "status": "completed"}
    assert [run["id"] for run in list_runs(paths)] == ["20261203-090000-bbbb", "20261203-100000-aaaa"]
    assert not list((paths.run_history / "20261203-100000-aaaa").glob("*.tmp"))


def test_unreadable_summary_is_skipped(paths: Paths) -> None:
    folder = paths.run_history / "20261203-110000-cccc"
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text("{ broken", encoding="utf-8")
    assert load_summary(folder) is None and list_runs(paths) == []


def test_first_own_run_is_compared_with_the_start_file(paths: Paths) -> None:
    start = (paths.agents_md / "step3-start.md").read_text(encoding="utf-8")
    result = compare_with_previous(paths, "20261203-120000-dddd", start + "\n- 새로 넣은 문장\n")
    assert result["compared_with"] == "start"
    assert result["added"] == ["- 새로 넣은 문장"] and result["removed"] == []


def test_later_runs_are_compared_with_the_previous_own_run(paths: Paths) -> None:
    earlier = paths.run_history / "20261203-120000-aaaa"
    earlier.mkdir(parents=True)
    save_summary(earlier, {"id": earlier.name, "uses_my_instructions": True})
    (earlier / "AGENTS.md").write_text("- 첫 문장\n- 둘째 문장\n", encoding="utf-8")
    provided = paths.run_history / "20261203-121000-bbbb"  # 제공된 지침으로 한 실행은 비교 대상이 아니다.
    provided.mkdir(parents=True)
    save_summary(provided, {"id": provided.name, "uses_my_instructions": False})
    (provided / "AGENTS.md").write_text("- 전혀 다른 지침\n", encoding="utf-8")
    result = compare_with_previous(paths, "20261203-130000-cccc", "- 첫 문장\n- 고친 문장\n")
    assert result == {"compared_with": earlier.name, "added": ["- 고친 문장"], "removed": ["- 둘째 문장"]}
