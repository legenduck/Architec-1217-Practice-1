"""데모 모드: 새 실행 없이 미리 돌려 둔 기록을 방문자마다 빨리 감아 다시 보여 준다."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from runner.config import Paths
from runner.prepare_run import NotReady
from runner.run_stage import run_stage
from runner.site_server import DEMO_NO_RUN, Busy, DemoPractice, make_server


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def records(paths: Paths, settings) -> Paths:
    """가짜 Codex로 기본 방식과 수정 예시를 한 번씩 돌려 둔 기록."""
    for stage in ("step1", "step2"):
        assert run_stage(stage, paths=paths, settings=settings)["status"] == "completed"
    return paths


@pytest.fixture
def demo(records: Paths, settings):
    clock = Clock()
    return DemoPractice(records, settings, speed=10, clock=clock), clock


def test_only_recorded_methods_can_run(demo) -> None:
    practice, _ = demo
    state = practice.state(practice.visitor("a" * 32))
    ready = {stage["key"]: (stage["ready"], stage["not_ready_reason"]) for stage in state["stages"]}
    assert ready["step1"][0] and ready["step2"][0]
    # 직접 설계는 "준비 중"이 아니라 화면은 열리고, 실행을 누르면 안내가 뜬다.
    assert ready["step3"] == (True, "")
    no_run = {stage["key"]: stage.get("demo_no_run") for stage in state["stages"]}
    assert no_run == {"step1": None, "step2": None, "step3": DEMO_NO_RUN}
    assert "new-task" not in ready  # 일반화 과제는 데모에서 아예 보이지 않는다
    assert state["demo"]["speed"] == 10
    assert "데모" in state["demo"]["notice"]
    assert state["running"] is None


def test_run_is_replayed_then_shown_as_done(demo) -> None:
    practice, clock = demo
    visitor = practice.visitor("a" * 32)
    assert practice.runs(visitor) == []  # 실행하기 전에는 아무 기록도 보이지 않는다

    run_id = practice.start("step1", visitor)
    assert practice.running_id(visitor) == run_id
    listed = practice.runs(visitor)
    assert [(run["id"], run["status"]) for run in listed] == [(run_id, "running")]

    record = practice.records["step1"]
    length = max(record["elapsed_seconds"], 1.0)
    clock.now += length / 10 / 2  # 10배속으로 절반쯤
    half = practice.run_detail(run_id, 0, visitor)
    assert half["running"] is True
    assert half["summary"]["status"] == "running"
    assert 0 < half["step_count"]
    assert half["elapsed"] == pytest.approx(length / 2, abs=0.2)

    clock.now += length / 10  # 끝을 지남
    done = practice.run_detail(run_id, 0, visitor)
    assert done["running"] is False
    assert done["summary"]["status"] == "completed"
    assert done["step_count"] >= half["step_count"]
    assert practice.running_id(visitor) is None
    assert [run["status"] for run in practice.runs(visitor)] == ["completed"]


def test_methods_not_run_yet_stay_hidden(demo) -> None:
    practice, clock = demo
    visitor = practice.visitor("a" * 32)
    step1 = practice.start("step1", visitor)
    clock.now += 10_000
    step2 = practice.records["step2"]["id"]
    with pytest.raises(KeyError):
        practice.run_detail(step2, 0, visitor)  # 수정 예시는 실행하기 전에는 볼 수 없다
    assert [run["id"] for run in practice.runs(visitor)] == [step1]

    practice.start("step2", visitor)
    clock.now += 10_000
    assert [run["id"] for run in practice.runs(visitor)] == [step1, step2]  # 이제 둘 다 보인다


def test_visitors_do_not_see_each_other(demo) -> None:
    practice, _ = demo
    first, second = practice.visitor("a" * 32), practice.visitor("b" * 32)
    practice.start("step1", first)
    assert practice.runs(second) == []
    assert practice.running_id(second) is None
    practice.start("step1", second)  # 다른 방문자가 재생 중이어도 따로 볼 수 있다


def test_one_replay_at_a_time_and_stop_skips_to_the_end(demo) -> None:
    practice, _ = demo
    visitor = practice.visitor("a" * 32)
    run_id = practice.start("step1", visitor)
    with pytest.raises(Busy):
        practice.start("step2", visitor)
    assert practice.stop(visitor) is True
    assert practice.running_id(visitor) is None
    assert practice.run_detail(run_id, 0, visitor)["summary"]["status"] == "completed"


def test_nothing_is_written(demo, records: Paths) -> None:
    practice, _ = demo
    visitor = practice.visitor("a" * 32)
    with pytest.raises(NotReady):
        practice.save_instructions("고친 지침", visitor)
    step3 = practice.instructions("step3", visitor)
    assert step3["editable"] is True and step3["draft_only"] is True  # 고칠 수는 있지만 저장하지 않는다
    run_id = practice.start("step1", visitor)
    practice.save_answer("step1", "strength", "내 답", visitor=visitor)
    assert practice.answers("step1", visitor=visitor)["answers"] == {"strength": "내 답"}
    assert practice.answers("step1", visitor=practice.visitor("b" * 32))["answers"] == {}
    assert not records.my_answers.exists()
    assert not records.my_agents_md.exists()
    assert not (records.run_history / run_id / "my-answers.json").exists()


def test_http_cookie_and_outside_address(demo) -> None:
    practice, _ = demo
    server = make_server(practice)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        # Cloudflare를 거치면 Host가 공개 주소로 온다. 데모는 그래도 열린다.
        request = urllib.request.Request(base + "/api/state", headers={"Host": "demo.example.com"})
        with urllib.request.urlopen(request, timeout=10) as response:
            cookie = response.headers.get("Set-Cookie")
            assert json.load(response)["demo"]["speed"] == 10
        assert cookie and cookie.startswith("practice_demo=")
        key = cookie.split(";")[0]

        start = urllib.request.Request(
            base + "/api/runs", data=b'{"stage": "step1"}', method="POST",
            headers={"Host": "demo.example.com", "Origin": "https://demo.example.com", "Content-Type": "application/json", "Cookie": key},
        )
        with urllib.request.urlopen(start, timeout=10) as response:
            run_id = json.load(response)["id"]
        listing = urllib.request.Request(base + "/api/runs", headers={"Host": "demo.example.com", "Cookie": key})
        with urllib.request.urlopen(listing, timeout=10) as response:
            assert json.load(response)["running"] == run_id  # 같은 쿠키 = 같은 방문자

        other = urllib.request.Request(
            base + "/api/runs", data=b'{"stage": "step1"}', method="POST",
            headers={"Host": "demo.example.com", "Origin": "https://evil.example.com", "Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(other, timeout=10)
        assert refused.value.code == 403
    finally:
        server.shutdown()
        server.server_close()


def test_generalization_task_is_not_in_the_demo(demo) -> None:
    practice, _ = demo
    with pytest.raises(ValueError):
        practice.start("new-task", practice.visitor("a" * 32))


def test_runs_are_listed_in_the_order_the_visitor_ran_them(demo) -> None:
    practice, clock = demo
    visitor = practice.visitor("a" * 32)
    step2 = practice.start("step2", visitor)  # 기록 시각과 상관없이
    clock.now += 10_000
    step1 = practice.start("step1", visitor)
    clock.now += 10_000
    assert [run["id"] for run in practice.runs(visitor)] == [step2, step1]


def test_method_without_record_does_not_run(demo, records: Paths) -> None:
    practice, _ = demo
    visitor = practice.visitor("a" * 32)
    with pytest.raises(NotReady, match=DEMO_NO_RUN):
        practice.start("step3", visitor)
    assert practice.running_id(visitor) is None
    assert not records.my_agents_md.exists()
