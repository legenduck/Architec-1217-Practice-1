"""강사 PC의 리더보드 서버에 다녀온다: 리더보드를 받아 오고, 내 실행 기록 하나를 올린다.

화면(브라우저)이 직접 가지 않고 이 사이트 서버가 대신 간다. 그래야 올리는 값이 실행 기록에서 읽은 값 그대로이고,
PC의 프록시 설정과 상관없이 강사 PC로 곧장 연결한다. 수강생이 리더보드에서 주소를 넣었을 때에만 연결한다.
리더보드 서버에 연결되지 않아도 실습은 그대로 진행된다(리더보드 화면에만 이유가 나온다).

올릴 수 있는 것은 직접 설계로 실행해 채점을 통과한 기록뿐이다. 이 실습의 목표가 테스트를 모두 통과하면서
token을 줄이는 것이기 때문이다. 올리는 값은 이름, 총 입력 token, 걸린 시간뿐이다. 작업 지침의 내용은 보내지 않는다.

짜임은 실습 2의 runner/leaderboard.py와 같다. 다른 점은 올리는 값과 리더보드 서버의 주소(/api/practice1/…)다.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from urllib.parse import quote

TIMEOUT_SECONDS = 5
MAX_NAME = 20
MAX_REPLY = 2_000_000
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z")
# 올릴 수 있는 방식(직접 설계). 기본 방식과 수정 예시는 모두가 같은 지침으로 돌리는 것이라 올리지 않는다.
UPLOAD_STAGE = "step3"
NOT_UPLOADABLE = "직접 설계로 실행해 채점을 통과한 기록만 올릴 수 있습니다."
# 프록시를 거치지 않고 곧장 연결한다(같은 네트워크의 강사 PC가 상대다).
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class BoardError(RuntimeError):
    """리더보드 서버에 다녀오지 못했다. 글은 화면에 그대로 보인다."""


def clean_name(name: object) -> str:
    text = " ".join(str(name or "").split())
    if not 1 <= len(text) <= MAX_NAME:
        raise BoardError(f"이름은 1~{MAX_NAME}자로 적어 주세요.")
    return text


def address(host: object, port: object) -> str:
    host = str(host or "").strip()
    if not HOST.fullmatch(host):
        raise BoardError("IP를 다시 확인해 주세요. 예: 192.168.0.10")
    try:
        number = int(str(port).strip())
    except ValueError:
        number = 0
    if not 1 <= number <= 65535:
        raise BoardError("포트를 다시 확인해 주세요. 예: 8000")
    return f"http://{host}:{number}"


def _call(url: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with OPENER.open(request, timeout=TIMEOUT_SECONDS) as reply:
            text = reply.read(MAX_REPLY).decode("utf-8")
    except urllib.error.HTTPError as error:
        try:
            reason = json.loads(error.read(MAX_REPLY).decode("utf-8")).get("detail")
        except (ValueError, UnicodeDecodeError, AttributeError):
            reason = None
        if error.code == 404:
            # 실습 1을 받지 않는 예전 리더보드 서버이거나, 리더보드 서버가 아닌 곳이다.
            raise BoardError("이 주소의 서버는 실습 1 리더보드를 받지 않습니다. IP와 포트를 확인해 주세요.") from error
        raise BoardError(reason if isinstance(reason, str) else f"리더보드 서버가 요청을 받지 않았습니다 ({error.code}).") from error
    except (OSError, ValueError) as error:  # 연결 거부, 시간 초과, 주소 오류
        raise BoardError("리더보드 서버에 연결할 수 없습니다. IP와 포트, 그리고 같은 네트워크인지 확인해 주세요.") from error
    try:
        reply = json.loads(text)
    except ValueError:
        reply = None
    if not isinstance(reply, dict) or not isinstance(reply.get("entries"), list):
        raise BoardError("리더보드 서버가 아닌 곳에 연결됐습니다. IP와 포트를 확인해 주세요.")
    return reply


def fetch(host: object, port: object, name: object) -> dict:
    """리더보드. 내 줄에는 mine 표시가 붙어 온다."""
    return _call(f"{address(host, port)}/api/practice1/leaderboard?name={quote(clean_name(name))}")


def uploadable(summary: dict) -> dict | None:
    """올릴 수 있는 실행이면 올릴 값을, 아니면 None. 직접 설계로 끝까지 실행해 채점을 통과했고 token 기록이 있어야 한다."""
    tokens = (summary.get("tokens") or {}).get("input_total")
    if (
        summary.get("stage") != UPLOAD_STAGE
        or summary.get("status") != "completed"
        or (summary.get("grade") or {}).get("status") != "passed"
        or type(tokens) is not int
        or tokens <= 0
    ):
        return None
    return {"tokens": tokens, "elapsed_seconds": summary.get("elapsed_seconds") or 0}


def upload(host: object, port: object, name: object, summary: dict) -> dict:
    values = uploadable(summary)
    if values is None:
        raise BoardError(NOT_UPLOADABLE)
    return _call(f"{address(host, port)}/api/practice1/entries", {"name": clean_name(name), **values})
