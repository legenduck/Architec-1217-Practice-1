"""실행 준비."""

from __future__ import annotations

import pytest

from runner.config import Paths
from runner.prepare_run import NotReady, prepare_run


def test_each_run_starts_from_a_fresh_copy_with_that_stages_instructions(paths: Paths) -> None:
    run = prepare_run(paths, "step2")
    system_prompt = (paths.agents_md / "system-prompt.md").read_text(encoding="utf-8")
    work_instructions = (paths.agents_md / "step2-read-on-demand.md").read_text(encoding="utf-8")
    # Codex가 읽는 AGENTS.md는 시스템 프롬프트 뒤에 그 단계의 작업 지침을 붙인 것이다.
    agents_md = (run.workspace / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_md == system_prompt.rstrip("\n") + "\n\n" + work_instructions
    assert agents_md.startswith("# 역할") and "# 작업 방식" in agents_md
    # 실행 기록에는 수강생이 보는 작업 지침만 남긴다.
    assert run.instructions.read_text(encoding="utf-8") == work_instructions
    assert run.request.read_text(encoding="utf-8") == (paths.tasks / "coupon-task" / "request.md").read_text(
        encoding="utf-8"
    )
    assert (run.workspace / "src" / "parkfee" / "__init__.py").is_file()
    assert (run.workspace / "tests" / "conftest.py").is_file()
    # 주차 레포 원본에는 지침이 들어가지 않는다.
    assert not (paths.parking_repo / "AGENTS.md").exists()


def test_two_runs_do_not_share_a_folder(paths: Paths) -> None:
    first, second = prepare_run(paths, "step1"), prepare_run(paths, "step1")
    assert first.folder != second.folder
    (first.workspace / "src" / "parkfee" / "__init__.py").write_text("changed", encoding="utf-8")
    assert (second.workspace / "src" / "parkfee" / "__init__.py").read_text(encoding="utf-8") != "changed"


def test_step3_starts_from_the_start_file_then_uses_the_learners_edits(paths: Paths) -> None:
    assert not paths.my_agents_md.exists()
    first = prepare_run(paths, "step3")
    start = (paths.agents_md / "step3-start.md").read_text(encoding="utf-8")
    assert first.instructions.read_text(encoding="utf-8") == start
    paths.my_agents_md.write_text("고친 지침", encoding="utf-8")
    second = prepare_run(paths, "step3")
    assert second.instructions.read_text(encoding="utf-8") == "고친 지침"
    agents_md = (second.workspace / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_md.startswith("# 역할") and agents_md.endswith("\n\n고친 지침")


def test_work_instructions_differ_only_in_how_documents_are_read(paths: Paths) -> None:
    """두 지침은 문서를 읽는 방식만 다르다. 문서 본문이나 문서별 안내를 붙여 넣지 않는다."""
    basic = (paths.agents_md / "step1-read-everything.md").read_text(encoding="utf-8")
    example = (paths.agents_md / "step2-read-on-demand.md").read_text(encoding="utf-8")
    for text in (basic, example):
        assert "# 작업 방식" in text and "## 문서" in text and "## 테스트" in text
        assert ".md" not in text.replace("docs/문서목록.md", "")  # 목차 말고는 특정 문서를 짚어 주지 않는다
    # 앞의 소개와 원칙은 흔히 넣지만 없어도 되는 말이다. 직접 설계에서 지워 볼 수 있게 일부러 두었고, 두 지침이 똑같다.
    before, after = basic.split("# 작업 방식"), example.split("# 작업 방식")
    assert before[0] == after[0] and before[0].startswith("# 프로젝트 소개")
    assert basic.split("## 테스트")[1] == example.split("## 테스트")[1]
    assert before[1].split("## 테스트")[0] != after[1].split("## 테스트")[0]
    # 수정 예시는 목차 파일의 위치를 알려 준다. 그 파일이 실제로 있어야 한다.
    assert "docs/문서목록.md" in example and "docs/문서목록.md" not in basic
    assert (paths.parking_repo / "docs" / "문서목록.md").is_file()
    # 직접 설계의 시작 지침은 문서를 읽는 방식만 비어 있다. 수강생이 채운다.
    start = (paths.agents_md / "step3-start.md").read_text(encoding="utf-8")
    assert start.split("## 문서")[0] == example.split("## 문서")[0]
    assert start.split("## 코드 수정")[1] == example.split("## 코드 수정")[1]
    assert "TODO" in start and "목차" not in start


def test_a_stage_that_is_not_ready_leaves_no_trace(paths: Paths) -> None:
    """일반화 과제는 아직 과제 파일이 없다."""
    with pytest.raises(NotReady, match="과제 파일"):
        prepare_run(paths, "new-task")
    assert not paths.run_history.exists() or not any(paths.run_history.iterdir())


def test_unknown_stage_is_rejected(paths: Paths) -> None:
    with pytest.raises(ValueError):
        prepare_run(paths, "step9")
