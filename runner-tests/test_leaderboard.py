"""리더보드: 직접 설계로 채점을 통과한 기록만 강사 PC의 서버에 올린다. 연결이 안 되어도 실습은 그대로다."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from runner import leaderboard
from runner.config import Paths, Settings
from runner.site_server import DEMO_NO_BOARD, DemoPractice, Practice
from test_site_server import Site


class FakeBoard:
    """강사 PC의 리더보드 서버 흉내. 받은 요청을 적어 두고, 정해 둔 답을 돌려준다."""

    def __init__(self, status: int = 200, reply: dict | None = None) -> None:
        self.requests: list[tuple[str, str, dict | None]] = []
        board = self
        answer = {"entries": [{"rank": 1, "name": "가", "tokens": 500, "elapsed_seconds": 10, "mine": True}], "scoring": "순위 기준"} if reply is None else reply

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, body: dict | None) -> None:
                board.requests.append((self.command, self.path, body))
                data = json.dumps(answer).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._answer(None)

            def do_POST(self) -> None:
                self._answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def board():
    fake = FakeBoard()
    yield fake
    fake.close()


def passed_run(**changes) -> dict:
    summary = {"stage": "step3", "status": "completed", "grade": {"status": "passed"}, "tokens": {"input_total": 640_000}, "elapsed_seconds": 212.5}
    summary.update(changes)
    return summary


# -- 올릴 수 있는 실행 ---------------------------------------------------------


def test_only_a_step3_run_that_passed_grading_can_be_uploaded() -> None:
    assert leaderboard.uploadable(passed_run()) == {"tokens": 640_000, "elapsed_seconds": 212.5}
    assert leaderboard.uploadable(passed_run(stage="step1")) is None  # 기본 방식
    assert leaderboard.uploadable(passed_run(stage="step2")) is None  # 수정 예시
    assert leaderboard.uploadable(passed_run(grade={"status": "failed"})) is None
    assert leaderboard.uploadable(passed_run(grade=None)) is None  # 채점하지 않은 실행
    assert leaderboard.uploadable(passed_run(status="stopped")) is None
    assert leaderboard.uploadable(passed_run(tokens={"input_total": None})) is None  # token 기록이 없다
    assert leaderboard.uploadable(passed_run(tokens=None)) is None


def test_name_and_address_are_checked_before_connecting() -> None:
    assert leaderboard.clean_name("  김  연세 ") == "김 연세"
    for name in ("", "   ", "가" * 21):
        with pytest.raises(leaderboard.BoardError):
            leaderboard.clean_name(name)
    assert leaderboard.address(" 10.0.0.5 ", "8000") == "http://10.0.0.5:8000"
    for host, port in (("", "8000"), ("10.0.0.5/x", "8000"), ("a b", "8000"), ("10.0.0.5", "0"), ("10.0.0.5", "abc"), ("10.0.0.5", "70000")):
        with pytest.raises(leaderboard.BoardError):
            leaderboard.address(host, port)


# -- 리더보드 서버에 다녀오기 ----------------------------------------------------


def test_fetch_and_upload_use_the_practice1_addresses(board: FakeBoard, monkeypatch: pytest.MonkeyPatch) -> None:
    # PC에 프록시 환경 변수가 있어도 강사 PC로 곧장 간다(프록시 주소는 일부러 닿지 않는 곳으로 둔다).
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    data = leaderboard.fetch("127.0.0.1", board.port, "김 연세")
    assert data["entries"][0]["tokens"] == 500
    assert board.requests[-1] == ("GET", "/api/practice1/leaderboard?name=%EA%B9%80%20%EC%97%B0%EC%84%B8", None)

    leaderboard.upload("127.0.0.1", board.port, "김 연세", passed_run())
    assert board.requests[-1] == ("POST", "/api/practice1/entries", {"name": "김 연세", "tokens": 640_000, "elapsed_seconds": 212.5})


def test_a_run_that_cannot_be_uploaded_is_not_sent(board: FakeBoard) -> None:
    with pytest.raises(leaderboard.BoardError, match="직접 설계"):
        leaderboard.upload("127.0.0.1", board.port, "가", passed_run(stage="step1"))
    assert board.requests == []


def test_connection_problems_are_explained() -> None:
    closed = FakeBoard()
    closed.close()
    with pytest.raises(leaderboard.BoardError, match="연결할 수 없습니다"):
        leaderboard.fetch("127.0.0.1", closed.port, "가")

    old = FakeBoard(status=404, reply={"detail": "Not Found"})  # 실습 1을 받지 않는 예전 리더보드 서버
    try:
        with pytest.raises(leaderboard.BoardError, match="실습 1 리더보드를 받지 않습니다"):
            leaderboard.fetch("127.0.0.1", old.port, "가")
    finally:
        old.close()

    refused = FakeBoard(status=400, reply={"detail": "보낸 값이 올바르지 않습니다."})
    try:
        with pytest.raises(leaderboard.BoardError, match="보낸 값이 올바르지 않습니다"):
            leaderboard.upload("127.0.0.1", refused.port, "가", passed_run())
    finally:
        refused.close()

    other = FakeBoard(reply={"hello": "world"})  # 리더보드 서버가 아닌 곳
    try:
        with pytest.raises(leaderboard.BoardError, match="리더보드 서버가 아닌 곳"):
            leaderboard.fetch("127.0.0.1", other.port, "가")
    finally:
        other.close()


# -- 실습 사이트를 거쳐서 --------------------------------------------------------


@pytest.fixture
def site(paths: Paths, settings: Settings):
    running = Site(Practice(paths, settings))
    yield running
    running.close()


def test_the_site_fetches_the_board_and_uploads_a_passed_step3_run(site: Site, paths: Paths, board: FakeBoard) -> None:
    status, data = site.call(f"/api/board?host=127.0.0.1&port={board.port}&name=%EA%B0%80")
    assert status == 200 and data["entries"][0]["name"] == "가"

    status, started = site.call("/api/runs", "POST", {"stage": "step3"})
    assert status == 201
    site.wait_until_done(started["id"])
    who = {"host": "127.0.0.1", "port": str(board.port), "name": "가", "run_id": started["id"]}

    # 가짜 Codex의 실행은 채점을 통과하지 못한다. 그런 기록은 올라가지 않는다.
    sent = len(board.requests)
    status, data = site.call("/api/board", "POST", who)
    assert status == 502 and "채점을 통과한 기록만" in data["error"]
    assert len(board.requests) == sent

    # 채점을 통과한 기록이면 올라간다. 보내는 값은 이름, 총 입력 token, 시간뿐이다.
    file = paths.run_history / started["id"] / "summary.json"
    summary = json.loads(file.read_text(encoding="utf-8"))
    summary["grade"] = {**(summary.get("grade") or {}), "status": "passed"}
    file.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    status, data = site.call("/api/board", "POST", who)
    assert status == 200 and data["entries"]
    method, path, body = board.requests[-1]
    assert (method, path) == ("POST", "/api/practice1/entries")
    assert body == {"name": "가", "tokens": summary["tokens"]["input_total"], "elapsed_seconds": summary["elapsed_seconds"]}


def test_board_problems_do_not_break_the_site(site: Site) -> None:
    status, data = site.call("/api/board?host=&port=8000&name=%EA%B0%80")
    assert status == 502 and "IP" in data["error"]
    status, data = site.call("/api/board", "POST", {"host": "127.0.0.1", "port": "8000", "name": "가", "run_id": "no-such-run"})
    assert status == 404
    assert site.call("/api/state")[0] == 200  # 실습 화면은 그대로 열린다


def test_the_demo_does_not_connect_to_a_board(paths: Paths, settings: Settings) -> None:
    demo = DemoPractice(paths, settings)
    # 데모는 모델을 부르지 않으므로 누적 예상 크레딧도 주지 않는다.
    assert demo.usage() == {"usd": None, "credits": None, "unknown": 0}
    with pytest.raises(leaderboard.BoardError, match=DEMO_NO_BOARD):
        demo.board("127.0.0.1", "8000", "가")
    with pytest.raises(leaderboard.BoardError, match=DEMO_NO_BOARD):
        demo.board_upload("127.0.0.1", "8000", "가", "x")
