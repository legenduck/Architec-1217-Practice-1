"""가짜 Codex. 모델을 부르지 않고 `codex exec --json`과 같은 형식의 이벤트를 내보낸다.

환경 변수 FAKE_CODEX_MODE로 동작을 고른다.
  ok         문서를 읽고 프로그램 코드를 고친 뒤 정상 종료 (기본)
  no-change  아무것도 고치지 않고 정상 종료
  fail       실패 이벤트를 내고 종료 코드 3
  slow       오래 걸림 (제한 시간 시험용)
  garbage    JSON이 아닌 줄을 섞음
  logged-out       `codex login status`가 로그인 안 됨으로 끝남
  sandbox-fail     `codex sandbox`가 샌드박스를 만들지 못하고 끝남

`codex sandbox ... -C <폴더> -- <명령>`은 샌드박스 없이 그 명령을 그 폴더에서 그대로 실행한다.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

THREAD_ID = "0199aaaa-bbbb-7ccc-8ddd-eeeeeeee0001"


def emit(event: dict) -> None:
    print(json.dumps(event, ensure_ascii=False), flush=True)


def main() -> int:
    args = sys.argv[1:]
    if "--version" in args:
        print("codex-cli 0.0.0-fake")
        return 0
    mode = os.environ.get("FAKE_CODEX_MODE", "ok")
    if args[:2] == ["login", "status"]:
        if mode == "logged-out":
            print("Not logged in")
            return 1
        print("Logged in using ChatGPT")
        return 0
    if args[:1] == ["sandbox"]:
        if mode == "sandbox-fail":
            print("가짜 샌드박스 오류: 샌드박스를 만들 수 없습니다.", file=sys.stderr)
            return 1
        command = args[args.index("--") + 1 :]
        return subprocess.run(command, cwd=args[args.index("-C") + 1]).returncode
    workspace = Path(args[args.index("-C") + 1])
    last_message = Path(args[args.index("-o") + 1])
    prompt = sys.stdin.read()

    emit({"type": "thread.started", "thread_id": THREAD_ID})
    emit({"type": "turn.started"})
    emit({"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "문서를 확인하겠습니다."}})
    if mode == "garbage":
        print("이 줄은 JSON이 아닙니다", flush=True)

    # 실제 Windows 기록과 같은 모양의 명령: 목록만 보는 명령과 내용을 읽는 명령
    listing = {
        "id": "item_1",
        "type": "command_execution",
        "command": '"C:\\\\WINDOWS\\\\system32\\\\cmd.exe" /c \'rg --files docs & dir /b\'',
        "aggregated_output": "docs\\요금규정_v3.2.md\ndocs\\할인감면규정_v2.3.md\n",
        "exit_code": 0,
        "status": "completed",
    }
    emit({"type": "item.started", "item": {**listing, "aggregated_output": "", "exit_code": None, "status": "in_progress"}})
    emit({"type": "item.completed", "item": listing})
    reading = {
        "id": "item_2",
        "type": "command_execution",
        "command": '"C:\\\\WINDOWS\\\\system32\\\\cmd.exe" /c "type docs\\할인감면규정_v2.3.md"',
        "aggregated_output": "# 주차요금 할인·감면 규정\n",
        "exit_code": 0,
        "status": "completed",
    }
    emit({"type": "item.completed", "item": reading})

    if mode == "slow":
        time.sleep(120)
    if mode == "fail":
        emit({"type": "turn.failed", "error": {"message": "가짜 실패"}})
        return 3
    if mode in ("ok", "garbage"):
        target = workspace / "src" / "parkfee" / "__init__.py"
        target.write_text(target.read_text(encoding="utf-8") + "\n# fake codex change\n", encoding="utf-8")
        emit(
            {
                "type": "item.completed",
                "item": {
                    "id": "item_3",
                    "type": "file_change",
                    "changes": [{"path": str(target), "kind": "update"}],
                    "status": "completed",
                },
            }
        )

    message = f"요청({len(prompt)}자)을 처리했습니다."
    last_message.write_text(message, encoding="utf-8")
    emit({"type": "item.completed", "item": {"id": "item_4", "type": "agent_message", "text": message}})
    emit(
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 1000,
                "cached_input_tokens": 600,
                "cache_write_input_tokens": 0,
                "output_tokens": 50,
                "reasoning_output_tokens": 0,
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
