// 팝업 둘. 다음 방식으로 넘어갈 때의 정리 창(질문, 해설, 내가 적은 답)과, 준비 중인 단계를 눌렀을 때의 안내.

import { $, api, el } from "./util.js";

/** 아직 준비되지 않은 단계가 무엇이고 왜 하는지 알려 준다. */
export function showNotice(stage) {
  const dialog = $("#notice");
  dialog.replaceChildren(
    el("h2", {}, stage.name, el("span", { class: "soon", text: "준비 중" })),
    ...(stage.notice || []).map((text) => el("p", { text })),
    el("p", { class: "last", text: "현재 준비 중인 단계입니다." }),
    el("div", { class: "buttons" }, el("button", { class: "primary", text: "닫기", onclick: () => dialog.close() })),
  );
  dialog.showModal();
}

/** 데모에서 기록이 없는 방식(직접 설계)의 실행을 눌렀을 때. resultHash가 있으면 결과 페이지로 넘어가는 버튼을 단다. */
export function showDemoNoRun(stage, resultHash) {
  const dialog = $("#notice");
  const close = el("button", { class: resultHash ? "ghost" : "primary", text: "닫기", onclick: () => dialog.close() });
  const toResult = resultHash
    ? el("button", { class: "primary", text: "결과 페이지로 넘어가기", onclick: () => { dialog.close(); location.hash = resultHash; } })
    : null;
  dialog.replaceChildren(
    el("h2", { text: stage.name }),
    el("p", { class: "last", text: stage.demo_no_run }),
    el("div", { class: "buttons" }, close, ...(toResult ? [toResult] : [])),
  );
  dialog.showModal();
}

/** 창을 띄우고, 넘어가기를 누르면 onNext를 부른다. 해설이 있는 질문이 없으면 바로 넘어간다. */
export async function showReview(stage, onNext) {
  const items = (stage.questions || []).filter((question) => question.answer);
  if (!items.length) return onNext();
  const { answers } = await api(`/api/answers?stage=${encodeURIComponent(stage.key)}`).catch(() => ({ answers: {} }));
  const dialog = $("#review");
  const move = el("button", { class: "primary", text: "다음 단계로 넘어가기", onclick: () => {
    dialog.close();
    onNext();
  } });
  dialog.replaceChildren(
    el("h2", { text: `${stage.name} 정리` }),
    el("ol", {}, items.map((question) => {
      const mine = (answers[question.key] || "").trim();
      return el("li", {},
        el("p", { class: "q", text: question.text }),
        el("div", { class: "model" }, el("small", { text: "해설" }), el("ul", {}, question.answer.map((text) => el("li", { text })))),
        el("div", { class: `mine${mine ? "" : " none"}` }, el("small", { text: "나의 답변" }), el("p", { text: mine || "작성한 답변이 없습니다." })));
    })),
    el("div", { class: "buttons" }, el("button", { class: "ghost", text: "결과 페이지로 돌아가기", onclick: () => dialog.close() }), move),
  );
  dialog.showModal();
  dialog.scrollTop = 0;
  move.focus({ preventScroll: true });
}
