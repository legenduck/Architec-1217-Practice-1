// 리더보드: 강사 PC의 리더보드 서버에 접속해 전체 순위를 보고, 내 실행 기록 하나를 골라 올린다.
// 올릴 수 있는 것은 직접 설계로 실행해 채점을 통과한 기록이다. 순위는 총 입력 token이 적은 순이다.
// 처음 들어오면 이름과 강사 PC의 IP·포트를 묻는다. 한 사람은 "이름 + 이 PC의 IP"로 구분되고(강사 서버가 본다),
// 다시 올리면 더 좋은 기록만 남는다. 올라가는 것은 이름·총 입력 token·시간뿐이고 작업 지침의 내용은 올라가지 않는다.
// 강사 서버에는 이 사이트의 서버가 대신 다녀온다(runner/leaderboard.py). 연결이 안 되어도 실습은 그대로 진행된다.
// 짜임은 실습 2의 site/board.js와 같다.

import { $, api, duration, el, num } from "./util.js";

const SAVED = "practice1-board"; // 이 브라우저에 기억해 두는 접속 정보 { name, host, port }
const REFRESH_MS = 5000;
const UPLOAD_STAGE = "step3"; // 직접 설계

function saved() {
  try {
    const who = JSON.parse(localStorage.getItem(SAVED));
    return who && who.name && who.host && who.port ? who : null;
  } catch {
    return null;
  }
}

/** 직접 설계로 끝까지 실행해 채점을 통과한 실행만 올릴 수 있다(서버의 leaderboard.uploadable과 같은 조건). */
function uploadable(run) {
  return run.stage === UPLOAD_STAGE && run.status === "completed" && run.grade?.status === "passed" && run.tokens?.input_total > 0;
}

