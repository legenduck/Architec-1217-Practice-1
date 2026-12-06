// 실행 화면의 질문. 실행을 보면서 답을 적는다.
// 해설이 있는 질문을 먼저, 정답이 없는 "생각해 볼 질문"을 그 아래에 둔다. 해설은 여기서 보여 주지 않는다(review.js).
// 답은 방식마다 따로, 적는 대로 이 PC에 저장된다. 적지 않아도 실습은 그대로 진행된다.
// per_run 질문(이번에 무엇을 고쳤는지)의 답은 실행마다 따로 남는다. 그래서 다음 실행에서는 빈칸으로 시작한다.

import { $, api, el } from "./util.js";

const WAIT = 600; // 글을 멈추고 이만큼 지나면 저장한다

/** 적은 줄 수만큼 칸의 높이를 맞춘다. */
function fit(area) {
  area.style.height = "auto";
  area.style.height = `${area.scrollHeight + 1}px`;
}

export function createQuestions() {
  const box = $("#questions");
  const status = $("#questions-status");
  const pending = new Map(); // 질문 → 저장할 일
  const saving = new Set(); // 서버에 저장하고 있는 일
  let shown = null; // 지금 보여 주는 방식과 실행

  async function save(where, body) {
    try {
      await api("/api/answers", { method: "PUT", body });
      if (shown === where) status.textContent = "저장됨";
    } catch (error) {
      if (shown === where) status.textContent = `저장 실패: ${error.message}`;
    }
  }

  function flush(key) {
    const job = pending.get(key);
    if (!job) return Promise.resolve();
    clearTimeout(job.timer);
    pending.delete(key);
    const work = job.run().finally(() => saving.delete(work));
    saving.add(work);
    return work;
  }

  /** 적던 답이 모두 저장될 때까지 기다린다. */
  const settle = () => Promise.all([...[...pending.keys()].map(flush), ...saving]);

  return {
    settle,
    /** 그 방식의 질문과 적어 둔 답을 보여 준다. */
    async show({ key: stage, questions: list = [] }, run) {
      const where = `${stage}/${run}`;
      if (shown === where) return;
      await settle();
      const { answers } = await api(`/api/answers?stage=${encodeURIComponent(stage)}&run=${encodeURIComponent(run)}`);
      shown = where;
      status.textContent = "";
      const row = (question) => {
        const area = el("textarea", { rows: "1", spellcheck: "false", maxlength: "2000", placeholder: "나의 답변" });
        area.value = answers[question.key] || "";
        area.addEventListener("input", () => {
          fit(area);
          status.textContent = "저장 중…";
          clearTimeout(pending.get(question.key)?.timer);
          pending.set(question.key, { run: () => save(where, { stage, question: question.key, text: area.value, run }), timer: setTimeout(() => flush(question.key), WAIT) });
        });
        area.addEventListener("blur", () => flush(question.key));
        return el("li", {}, el("label", {}, el("span", { text: question.text }), area));
      };
      const closed = list.filter((question) => question.answer);
      const open = list.filter((question) => !question.answer);
      $("#questions-card").hidden = !list.length;
      box.replaceChildren(el("ol", {}, closed.map(row)));
      if (open.length) box.append(el("h4", { text: "생각해 볼 질문" }), el("ol", {}, open.map(row)));
      box.scrollTop = 0;
      box.querySelectorAll("textarea").forEach(fit);
    },
  };
}
