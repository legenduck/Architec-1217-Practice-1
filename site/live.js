// 실행 화면: Codex가 하는 일을 실시간 기록으로 그린다.
//   계기판              경과 시간, 모델 호출, 총 입력 token, 총 출력 token, 평균 context token, cache hit, 읽은 문서
//   진행 (왼쪽)          Codex가 한 일을 순서대로
//   context에 들어온 것  명령의 출력이 종류별로 얼마나 쌓였는지 (오른쪽 아래)
// 오른쪽 위의 질문은 questions.js에 있다.

import { $, baseName, duration, el, gaugeLabel, num } from "./util.js";

const KIND = { message: "메시지", command: "명령", file_change: "파일", other: "기타" };
const CHANGE = { add: "추가", update: "수정", delete: "삭제" };
// context에 들어온 것의 종류. 서버(read_codex_log.context_kind)가 명령을 보고 나눈 것이다.
const CONTEXT = [
  { key: "docs", label: "문서 읽기", note: (item) => `문서 ${num(item.files ?? 0)}개` },
  { key: "tests", label: "테스트 출력", note: (item) => `${num(item.commands)}회` },
  { key: "code", label: "코드 읽기", note: (item) => `명령 ${num(item.commands)}개` },
  { key: "other", label: "그 밖의 명령", note: (item) => `명령 ${num(item.commands)}개` },
];
// 막대의 눈금. 가장 긴 막대가 눈금을 넘으면 다음 눈금으로 올린다. 그래야 실행 중에 막대가 자라는 것이 보인다.
const SCALES = [2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000, 1000000, 2000000, 5000000];

