"""token 숫자 넷."""

from __future__ import annotations

import shutil
from pathlib import Path

from conftest import REAL_LOG

from runner.count_tokens import (
    LONG_CONTEXT_INPUT,
    count_tokens,
    estimated_cost,
    final_context,
    find_session_file,
    read_session_calls,
    token_numbers,
)
from runner.read_codex_log import context_breakdown, documents_read, read_log

THREAD = "01a238ec-ec91-7920-a85e-c2cbb6057010"


def _home_with_session(tmp_path: Path) -> Path:
    folder = tmp_path / "home" / "sessions" / "2026" / "12" / "03"
    folder.mkdir(parents=True)
    shutil.copyfile(REAL_LOG / "session-token-counts.jsonl", folder / f"rollout-2026-12-03T07-43-00-{THREAD}.jsonl")
    return tmp_path / "home"


def test_real_run_splits_into_four_numbers(tmp_path: Path) -> None:
    log = read_log(REAL_LOG / "events.jsonl")
    numbers = count_tokens(log.usage, log.thread_id, _home_with_session(tmp_path))
    assert numbers["input_total"] == 315360
    assert numbers["new_input"] == 11232
    assert numbers["cached_input"] == 304128
    assert numbers["output"] == 871
    assert numbers["calls"] == 14
    assert len(numbers["per_call"]) == 14
    assert numbers["per_call"][0] == {"input": 21143, "cached_input": 13952, "new_input": 7191, "cache_write": 0, "output": 84}
    assert sum(call["input"] for call in numbers["per_call"]) == 315360


def test_without_a_session_file_the_call_count_is_unknown_not_guessed(tmp_path: Path) -> None:
    log = read_log(REAL_LOG / "events.jsonl")
    numbers = count_tokens(log.usage, log.thread_id, tmp_path / "empty-home")
    assert numbers["calls"] is None and numbers["per_call"] == []
    assert numbers["new_input"] == 11232


def test_per_call_records_are_ignored_when_they_do_not_add_up() -> None:
    calls = [{"input": 10, "cached_input": 0, "output": 1, "input_so_far": 10}]
    numbers = token_numbers({"input_tokens": 999, "cached_input_tokens": 0, "output_tokens": 1}, calls)
    assert numbers["calls"] is None


def test_missing_usage_stays_unknown() -> None:
    numbers = token_numbers(None)
    assert numbers["new_input"] is None and numbers["cached_input"] is None and numbers["output"] is None


def test_only_this_runs_session_file_is_opened(tmp_path: Path) -> None:
    home = _home_with_session(tmp_path)
    assert find_session_file(THREAD, home) is not None
    assert find_session_file("ffffffff-0000-0000-0000-000000000000", home) is None
    assert find_session_file("../../etc", home) is None
    assert find_session_file(None, home) is None


def test_unexpected_session_format_gives_up(tmp_path: Path) -> None:
    path = tmp_path / "rollout.jsonl"
    path.write_text('{"payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": "many"}}}}\n')
    assert read_session_calls(path) is None


def test_final_context_of_a_real_run_adds_up_to_the_last_calls_input() -> None:
    calls = read_session_calls(REAL_LOG / "session-token-counts.jsonl")
    log = read_log(REAL_LOG / "events.jsonl", "C:\\Users\\codexuser\\codex-test\\ws1")
    context = context_breakdown(log.steps, documents_read(log.steps, ["docs/받은자료/요금규정_v3.2.md", "docs/notes.md"]))
    parts = final_context(calls, context)
    assert parts["total"] == 23506 and parts["base"] == 21143  # 마지막 호출의 입력, 첫 호출의 입력
    assert parts["written"] == 871 - calls[-1]["output"]  # 마지막 응답은 다시 입력으로 들어가지 않는다
    assert sum(value for key, value in parts.items() if key != "total") == parts["total"]


def test_final_context_splits_command_results_by_output_size() -> None:
    calls = [{"input": 1000, "output": 50}, {"input": 1500, "output": 50}, {"input": 5100, "output": 10}]
    context = {"docs": {"chars": 1000}, "tests": {"chars": 3000}, "code": {"chars": 0}, "other": {"chars": 0}}
    assert final_context(calls, context) == {
        "total": 5100, "base": 1000, "docs": 1000, "tests": 3000, "code": 0, "other": 0, "written": 100,
    }  # fmt: skip


def test_final_context_gives_the_rounding_remainder_to_the_largest_kind() -> None:
    calls = [{"input": 100, "output": 0}, {"input": 200, "output": 0}]
    parts = final_context(calls, {"docs": {"chars": 1}, "tests": {"chars": 2}})
    assert parts["docs"] == 33 and parts["tests"] == 67 and parts["other"] == 0


def test_final_context_is_not_given_when_it_cannot_be_split() -> None:
    assert final_context(None, {}) is None
    assert final_context([], {}) is None
    # 중간에 Codex가 context를 정리해 입력이 크게 줄었다.
    assert final_context([{"input": 9000, "output": 1}, {"input": 3000, "output": 1}], {}) is None



# ---------------------------------------------------------------------------
# 예상 비용 (API 표준 요금, 실행에 기록된 모델 기준)
# ---------------------------------------------------------------------------


def test_cost_of_a_real_run_prices_new_cached_and_output_tokens(tmp_path: Path) -> None:
    log = read_log(REAL_LOG / "events.jsonl")
    numbers = count_tokens(log.usage, log.thread_id, _home_with_session(tmp_path))
    # gpt-5.6-terra: 새 입력 11,232 x $2 + cache 읽기 304,128 x $0.2 + 출력 871 x $12 (1M token당)
    assert estimated_cost(numbers["per_call"], "gpt-5.6-terra") == {"usd": 0.0937, "long_context_calls": 0}
    # gpt-6-luna: 새 입력 11,232 x $0.1 + cache 읽기 304,128 x $0.01 + 출력 871 x $0.5
    assert estimated_cost(numbers["per_call"], "gpt-6-luna") == {"usd": 0.0046, "long_context_calls": 0}


def test_cache_write_is_priced_instead_of_new_input_not_on_top() -> None:
    # 입력 200K 중 100K는 cache 쓰기($2.5), 나머지 100K는 새 입력($2). 1M token당 요금.
    call = {"input": 200_000, "cached_input": 0, "cache_write": 100_000, "output": 0}
    assert estimated_cost([call], "gpt-5.6-terra")["usd"] == 0.45


def test_a_call_over_272k_is_priced_as_long_context_for_the_whole_call() -> None:
    short = {"input": LONG_CONTEXT_INPUT, "cached_input": 0, "output": 1_000_000}
    long = {"input": LONG_CONTEXT_INPUT + 1, "cached_input": 0, "output": 1_000_000}
    assert estimated_cost([short], "gpt-5.6-terra") == {"usd": round(0.272 * 2 + 12, 4), "long_context_calls": 0}
    assert estimated_cost([long], "gpt-5.6-terra") == {"usd": round(0.272001 * 4 + 18, 4), "long_context_calls": 1}


def test_cost_is_unknown_when_a_call_is_missing_numbers() -> None:
    assert estimated_cost([], "gpt-6-luna") is None
    assert estimated_cost(None, "gpt-6-luna") is None
    assert estimated_cost([{"input": 10, "cached_input": None, "output": 1}], "gpt-6-luna") is None
    # 요금표에 없는 모델은 계산하지 않는다
    assert estimated_cost([{"input": 10, "cached_input": 0, "output": 1}], "gpt-unknown") is None
    assert estimated_cost([{"input": 10, "cached_input": 0, "output": 1}], None) is None