export function createBoard() {
  let who = saved();
  let timer = null;
  let asking = false; // 강사 서버에 묻는 중(겹쳐 묻지 않는다)
  let chosen = null; // 올리려고 고른 실행의 ID
  let runs = [];
  const head = $("#board-head");
  const list = $("#board-list");
  const mine = $("#board-mine");

  // ---- 입장 창: 이름, 강사 PC의 IP, 포트
  const dialog = el("dialog", { class: "popup board-dialog", "aria-labelledby": "board-enter-title" });
  document.body.append(dialog);
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  function ask() {
    const field = (label, name, value, extra = {}) =>
      el("label", { class: "board-field" }, el("span", { text: label }), el("input", { name, value: value ?? "", required: true, autocomplete: "off", spellcheck: "false", ...extra }));
    const error = el("p", { class: "board-error", role: "alert" });
    const submit = el("button", { type: "submit", class: "primary" }, "입장");
    const form = el("form", { onsubmit: enter },
      el("h2", { id: "board-enter-title", text: "리더보드에 입장합니다" }),
      el("p", { class: "lead", text: "이름과, 강사가 알려 준 IP와 포트를 입력해 주세요." }),
      field("이름", "name", who?.name, { maxlength: "20" }),
      el("div", { class: "board-address" },
        field("IP", "host", who?.host, { placeholder: "192.168.0.10", inputmode: "decimal" }),
        field("포트", "port", who?.port, { placeholder: "8000", inputmode: "numeric" })),
      error,
      el("div", { class: "buttons" },
        el("button", { type: "button", class: "ghost", onclick: () => dialog.close() }, "닫기"),
        submit));

    async function enter(event) {
      event.preventDefault();
      const next = { name: form.name.value.trim(), host: form.host.value.trim(), port: form.port.value.trim() };
      submit.disabled = true;
      submit.textContent = "접속 중…";
      error.textContent = "";
      try {
        const data = await fetchBoard(next);
        who = next;
        localStorage.setItem(SAVED, JSON.stringify(who));
        dialog.close();
        drawAll(data);
        watch();
      } catch (problem) {
        error.textContent = problem.message;
        submit.disabled = false;
        submit.textContent = "입장";
      }
    }

    dialog.replaceChildren(form);
    dialog.showModal();
  }

  const fetchBoard = ({ name, host, port }) => api(`/api/board?${new URLSearchParams({ name, host, port })}`);

  // ---- 그리기

  function drawHead(scoring) {
    head.replaceChildren(el("div", { class: "inner" },
      el("h1", { text: "리더보드" }),
      el("p", { class: "does", text: scoring || "강사 PC의 리더보드에 접속해 순위를 보고 내 기록을 올립니다." }),
      who
        ? el("span", { class: "board-who" }, `${who.name} · ${who.host}:${who.port}`,
          el("button", { type: "button", class: "text-button", onclick: ask }, "접속 정보 바꾸기"))
        : null));
  }

  function drawList(entries) {
    if (!entries.length) {
      list.replaceChildren(el("div", { class: "card" }, el("p", { class: "empty", text: "아직 올라온 기록이 없습니다." })));
      return;
    }
    list.replaceChildren(el("div", { class: "card" },
      el("table", { class: "board-table" },
        el("thead", {}, el("tr", {}, ["순위", "이름", "총 입력 token", "시간"].map((name, at) => el("th", { class: at > 1 ? "num" : "", text: name })))),
        el("tbody", {}, entries.map((entry) =>
          el("tr", { class: entry.mine ? "mine" : "" },
            el("td", { class: "rank", text: entry.rank }),
            el("td", { class: "name" }, entry.name, entry.mine ? el("span", { class: "badge pass", text: "나" }) : null),
            el("td", { class: "num score", text: num(entry.tokens) }),
            el("td", { class: "num", text: duration(entry.elapsed_seconds) })))))));
  }

  /** 내 실행 기록에서 하나를 골라 올린다. note: 올린 뒤 서버가 한 말 { text, ok } */
  function drawMine(note) {
    const ready = runs.filter(uploadable);
    if (!ready.length) {
      mine.replaceChildren(el("div", { class: "card" },
        el("p", { class: "empty", text: "올릴 수 있는 실행이 아직 없습니다. 직접 설계로 실행해 채점을 통과한 기록만 올릴 수 있습니다." })));
      return;
    }
    if (!ready.some((run) => run.id === chosen)) chosen = null;
    const send = el("button", { type: "button", class: "primary", disabled: !chosen, onclick: upload }, "고른 기록 올리기");
    const says = el("p", { class: `board-note${note && !note.ok ? " bad" : ""}`, role: "status", text: note?.text || "" });
    mine.replaceChildren(el("div", { class: "card" },
      el("h3", {}, "올릴 기록을 하나 고르세요", el("small", { text: "다시 올리면 더 좋은 기록만 남습니다. 작업 지침의 내용은 올라가지 않습니다." })),
      ...[...ready].reverse().map((run) =>
        el("label", { class: "board-run" },
          el("input", { type: "radio", name: "board-run", checked: run.id === chosen, onchange: () => { chosen = run.id; send.disabled = false; } }),
          el("span", { class: "name", text: `${run.name} ${run.order}` }),
          el("span", { class: "num", text: num(run.tokens.input_total) }),
          el("span", { class: "num", text: duration(run.elapsed_seconds) }))),
      el("div", { class: "board-send" }, says, send)));

    async function upload() {
      send.disabled = true;
      send.textContent = "올리는 중…";
      try {
        const data = await api("/api/board", { method: "POST", body: { ...who, run_id: chosen } });
        drawList(data.entries);
        drawMine({ text: data.message, ok: true });
      } catch (problem) {
        drawMine({ text: problem.message, ok: false });
      }
    }
  }

  function drawAll(data) {
    drawHead(data.scoring);
    drawList(data.entries);
    drawMine();
  }

  /** 접속하지 않았거나 접속이 끊겼을 때: 이유와 입장 버튼만 보인다. */
  function drawClosed(reason) {
    drawHead();
    list.replaceChildren(el("div", { class: "card" },
      el("p", { class: "empty", text: reason }),
      el("div", {}, el("button", { type: "button", class: "primary", onclick: ask }, who ? "접속 정보 확인하기" : "입장하기"))));
    mine.replaceChildren();
  }

  // ---- 새로 고침: 보고 있는 동안 순위만 다시 받는다(고르던 기록은 건드리지 않는다)

  async function refresh() {
    if (asking || !who || dialog.open) return;
    asking = true;
    try {
      const data = await fetchBoard(who);
      drawHead(data.scoring);
      drawList(data.entries);
    } catch {
      /* 잠깐 끊긴 것일 수 있다. 다음 차례에 다시 묻는다. */
    } finally {
      asking = false;
    }
  }

  function watch() {
    clearInterval(timer);
    timer = setInterval(refresh, REFRESH_MS);
  }

  /** 리더보드 화면을 연다. labeled: 이름과 순번이 붙은 내 실행 기록(app.js의 view.runs). */
  async function show(labeled) {
    runs = labeled;
    if (!who) {
      drawClosed("아직 리더보드에 입장하지 않았습니다.");
      ask();
      return;
    }
    try {
      drawAll(await fetchBoard(who));
      watch();
    } catch (problem) {
      drawClosed(problem.message);
    }
  }

  function hide() {
    clearInterval(timer);
    timer = null;
  }

  return { show, hide };
}