export function createLive(documents) {
  const gauges = $("#gauges");
  const contextBox = $("#context-bars");
  const timeline = $("#timeline");
  const scroller = $("#timeline-box");
  let shownSteps = 0;
  let instructionChars = 0;
  let readCount = 0;

  // ---- context에 들어온 것 ----
  function drawContext(context) {
    const items = CONTEXT.map((kind) => ({ ...kind, ...(context?.[kind.key] || { chars: 0, commands: 0 }) }));
    const longest = Math.max(instructionChars, ...items.map((item) => item.chars));
    const scale = SCALES.find((value) => value >= longest) || longest;
    const row = (key, label, chars, note) =>
      el(
        "div",
        { class: `ctx-row k-${key}` },
        el("span", { class: "name", text: label }),
        el("span", { class: "track" }, el("span", { class: "fill", style: { width: `${chars ? Math.max(0.6, (chars / scale) * 100) : 0}%` } })),
        el("span", { class: "chars", text: `${num(chars)}자` }),
        el("span", { class: "note", text: note }),
      );
    contextBox.replaceChildren(
      ...items.map((item) => row(item.key, item.label, item.chars, item.note(item))),
      row("always", "작업 지침", instructionChars, "호출마다 다시 들어감"),
      el("div", { class: "ctx-scale", text: `막대 끝이 ${num(scale)}자입니다.` }),
    );
  }

  // ---- 계기판 ----
  function gauge(label, value, sub) {
    const [name, tip] = gaugeLabel(label);
    return el("div", { class: "gauge" }, name, el("div", { class: "v", text: value }), el("div", { class: "s", text: sub || " " }), tip);
  }

  function drawGauges({ elapsed, tokens, running }) {
    // token 숫자는 Codex의 세션 기록에서 온다. 아직 못 읽었으면 줄표로 둔다.
    const waiting = running ? "집계 중" : "기록 없음";
    const has = tokens?.input_total != null;
    const calls = tokens?.calls;
    gauges.replaceChildren(
      gauge("경과 시간", duration(elapsed), running ? "실행 중" : "완료"),
      gauge("모델 호출", calls != null ? `${num(calls)}회` : "–", calls != null ? "" : waiting),
      gauge("총 입력 token", has ? num(tokens.input_total) : "–", has ? `새로운 입력 ${num(tokens.new_input)}` : waiting),
      gauge("총 출력 token", tokens?.output != null ? num(tokens.output) : "–", tokens?.output != null ? "" : waiting),
      // 호출 한 번에 들어간 입력의 평균. 호출할 때마다 그때까지의 context가 통째로 들어간다.
      gauge("평균 context token", has && calls ? num(Math.round(tokens.input_total / calls)) : "–", has && calls ? "호출 한 번의 입력" : waiting),
      gauge("cache hit", has && tokens.input_total ? `${Math.round((tokens.cached_input / tokens.input_total) * 100)}%` : "–", has ? "입력 중 재사용한 비율" : waiting),
      gauge("읽은 문서", `${readCount} / ${documents.length}`, ""),
    );
  }

  // ---- 진행 ----
  function stepRow(step, docsHere) {
    let what = "";
    let tag = "";
    if (step.kind === "message") what = step.text;
    else if (step.kind === "command") {
      what = step.command;
      tag = step.status === "failed" ? `실패${step.exit_code != null ? ` (종료 코드 ${step.exit_code})` : ""}` : step.output_chars ? `출력 ${num(step.output_chars)}자` : "";
    } else if (step.kind === "file_change") {
      what = step.changes.map((change) => `${CHANGE[change.kind] || change.kind} ${change.path}`).join(", ");
      tag = step.status === "failed" ? "실패" : "";
    } else what = step.text || step.item_type;

    const hasOutput = step.kind === "command" && step.output;
    const row = el(
      "div",
      { class: "row" },
      el("span", { class: "i", text: String(step.index) }),
      el("span", { class: "kind", text: KIND[step.kind] || step.kind }),
      el("span", { class: "what", title: step.kind === "message" ? null : what, text: what }),
      el("span", { class: "tag", text: tag }),
      // 그 명령의 출력이 얼마나 컸는지. 색은 context에 들어온 것의 종류와 같다.
      // 종류 이름 앞에 k-를 붙인다. 그냥 docs라고 하면 아래 줄의 "읽은 문서"(.docs) 모양이 같이 먹어서 막대가 다음 줄로 밀린다.
      step.kind === "command" && step.output_chars
        ? el("span", { class: `size k-${step.context_kind || "other"}`, title: `출력 ${num(step.output_chars)}자`, style: { width: `${Math.max(3, Math.min(72, Math.round(step.output_chars / 450)))}px` } })
        : el("span", { class: "size none" }),
      docsHere.length ? el("span", { class: "docs", text: `읽은 문서: ${docsHere.join(", ")}` }) : null,
    );
    const item = el("li", { class: `step ${step.kind}${step.status === "failed" ? " failed" : ""}${hasOutput ? " has-output" : ""}` }, row);
    if (hasOutput) {
      let pre = null;
      row.addEventListener("click", () => {
        if (pre) {
          pre.remove();
          pre = null;
          return;
        }
        const more = step.output_chars > step.output.length ? `\n… (${num(step.output_chars)}자 중 앞부분. 전체는 원본 로그에서)` : "";
        pre = el("pre", { text: step.output + more });
        item.append(pre);
      });
    }
    return item;
  }

  function addSteps(steps, read) {
    if (!steps.length) return;
    const nearBottom = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80;
    const byStep = new Map();
    for (const entry of read) for (const index of entry.steps) (byStep.get(index) || byStep.set(index, []).get(index)).push(baseName(entry.path));
    for (const step of steps) {
      if (step.index <= shownSteps) continue;
      timeline.append(stepRow(step, byStep.get(step.index) || []));
      shownSteps = step.index;
    }
    if (nearBottom) scroller.scrollTop = scroller.scrollHeight;
  }

  return {
    /** 새 실행을 그리기 전에 비운다. */
    reset(instructions) {
      shownSteps = 0;
      readCount = 0;
      instructionChars = instructions?.chars || 0;
      timeline.replaceChildren();
      drawContext(null);
      drawGauges({ elapsed: 0, tokens: null, running: true });
    },
    /** 서버가 준 새 단계와 지금까지의 상태를 반영한다. */
    update(detail) {
      readCount = detail.documents_read.length;
      addSteps(detail.steps, detail.documents_read);
      drawContext(detail.context);
      const tokens = detail.running ? detail.tokens_live : detail.summary?.tokens;
      drawGauges({ elapsed: detail.elapsed, tokens, running: detail.running });
      if (!detail.steps.length && !shownSteps && !detail.running && !timeline.children.length) {
        timeline.append(el("li", { class: "empty", text: "기록된 것이 없습니다." }));
      }
    },
    tick(elapsed) {
      const value = gauges.querySelector(".gauge .v");
      if (value) value.textContent = duration(elapsed);
    },
    stepCount: () => shownSteps,
  };
}
