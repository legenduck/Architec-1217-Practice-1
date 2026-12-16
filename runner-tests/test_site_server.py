"""사이트 서버. 실제로 서버를 띄우고 화면이 하는 것과 같은 요청을 보낸다."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from runner.config import Paths, Settings
from runner.site_server import Practice, make_server


class Site:
    def __init__(self, practice: Practice) -> None:
        self.practice = practice
        self.server = make_server(practice)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def call(self, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw, status, kind = response.read(), response.status, response.headers.get("Content-Type", "")
        except urllib.error.HTTPError as error:
            raw, status, kind = error.read(), error.code, error.headers.get("Content-Type", "")
        return status, (json.loads(raw) if "json" in kind else raw.decode("utf-8"))

    def wait_until_done(self, run_id: str, seconds: float = 60) -> dict:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            status, detail = self.call(f"/api/runs/{run_id}")
            assert status == 200
            if not detail["running"]:
                return detail
            time.sleep(0.2)
        raise AssertionError("실행이 끝나지 않았습니다.")

    def close(self) -> None:
        self.practice.stop()
        self.practice.wait(20)
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site(paths: Paths, settings: Settings):
    running = Site(Practice(paths, settings))
    yield running
    running.close()


def test_first_screen_shows_the_practice_as_it_was_defined(site: Site) -> None:
    status, state = site.call("/api/state")
    assert status == 200
    assert state["practice"]["title"] == "실습 1: Coding Agent의 효율적인 작업 방식 설계"
    assert "intent" not in state["practice"]  # 의도는 만든 쪽의 것이라 화면에 내보내지 않는다
    stages = {stage["key"]: stage for stage in state["stages"]}
    # 일반화 과제는 화면에서 뺐다(코드와 문구는 남아 있다).
    assert list(stages) == ["step1", "step2", "step3"]
    assert [stage["name"] for stage in state["stages"]] == ["기본 방식", "수정 예시", "직접 설계"]
    assert stages["step2"]["title"] == "수정 예시: On-Demand Loading 방식"
    # 소개의 진행 목록에는 그 방식이 무엇을 노리는지를 적는다. 실행 결과는 미리 말하지 않는다.
    assert stages["step1"]["does"] == "Codex가 모든 문서를 검토하고 작업합니다. 빠짐없이 읽었으니 구현도 가장 정확할 것이라 기대됩니다."
    # 지침 페이지에서는 그 지침이 무엇인지를 말한다(실행을 설명하지 않는다).
    assert stages["step1"]["prompt"] == "문서를 모두 읽은 뒤에 시작하는, 가장 기본적인 작업 방식입니다."
    assert state["practice"]["title"] == "실습 1: Coding Agent의 효율적인 작업 방식 설계"
    # 우리가 예상한 결과는 어느 화면에도 내보내지 않는다.
    assert all("expect" not in stage for stage in state["stages"])
    # 지침 화면의 설명: 기대할 것과 걸릴 수 있는 것을 적고, 실행 결과는 미리 말하지 않는다.
    assert len(stages["step1"]["about"]) == 1 and "관찰해 봅시다" in stages["step1"]["about"][0]
    # 장단점은 지침 화면에 적지 않고 질문으로 묻는다. 방식마다 해설이 있는 질문과 없는 질문이 있다.
    for key in ("step1", "step2", "step3"):
        kinds = [bool(question.get("answer")) for question in stages[key]["questions"]]
        assert kinds == [True] * 3 + [False] * (3 if key == "step3" else 2)  # 직접 설계는 무엇을 왜 고쳤는지도 묻는다
        assert all(len(question["answer"]) == 3 for question in stages[key]["questions"] if question.get("answer"))
    # 고칠 수 있는 것은 3단계의 지침뿐이다.
    assert [key for key, stage in stages.items() if stage["editable"]] == ["step3"]
    assert all(stage["ready"] for stage in stages.values())
    assert state["conditions"]["model"] == "gpt-6.1-terra"
    assert len(state["documents"]) == 48  # docs 46개(목차 포함) + README, CHANGELOG
    # 소개 페이지의 "프로젝트 폴더"에 적는 숫자. 문서는 docs 아래만 센다.
    assert state["project"] == {"documents": 46, "tests": 110}
    assert all(document["chars"] > 0 for document in state["documents"])
    assert state["running"] is None


def test_step1_and_step2_instructions_are_shown_but_not_editable(site: Site, paths: Paths) -> None:
    status, data = site.call("/api/instructions?stage=step1")
    assert status == 200 and data["editable"] is False
    assert data["text"] == (paths.agents_md / "step1-read-everything.md").read_text(encoding="utf-8")
    status, data = site.call("/api/instructions?stage=step2")
    assert data["editable"] is False and data["file"] == "작업 지침 (AGENTS.md)"
    # 시스템 프롬프트는 화면에 내보내지 않는다. 수강생이 보는 것은 작업 지침뿐이다.
    assert "# 역할" not in data["text"] and data["text"].startswith("# 프로젝트 소개")


def test_step3_instructions_can_be_edited_and_reset(site: Site, paths: Paths) -> None:
    start = (paths.agents_md / "step3-start.md").read_text(encoding="utf-8")
    status, data = site.call("/api/instructions?stage=step3")
    assert data["editable"] is True and data["text"] == start
    status, saved = site.call("/api/instructions", "PUT", {"text": "고친 지침\n"})
    assert status == 200 and saved["chars"] == 6
    assert paths.my_agents_md.read_text(encoding="utf-8") == "고친 지침\n"
    assert site.call("/api/instructions?stage=step3")[1]["text"] == "고친 지침\n"
    # 제공된 지침 파일은 바뀌지 않는다.
    assert (paths.agents_md / "step3-start.md").read_text(encoding="utf-8") == start
    status, reset = site.call("/api/instructions/reset", "POST", {})
    assert reset["text"] == start


def test_request_text_is_available(site: Site) -> None:
    status, data = site.call("/api/request?stage=step1")
    assert status == 200 and "[ISSUE-142]" in data["text"] and "쿠폰 관련 테스트를 추가" not in data["text"]


def test_a_run_can_be_followed_live_and_ends_with_a_graded_result(site: Site) -> None:
    status, started = site.call("/api/runs", "POST", {"stage": "step2"})
    assert status == 201
    run_id = started["id"]
    detail = site.wait_until_done(run_id)
    summary = detail["summary"]
    assert summary["status"] == "completed"
    assert summary["tokens"]["new_input"] == 400 and summary["tokens"]["cached_input"] == 600
    assert summary["grade"]["checks"]["total"] == 27
    # 틀린 요금 계산: 무엇을 계산시켰고, 맞는 답과 나온 답이 무엇인지
    failure = next(check for check in summary["grade"]["checks"]["failed"] if check["name"] == "time coupon on short stay")
    assert failure["label"] == "짧은 주차에 시간 쿠폰"
    assert failure["case"]["coupon"] == "HJM-2609-0001" and failure["case"]["lot"] == "HJ-02"
    assert failure["expected"] == {"total": 1500, "status": "applied"}
    assert failure["actual"]["exit_code"] == 2
    # 단계와 읽은 문서
    assert detail["step_count"] == 5
    assert [step["kind"] for step in detail["steps"]] == ["message", "command", "command", "file_change", "message"]
    assert detail["steps"][2]["command"] == "type docs\\할인감면규정_v2.3.md"
    assert [entry["path"] for entry in detail["documents_read"]] == ["docs/할인감면규정_v2.3.md"]
    # 실행 기록에 남는다.
    status, listing = site.call("/api/runs")
    assert [run["id"] for run in listing["runs"]] == [run_id] and listing["running"] is None
    # 새 단계만 받아 갈 수 있다(실행 중에 화면이 쓰는 방식).
    assert [step["index"] for step in site.call(f"/api/runs/{run_id}?after=3")[1]["steps"]] == [4, 5]
    # 원본 로그를 열어 볼 수 있다.
    status, raw = site.call(f"/api/runs/{run_id}/raw/events.jsonl")
    assert status == 200 and raw.startswith('{"type": "thread.started"')


def test_step3_run_saves_the_edited_instructions_and_records_what_changed(site: Site, paths: Paths) -> None:
    start = (paths.agents_md / "step3-start.md").read_text(encoding="utf-8")
    edited = start + "\n- 쿠폰 작업은 할인 규정만 볼 것\n"
    status, started = site.call("/api/runs", "POST", {"stage": "step3", "instructions": edited})
    assert status == 201
    summary = site.wait_until_done(started["id"])["summary"]
    assert summary["instructions"]["changes"]["added"] == ["- 쿠폰 작업은 할인 규정만 볼 것"]
    assert site.call(f"/api/runs/{started['id']}/raw/AGENTS.md")[1] == edited
    # Codex가 실제로 읽은 AGENTS.md에는 시스템 프롬프트가 앞에 붙어 있다.
    workspace_file = paths.run_history / started["id"] / "workspace" / "AGENTS.md"
    assert workspace_file.read_text(encoding="utf-8").startswith("# 역할")
    assert workspace_file.read_text(encoding="utf-8").endswith(edited)


def test_only_one_run_at_a_time_and_it_can_be_stopped(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CODEX_MODE", "slow")
    status, started = site.call("/api/runs", "POST", {"stage": "step1"})
    assert status == 201
    status, busy = site.call("/api/runs", "POST", {"stage": "step2"})
    assert status == 409 and "이미 실행 중" in busy["error"]
    status, state = site.call("/api/state")
    assert state["running"] == started["id"]
    # 실행 중에도 지금까지의 단계가 보인다.
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        live = site.call(f"/api/runs/{started['id']}")[1]
        if live["step_count"] >= 3:
            break
        time.sleep(0.2)
    assert live["running"] is True and live["step_count"] == 3 and live["elapsed"] is not None
    assert site.call("/api/stop", "POST", {})[1] == {"stopping": True}
    summary = site.wait_until_done(started["id"])["summary"]
    assert summary["status"] == "stopped" and summary["grade"] is None


def test_a_stage_that_is_not_ready_cannot_be_run(site: Site) -> None:
    status, data = site.call("/api/runs", "POST", {"stage": "new-task"})
    assert status == 400 and "과제 파일" in data["error"]
    assert site.call("/api/runs", "POST", {"stage": "step9"})[0] == 400


def test_only_this_pc_and_this_page_are_served(site: Site) -> None:
    # 다른 사이트가 브라우저를 통해 보낸 요청은 받지 않는다.
    status, data = site.call("/api/stop", "POST", {}, headers={"Origin": "http://example.com"})
    assert status == 403
    status, data = site.call("/api/state", headers={"Host": "evil.example"})
    assert status == 403
    assert site.server.server_address[0] == "127.0.0.1"


def test_pages_are_served_and_nothing_outside_the_site_folder(site: Site) -> None:
    status, page = site.call("/")
    assert status == 200 and "<title>실습 1" in page
    for name in ("style.css", "app.js", "editor.js", "live.js", "results.js", "util.js", "markdown.js", "reference.html"):
        assert site.call("/" + name)[0] == 200, name
    assert site.call("/../runner/config.py")[0] == 404
    assert site.call("/%2e%2e/settings.json")[0] == 404
    assert site.call("/api/runs/20260101-000000-abcd")[0] == 404
    assert site.call("/api/runs/..%2F..%2Fx/raw/events.jsonl")[0] == 404


def test_the_page_loads_nothing_from_outside(paths: Paths) -> None:
    """아웃바운드가 막힌 PC에서도 화면이 온전히 떠야 한다."""
    for path in (paths.root / "site").iterdir():
        text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")  # SVG 이름표는 주소가 아니다.
        assert "http://" not in text and "https://" not in text, path.name


def test_run_list_carries_the_final_context_of_each_finished_run(site: Site, paths: Paths) -> None:
    status, started = site.call("/api/runs", "POST", {"stage": "step1"})
    assert status == 200 or status == 201
    site.practice.wait(60)
    file = paths.run_history / started["id"] / "summary.json"
    summary = json.loads(file.read_text(encoding="utf-8"))
    summary["tokens"] = {"per_call": [{"input": 1000, "output": 40}, {"input": 1300, "output": 10}]}
    file.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    runs = site.call("/api/runs")[1]
    runs = runs["runs"] if isinstance(runs, dict) else runs
    context = next(run for run in runs if run["id"] == started["id"])["final_context"]
    assert context["total"] == 1300 and context["base"] == 1000 and context["written"] == 40
    assert sum(value for key, value in context.items() if key != "total") == 1300
    # 결과 화면의 도넛과 같은 값이다.
    assert site.call(f"/api/runs/{started['id']}")[1]["final_context"] == context


def test_answers_are_kept_per_method_on_this_pc(site: Site, paths: Paths) -> None:
    assert site.call("/api/answers?stage=step1")[1] == {"answers": {}}
    for stage, text in (("step1", "빠뜨리는 문서가 없다"), ("step2", "필요한 것만 읽는다")):
        assert site.call("/api/answers", "PUT", {"stage": stage, "question": "strength", "text": text})[0] == 200
    site.call("/api/answers", "PUT", {"stage": "step1", "question": "fit", "text": "처음 보는 프로젝트"})
    assert site.call("/api/answers?stage=step1")[1]["answers"] == {"strength": "빠뜨리는 문서가 없다", "fit": "처음 보는 프로젝트"}
    assert site.call("/api/answers?stage=step2")[1]["answers"] == {"strength": "필요한 것만 읽는다"}
    assert json.loads(paths.my_answers.read_text(encoding="utf-8"))["step2"]["strength"] == "필요한 것만 읽는다"


def test_answers_to_unknown_questions_are_refused(site: Site, paths: Paths) -> None:
    for body in ({"stage": "step9", "question": "strength", "text": "x"}, {"stage": "step1", "question": "index", "text": "x"}, {"stage": "step1", "question": "strength"}):
        assert site.call("/api/answers", "PUT", body)[0] == 400
    assert not paths.my_answers.exists()


def test_what_was_changed_and_why_is_kept_for_each_run(site: Site, paths: Paths) -> None:
    """"이번에는 무엇을, 왜 고쳤나요?"의 답은 실행마다 따로 남는다. 다음 실행의 답이 앞의 답을 덮지 않는다."""
    runs = {}
    for text in ("테스트 출력을 줄이려고", "문서를 덜 읽게 하려고"):
        run_id = site.call("/api/runs", "POST", {"stage": "step3"})[1]["id"]
        site.practice.wait(60)
        assert site.call(f"/api/answers?stage=step3&run={run_id}")[1]["answers"].get("change") is None  # 새 실행은 빈칸으로 시작한다
        assert site.call("/api/answers", "PUT", {"stage": "step3", "question": "change", "text": text, "run": run_id})[0] == 200
        runs[run_id] = text
    # 나머지 질문의 답은 방식에 하나다. 어느 실행에서 보아도 같다.
    site.call("/api/answers", "PUT", {"stage": "step3", "question": "less", "text": "아니다", "run": next(iter(runs))})
    for run_id, text in runs.items():
        assert site.call(f"/api/answers?stage=step3&run={run_id}")[1]["answers"] == {"change": text, "less": "아니다"}
        assert site.call(f"/api/runs/{run_id}")[1]["answers"] == {"change": text}
    assert json.loads(paths.my_answers.read_text(encoding="utf-8")) == {"step3": {"less": "아니다"}}
    # 어느 실행인지 없거나, 없는 실행이거나, 다른 방식의 실행이면 저장하지 않는다.
    body = {"stage": "step3", "question": "change", "text": "x"}
    assert site.call("/api/answers", "PUT", body)[0] == 400
    assert site.call("/api/answers", "PUT", {**body, "run": "20260101-000000-abcd"})[0] == 404
    other = site.call("/api/runs", "POST", {"stage": "step1"})[1]["id"]
    site.practice.wait(60)
    assert site.call("/api/answers", "PUT", {**body, "run": other})[0] == 404


def test_second_server_cannot_take_the_same_port(paths, settings) -> None:
    # start.bat을 두 번 실행해도 두 사이트가 같은 포트에 뜨지 않는다(윈도우에서는 배타적으로 연다).
    import pytest

    from runner.site_server import Practice, make_server

    first = make_server(Practice(paths, settings))
    try:
        with pytest.raises(OSError):
            make_server(Practice(paths, settings), first.server_address[1])
    finally:
        first.server_close()


def test_the_credit_total_adds_up_every_recorded_run(site: Site, paths: Paths) -> None:
    """화면 오른쪽 위의 "누적 예상 크레딧": 실행 기록마다 쓴 것을 더해 달러 x 25로 준다."""
    assert site.call("/api/usage") == (200, {"usd": 0.0, "credits": 0.0, "unknown": 0})

    def run(run_id: str, **summary) -> None:
        folder = paths.run_history / run_id
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(json.dumps({"id": run_id, "stage": "step1", **summary}), encoding="utf-8")

    run("20261216-000001-aaaa", status="completed", spent={"usd": 0.10, "calls": 12})
    # 끝내지 못했어도 부른 만큼은 더한다.
    run("20261216-000002-bbbb", status="timeout", spent={"usd": 0.03, "calls": 4})
    # 예전 기록: spent가 없으면 호출별 token으로 계산한다. 새 입력 100,000 x $1 + 출력 2,000 x $5 = $0.11
    run("20261216-000003-cccc", status="completed", conditions={"model": "gpt-6.1-terra"},
        tokens={"per_call": [{"input": 100_000, "cached_input": 0, "output": 2_000}]})
    # 모르는 것은 더하지 않고 센다. 돌고 있는 것으로 남은 기록은 세지 않는다.
    run("20261216-000004-dddd", status="stopped", spent=None)
    run("20261216-000005-eeee", status="running")
    assert site.call("/api/usage") == (200, {"usd": 0.24, "credits": 6.0, "unknown": 1})
