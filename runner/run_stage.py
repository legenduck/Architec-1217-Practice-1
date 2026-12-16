"""단계 하나를 처음부터 끝까지 실행한다: 준비 → Codex 실행 → 기록 읽기 → 측정 → 채점 → 저장.

명령줄에서 바로 쓸 수 있다:  python -m runner.run_stage step2
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from .config import STAGES, Paths, Settings, find_codex, load_settings
from .count_tokens import count_tokens, find_session_file, read_session_outputs, spent
from .grade import grade
from .prepare_run import Run, prepare_run
from .read_codex_log import LogSummary, Step, documents_read, read_log, with_delivered_outputs
from .run_codex import build_command, codex_version, run_codex
from .run_history import compare_with_previous, save_summary

STATUS_MESSAGES = {
    "completed": "Codex가 작업을 끝냈습니다.",
    "no-change": "Codex가 끝났지만 프로그램 코드를 고치지 않았습니다.",
    "codex-failed": "Codex가 작업을 끝내지 못했습니다.",
    "timeout": "제한 시간 안에 끝나지 않아 중단했습니다.",
    "stopped": "사용자가 중단했습니다.",
    "error": "Codex를 실행하지 못했습니다.",
}


def source_digest(folder: Path) -> str:
    """프로그램 코드(src)가 바뀌었는지 알아보려고 내용 전체의 지문을 만든다."""
    digest = hashlib.sha256()
    for path in sorted((folder / "src").rglob("*.py")):
        digest.update(path.relative_to(folder).as_posix().encode())
        digest.update(b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def list_documents(workspace: Path) -> list[str]:
    """Codex가 읽을 수 있는 문서: docs 아래의 모든 파일과 최상위의 md 파일(지침 제외)."""
    documents = [path.relative_to(workspace).as_posix() for path in (workspace / "docs").rglob("*") if path.is_file()]
    documents += [path.name for path in workspace.glob("*.md") if path.name != "AGENTS.md"]
    return sorted(documents)


def delivered_steps(log: LogSummary) -> list[Step]:
    """모델이 실제로 받은 출력으로 바꾼 단계들. Codex는 긴 출력을 잘라서 모델에 넘기므로,
    읽은 문서는 이벤트 기록의 전체 출력이 아니라 이것으로 센다. 세션 기록이 없으면 이벤트 기록 그대로다."""
    session = find_session_file(log.thread_id)
    return with_delivered_outputs(log.steps, read_session_outputs(session) if session else None)


def run_stage(
    stage_key: str,
    *,
    paths: Paths | None = None,
    settings: Settings | None = None,
    on_line: Callable[[str], None] | None = None,
    on_prepared: Callable[[Run], None] | None = None,
    stop_event: threading.Event | None = None,
) -> dict:
    """실행 결과 요약을 돌려준다. 같은 내용이 실행 폴더의 summary.json에 남는다."""
    paths = paths or Paths.for_root()
    settings = settings or load_settings(paths)
    codex = find_codex(settings.codex_command)
    run = prepare_run(paths, stage_key)
    instructions = run.instructions.read_text(encoding="utf-8")
    uses_mine = STAGES[stage_key].instructions is None

    summary: dict = {
        "id": run.id,
        "stage": run.stage.key,
        "label": run.stage.label,
        "task": run.stage.task,
        "status": "running",
        "status_message": "실행 중입니다.",
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "elapsed_seconds": None,
        "conditions": {**settings.for_record(), "codex_version": codex_version(codex)},
        "uses_my_instructions": uses_mine,
        "instructions": {"lines": len(instructions.splitlines()), "chars": len(instructions)},
        "tokens": None,
        "activity": None,
        "documents_read": [],
        "documents_total": len(list_documents(run.workspace)),
        "grade": None,
        "final_message": "",
    }
    if uses_mine:
        summary["instructions"]["changes"] = compare_with_previous(paths, run.id, instructions)
    save_summary(run.folder, summary)
    if on_prepared is not None:
        on_prepared(run)

    result = run_codex(
        build_command(codex, settings, run.workspace, run.last_message),
        run.request.read_text(encoding="utf-8"),
        run.workspace,
        run.events,
        run.stderr,
        settings.timeout_seconds,
        on_line=on_line,
        stop_event=stop_event,
    )

    log = read_log(run.events, run.workspace)
    commands = log.commands
    file_changes = [step for step in log.steps if step.kind == "file_change"]
    changed = source_digest(run.workspace) != source_digest(paths.parking_repo)

    if result.status == "start-failed":
        status = "error"
    elif result.status in ("timeout", "stopped"):
        status = result.status
    elif result.exit_code != 0 or not log.completed:
        status = "codex-failed"
    elif not changed:
        status = "no-change"
    else:
        status = "completed"

    summary.update(
        status=status,
        status_message=STATUS_MESSAGES[status],
        elapsed_seconds=result.elapsed_seconds,
        exit_code=result.exit_code,
        error=result.error or log.error,
        tokens=count_tokens(log.usage, log.thread_id),
        # 끝내지 못한 실행도 부른 만큼은 남긴다. 누적 예상 크레딧이 이것을 더한다.
        spent=spent(log.thread_id, settings.model),
        activity={
            "steps": len(log.steps),
            "commands": len(commands),
            "failed_commands": sum(1 for step in commands if step.status == "failed"),
            "file_changes": len(file_changes),
            "failed_file_changes": sum(1 for step in file_changes if step.status == "failed"),
        },
        documents_read=documents_read(delivered_steps(log), list_documents(run.workspace), run.workspace),
        source_changed=changed,
        final_message=log.final_message,
    )
    save_summary(run.folder, summary)

    # 코드를 고치고 스스로 끝낸 실행만 채점한다. 중간에 멈춘 실행의 코드는 완성본이 아니다.
    if status == "completed":
        summary["status_message"] = "채점 중입니다."
        save_summary(run.folder, summary)
        summary["grade"] = grade(run.workspace, paths.tasks / run.stage.task, paths.parking_repo, run.folder)
        summary["status_message"] = STATUS_MESSAGES[status]
        save_summary(run.folder, summary)
    return summary


def _print_progress(line: str) -> None:
    """명령줄에서 실행할 때 진행 상황을 한 줄씩 보여 준다."""
    try:
        event = json.loads(line)
    except ValueError:
        return
    if event.get("type") != "item.completed":
        return
    item = event.get("item") or {}
    kind = item.get("type")
    if kind == "command_execution":
        mark = "x" if item.get("status") == "failed" else " "
        print(f"  [{mark}] 명령  {str(item.get('command'))[:110]}", flush=True)
    elif kind == "file_change":
        names = ", ".join(Path(str(c.get("path", ""))).name for c in item.get("changes") or [])
        mark = "x" if item.get("status") == "failed" else " "
        print(f"  [{mark}] 파일  {names[:110]}", flush=True)
    elif kind == "agent_message":
        print(f"  [ ] 말    {str(item.get('text'))[:110]}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="실습의 한 단계를 실행한다.")
    parser.add_argument("stage", choices=list(STAGES))
    args = parser.parse_args(argv)
    try:
        summary = run_stage(args.stage, on_line=_print_progress)
    except (RuntimeError, ValueError, OSError) as error:
        print(f"실행하지 못했습니다: {error}", file=sys.stderr)
        return 2
    tokens = summary["tokens"] or {}
    print()
    print(f"실행 {summary['id']}, {summary['label']}")
    print(f"상태: {summary['status_message']} ({summary['elapsed_seconds']}초)")
    print(
        "token: 새 입력 {new_input} / cache 재사용 입력 {cached_input} / 출력 {output} / 호출 수 {calls}".format(
            **{key: tokens.get(key) for key in ("new_input", "cached_input", "output", "calls")}
        )
    )
    print(f"읽은 문서: {len(summary['documents_read'])}개 / 전체 {summary['documents_total']}개")
    result = summary.get("grade")
    if result:
        tests, checks = result.get("existing_tests") or {}, result.get("checks") or {}
        print(
            f"채점: {result['status']}, 기존 테스트 {'통과' if tests.get('passed') else '실패'}"
            f", 과제 검사 {checks.get('passed')}/{checks.get('total')}"
        )
        for failure in (checks.get("failed") or [])[:30]:
            print(f"   - {failure['name']}: {failure['reason']}")
    return 0 if summary["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
