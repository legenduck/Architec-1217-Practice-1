// 지침 페이지. 지침을 문서처럼 렌더링해서 보여 준다.
// 기본 방식과 수정 예시는 보기만 한다. 직접 설계에서는 보이는 모양 그대로 바로 고친다(writer.js).
// 고친 내용은 마크다운으로 바꿔 저장하고(to-markdown.js), 그것이 그대로 작업 지침이 된다.

import { renderMarkdown } from "./markdown.js";
import { $, api, el, num } from "./util.js";
import { createWriter } from "./writer.js";

export function createPrompt() {
  const view = $("#prompt-view"); // 문서
  const scroll = $("#prompt-scroll");
  const tools = $("#prompt-tools");
  const popup = $("#reference-popup");
  const reference = $("#prompt-reference");
  const meta = $("#prompt-meta");
  const reset = $("#reset");
  let info = null; // 서버가 준 지침 정보
  let source = ""; // 지금의 지침(마크다운)
  let saveTimer = null;
  let saving = Promise.resolve();
  // 데모(draft_only): 서버에 저장하지 않고 방식마다 이 페이지에만 들고 있는다. 새로고침하면 사라진다.
  const drafts = new Map();

  const lineCount = (value) => value.split("\n").length - (value.endsWith("\n") ? 1 : 0);

  function describe(extra = "") {
    if (!info) return;
    const name = document.createElement("b");
    name.textContent = info.file;
    meta.replaceChildren(
      name,
      `, ${num(lineCount(source))}줄, ${num(source.length)}자. `,
      info.draft_only
        ? "데모에서는 저장되지 않습니다. 새로고침하면 처음 지침으로 돌아갑니다."
        : info.editable ? "고친 내용은 자동으로 저장됩니다." : "이 지침은 고칠 수 없습니다.",
      extra ? ` ${extra}` : "",
    );
  }

  function save() {
    if (!info?.editable) return saving;
    if (info.draft_only) {
      drafts.set(info.stage, source);
      return saving;
    }
    clearTimeout(saveTimer);
    saving = api("/api/instructions", { method: "PUT", body: { text: source } })
      .then(() => describe("저장됨"))
      .catch((error) => describe(`저장 실패: ${error.message}`));
    return saving;
  }

  function changed() {
    if (info?.draft_only) {
      drafts.set(info.stage, source);
      describe();
      return;
    }
    describe("저장 중…");
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 700);
  }

  function draw() {
    view.replaceChildren(
      info?.editable
        ? createWriter(source, (text) => {
            source = text;
            changed();
          })
        : renderMarkdown(source),
    );
  }

  // 기법 참고 자료: 닫기 버튼이나 Esc로만 닫는다. 바깥을 눌러도 닫히지 않는다(글자를 끌어 복사하다 닫히지 않게).
  $("#open-reference").addEventListener("click", () => {
    popup.showModal();
    popup.scrollTop = 0;
  });
  $("#close-reference").addEventListener("click", () => popup.close());

  reset.addEventListener("click", async () => {
    if (!confirm("지금까지 고친 지침을 버리고 처음 지침으로 되돌릴까요?")) return;
    if (info?.draft_only) {
      drafts.delete(info.stage);
      info = await api(`/api/instructions?stage=${encodeURIComponent(info.stage)}`);
    } else {
      info = await api("/api/instructions/reset", { method: "POST", body: {} });
    }
    source = info.text;
    draw();
    describe("처음 지침으로 되돌렸습니다.");
  });

  return {
    /** 그 방식의 지침을 불러와 보여 준다. */
    async load(stageKey) {
      await save();
      info = await api(`/api/instructions?stage=${encodeURIComponent(stageKey)}`);
      source = info.draft_only && drafts.has(stageKey) ? drafts.get(stageKey) : info.text;
      tools.hidden = !info.editable;
      reset.hidden = !info.editable;
      draw();
      scroll.scrollTop = 0;
      describe();
      return info;
    },
    /** 실행 직전에 서버로 보낼 값. 고칠 수 없는 지침은 보내지 않는다. */
    forRun() {
      if (view.contains(document.activeElement)) document.activeElement.blur(); // 입력 중이던 한글을 마저 반영
      clearTimeout(saveTimer);
      return info?.editable ? { instructions: source } : {};
    },
    setReference(html) {
      reference.innerHTML = html; // 실습 레포에 들어 있는 고정 문서
      // 맨 위에 기법 이름을 모아 둔다. 누르면 그 카드로 간다.
      const names = [...reference.querySelectorAll("section")].map((card) =>
        el("button", { text: card.querySelector("h4").firstChild.textContent.trim(), onclick: () => card.scrollIntoView({ behavior: "smooth", block: "center" }) }));
      reference.querySelector("p")?.after(el("div", { class: "index" }, names));
    },
    info: () => info,
  };
}
