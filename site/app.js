// 페이지를 넘기며 진행한다: 소개 → 지침 → (실행 버튼) → 실행 → 결과 → 다음 단계의 지침 …
// 주소의 # 뒤가 지금 페이지다.  #/intro  #/step1/prompt  #/step1/run/<실행>  #/step1/result/<실행>  #/board(리더보드)

import { createBoard } from "./board.js";
import { createPrompt } from "./editor.js";
import { createLive } from "./live.js";
import { cameFrom, enteredPrompt, lastRun, sawRun } from "./origin.js";
import { createQuestions } from "./questions.js";
import { showDemoNoRun, showNotice, showReview } from "./review.js";
import { renderMarkdown } from "./markdown.js";
import { createResults, labelRuns } from "./results.js";
import { $, api, duration, el, rich } from "./util.js";

const PAGES = ["intro", "prompt", "run", "result"];
const BOARD = "board"; // 리더보드: 방식에 딸리지 않은 화면이라 따로 둔다
const STEP_NAMES = { prompt: "지침", run: "실행", result: "결과" };
const POLL_MS = 1000;

const view = {
  state: null, // 서버가 처음에 준 것: 실습 문장, 단계, 문서 목록
  runs: [], // 이름이 붙은 실행 기록
  running: null, // 지금 도는 실행의 ID
  route: { page: "intro" },
  hash: null, // 지금 화면의 주소. 다음 화면에서는 "어디서 왔는지"가 된다
  beforeBoard: null, // 리더보드에 들어오기 전에 보던 화면의 주소. "돌아가기"가 그리로 간다
  drawnRun: null, // 실행 페이지에 지금 그려져 있는 실행
  clock: null, // 경과 시간을 이어 세기 위한 기준 { at, elapsed }
  timer: null,
};

const prompt = createPrompt();
let live = null;
let questions = null;
const results = createResults({ onSelect: (id) => go(`#/${runOf(id).stage}/result/${id}`) });
const board = createBoard();

const stageInfo = (key) => view.state.stages.find((stage) => stage.key === key);
const runOf = (id) => view.runs.find((run) => run.id === id);
const runsOf = (stageKey) => view.runs.filter((run) => run.stage === stageKey);
// 그 방식에서 보여 줄 실행: 마지막으로 보던 실행, 없으면 가장 나중에 한 실행
const currentOf = (stageKey) => runsOf(stageKey).find((run) => run.id === lastRun(stageKey)) || runsOf(stageKey).at(-1);

// ---------------------------------------------------------------- 주소와 페이지

function parseRoute() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (!parts.length || parts[0] === "intro") return { page: "intro" };
  if (parts[0] === BOARD) return { page: BOARD };
  const [stage, page = "prompt", runId] = parts;
  if (!stageInfo(stage) || !PAGES.includes(page) || page === "intro") return { page: "intro" };
  if (!stageInfo(stage).ready && stageInfo(stage).notice) return { page: "intro" }; // 준비 중인 단계에는 아직 화면이 없다
  return { page, stage, runId };
}

function go(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

async function render() {
  const route = parseRoute();
  // 지침 화면에 소개나 결과에서 들어왔으면 그 자리를 기억한다. "이전"을 누르면 그리로 돌아간다.
  if (route.page === "prompt" && view.hash && ["intro", "result"].includes(view.route.page)) enteredPrompt(route.stage, view.hash);
  if (route.page === BOARD && view.route.page !== BOARD) view.beforeBoard = view.hash;
  if (route.page !== BOARD) board.hide(); // 리더보드를 떠나면 순위를 다시 받아 오는 일을 멈춘다
  view.route = route;
  view.hash = location.hash || "#/intro";
  for (const name of [...PAGES, BOARD]) $(`#page-${name}`).hidden = name !== route.page;
  document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close()); // 팝업을 열어 둔 채 뒤로 가면 팝업도 닫는다
  renderTrail();
  try {
    if (route.page === "intro") renderIntro();
    else if (route.page === "prompt") await renderPrompt(route.stage);
    else if (route.page === "run") await renderRun(route);
    else if (route.page === BOARD) await renderBoard();
    else await renderResult(route);
  } catch (error) {
    alert(error.message);
  }
}

window.addEventListener("hashchange", render);

// ---------------------------------------------------------------- 맨 위 줄

function renderTrail() {
  const trail = $("#trail");
  const items = [el("a", { href: "#/intro", class: view.route.page === "intro" ? "on" : "", text: "소개" })];
  for (const stage of view.state.stages) {
    // 실행 중이면 그 실행, 아니면 마지막으로 보던 실행으로 간다.
    const latest = runOf(view.running)?.stage === stage.key ? runOf(view.running) : currentOf(stage.key);
    let mark = null;
    if (!stage.ready) mark = el("span", { class: "mark", text: "준비 중" });
    else if (latest?.id === view.running) mark = el("span", { class: "mark live", text: "실행 중" });
    items.push(el("span", { class: "sep", text: "›" }));
    items.push(
      el(
        "a",
        {
          href: latest ? `#/${stage.key}/${latest.id === view.running ? "run" : "result"}/${latest.id}` : `#/${stage.key}/prompt`,
          onclick: (event) => {
            if (stage.ready || !stage.notice) return;
            event.preventDefault(); // 준비 중인 단계는 화면 대신 안내를 띄운다
            showNotice(stage);
          },
          class: `${view.route.stage === stage.key ? "on" : ""}${stage.ready ? "" : " off"}`,
        },
        stage.name,
        mark,
      ),
    );
  }
  trail.replaceChildren(...items);
  // 리더보드 버튼. 데모 페이지에서는 리더보드를 쓸 수 없어 보이지 않게 한다.
  $("#bar-board").hidden = Boolean(view.state.demo);
  $("#bar-board").className = `bar-link${view.route.page === BOARD ? " on" : ""}`;
  renderBarStatus();
}

function renderBarStatus() {
  const node = $("#bar-status");
  const run = view.running && runOf(view.running);
  node.hidden = !view.running;
  if (!view.running) return;
  const elapsed = view.clock ? view.clock.elapsed + ((Date.now() - view.clock.at) / 1000) * clockSpeed() : 0;
  node.textContent = `${run?.name || ""} 실행 중, ${duration(elapsed)}`;
  node.href = `#/${run?.stage || "step1"}/run/${view.running}`;
}

/** 화면의 머리. 제목에는 방식의 이름(title, 없으면 name)만 둔다(지침, 실행, 결과는 그 위의 줄에 나온다). run을 주면 몇 번째 실행인지 붙인다. */
function head(target, stageKey, page, extra = [], width = "", run = null) {
  const stage = stageInfo(stageKey);
  const where = el("div", { class: "where" });
  ["prompt", "run", "result"].forEach((name, index) => {
    if (index) where.append(el("span", { class: "arrow", text: "→" }));
    where.append(el(name === page ? "b" : "span", { text: STEP_NAMES[name] }));
  });
  const node = $(target);
  node.className = `page-head ${width}`;
  node.replaceChildren(el("div", { class: "inner" }, where, el("h1", { text: `${stage.title || stage.name} ${run?.order || ""}`.trim() }), ...extra));
  return stage;
}

// ---------------------------------------------------------------- 1. 소개

// 소개 페이지의 글. 실습 자료들이 흔히 쓰는 짜임을 따른다:
// 제목 없는 첫 문단(맥락 한 문장 + 이 실습에서 하는 일) → 학습 목표 → 시나리오 → 진행 → 평가 기준.
// 제목은 짧은 명사로 적는다. 실행해서 알게 될 결과(어느 지침이 싸다, 어느 지침이 틀린다)는 적지 않는다.
const INTRO = {
  // 글 안의 **…**는 굵게, __…__는 밑줄. 굵게는 핵심 낱말에, 밑줄은 꼭 가져갈 말(목표, 맡은 일, 성공 기준)에만 쓴다.
  // 첫 문단: 맥락 한 문장, 줄을 바꿔서 이 실습에서 하는 일 한 문장.
  opening: [
    "Coding Agent는 작업하는 동안 저장소의 문서와 코드를 스스로 찾아 열어 보고, 그 내용은 **모두 모델이 읽게 되어 context에 들어갑니다**.",
    "이 실습에서는 강의에서 배운 내용을 활용해 Coding Agent의 **작업 방식을 바꿔서**, 주어진 과제를 __정확하면서도 효율적으로__ 수행하게 만들어 봅니다.",
  ],
  // 학습 목표: README의 학습 목표와 같은 문장을 쓴다. 아래 진행(관찰·설계)과 평가 기준(판단)에 이어진다.
  goals: [
    "**관찰**: Codex가 작업하면서 무엇을 읽고, 어디에 token을 쓰는지 실행 화면으로 확인한다.",
    "**설계**: 배운 기법으로 Codex가 작업하는 방식을 설계해 **작업 지침(AGENTS.md)**에 적는다.",
    "**판단**: 정확도와 비용을 함께 보고, 이 과제에 맞는 작업 방식이 무엇인지 판단한다.",
  ],
  // 시나리오: 만들어 둔 설정을 나열하지 않고, 수강생이 놓인 장면과 그 안에서 맡은 일을 이야기로 적는다.
  scenario: [
    "여러분은 주차장 운영사 연세파킹의 요금 계산 프로그램에 **할인 쿠폰 기능**을 넣어야 합니다. **코드 수정은 Codex가 수행**합니다.",
    "작업용 프로젝트 폴더에는 코드와 관련 문서가 함께 있습니다. 다만 이전 담당자가 정리와는 거리가 먼 사람이었나 봅니다. 문서 폴더가 상당히 난잡하군요. " +
      "그래서 Codex는 규정, 공문, 법률 문서 등 **여러 문서를 검토**하고, 할인 쿠폰에 관한 정보를 반영해 코드를 수정해야 합니다.",
    "여러분이 할 일은 __Codex가 작업하는 방식을 설계__해 **작업 지침(AGENTS.md)**에 적는 것입니다.",
  ],
  // 진행: 목록에 들어가기 전에 어떻게 하는지를 먼저 짧게 말한다.
  flow: "Codex에게 같은 과제를 **작업 방식만 바꿔 가며** 여러 번 시키고, 무엇이 달라지는지 관찰합니다. 작업 방식에 따라 비용은 얼마나 달라질까요?",
  runTime: "실행 한 번에 **5분에서 10분쯤** 걸리고, 그동안 Codex가 작업하는 과정이 화면에 나옵니다.",
  // 평가 기준: 채점하는 절차를 늘어놓지 않고, 무엇을 좋은 결과로 보는지와 그 까닭을 적는다.
  // 숫자 하나하나의 뜻은 그 숫자가 나오는 결과 화면에 둔다.
  criteria: [
    ["정확도", "쿠폰을 적용한 요금이 맞는지, 기존 기능이 그대로 동작하는지 자동으로 채점합니다."],
    ["비용", "작업하는 동안 모델이 읽은 양, 곧 입력 token의 총량으로 봅니다."],
  ],
  // 프로젝트 폴더: Codex가 작업하는 곳이 무엇이고 무엇이 얼마나 들어 있는지. 문서 폴더의 안쪽은 보여 주지 않는다.
  // 숫자는 서버가 준다(state.project). 문서 수는 지금 폴더에서 센 값이다.
  project: "Codex가 작업하는 곳은 연세파킹의 주차 요금 계산 프로그램 **parkfee**의 프로젝트 폴더입니다. 실습을 위해 만든 가상의 프로젝트입니다.",
  // 폴더 그림은 [이름, 설명]의 줄들이다. 글꼴에 따라 칸이 어긋나지 않게 표처럼 두 칸으로 그린다.
  projectTree: ({ tests, documents }) => [
    ["parkfee/", ""],
    ["├── src/", "주차 요금 계산 프로그램"],
    ["├── data/", "요금표, 정기권, 쿠폰 데이터"],
    ["├── tests/", `기존 테스트 ${tests}개`],
    ["└── docs/", `문서 ${documents}개 (개발 문서, 규정, 회의록, 메모 등)`],
  ],
  rule: "정확하지 않으면 비용이 낮아도 의미가 없습니다. 그래서 __채점을 통과한 실행끼리만 비용을 비교__합니다.",
  fair: "모든 실행은 같은 모델, 같은 코드와 문서, 같은 요청으로 진행합니다. 달라지는 것은 작업 방식뿐입니다.",
};

function renderIntro() {
  const { practice, stages } = view.state;
  const article = $("#intro");
  if (!article.children.length) {
    // 방식마다 무엇을 하는지만 적는다. 어떤 결과가 나오는지는 실행해서 확인할 내용이므로 미리 말하지 않는다.
    const steps = el("ol", { class: "steps" }, stages.map((stage) =>
      el("li", { class: stage.ready ? "" : "off" }, el("strong", { text: stage.name + (stage.ready ? "" : " (준비 중)") }), stage.does)));
    const request = el("details", {}, el("summary", { text: "Codex에게 시키는 일 보기" }));
    api("/api/request?stage=step1").then((data) => request.append(renderMarkdown(data.text))).catch(() => {});
    article.append(
      ...(view.state.demo?.notice ? [el("p", { class: "demo-notice", text: view.state.demo.notice })] : []),
      el("h1", { text: practice.title }),
      ...INTRO.opening.map((text) => el("p", {}, rich(text))),

      el("h2", { text: "학습 목표" }),
      el("ul", {}, INTRO.goals.map((text) => el("li", {}, rich(text)))),

      el("h2", { text: "시나리오" }),
      ...INTRO.scenario.map((text) => el("p", {}, rich(text))),
      request,

      el("h2", { text: "프로젝트 폴더" }),
      el("p", {}, rich(INTRO.project)),
      el("div", { class: "tree" }, INTRO.projectTree(view.state.project).flatMap(([name, text]) => [el("code", { text: name }), el("span", { text })])),

      el("h2", { text: "진행" }),
      el("p", {}, rich(INTRO.flow)),
      steps,
      el("p", {}, rich(INTRO.runTime)),

      el("h2", { text: "평가 기준" }),
      el("p", { text: "결과는 두 가지로 평가합니다." }),
      el("dl", {}, INTRO.criteria.flatMap(([name, text]) => [el("dt", { text: name }), el("dd", { text })])),
      el("p", {}, rich(INTRO.rule)),
      el("p", { class: "small", text: INTRO.fair }),

    );
  }
  const actions = [el("span", { class: "grow" })];
  const last = view.runs.at(-1);
  if (view.running) actions.push(el("button", { class: "ghost", text: "실행 중인 화면으로", onclick: () => go(`#/${runOf(view.running)?.stage || "step1"}/run/${view.running}`) }));
  else if (last) actions.push(el("button", { class: "ghost", text: `이어서 하기: ${last.name} ${last.order} 결과`, onclick: () => go(`#/${last.stage}/result/${last.id}`) }));
  actions.push(el("button", { class: "primary", text: "다음", onclick: () => go("#/step1/prompt") }));
  $("#intro-actions").replaceChildren(...actions);
}

// ---------------------------------------------------------------- 2. 지침

function previousOf(stageKey) {
  // 들어온 자리로 돌아간다. 그 자리가 없어진 실행의 결과면 아래의 순서를 따른다.
  const from = cameFrom(stageKey);
  const runId = from?.match(/\/result\/(.+)$/)?.[1];
  if (from && (!runId || runOf(runId))) return from;
  const keys = view.state.stages.map((stage) => stage.key);
  const before = keys[keys.indexOf(stageKey) - 1];
  if (!before) return "#/intro";
  const run = currentOf(before);
  return run ? `#/${before}/result/${run.id}` : `#/${before}/prompt`;
}

async function renderPrompt(stageKey) {
  const texts = stageInfo(stageKey);
  const stage = head("#prompt-head", stageKey, "prompt", [
    el("p", { class: "does", text: texts.prompt }),
    ...(texts.about || []).map((text) => el("p", { class: "about", text })),
  ]);
  const info = await prompt.load(stageKey);
  $("#prompt-head").className = "page-head w-read"; // 제목을 문서의 폭에 맞춘다
  const confirm = $("#confirm");
  confirm.disabled = Boolean(view.running) || !stage.ready;
  confirm.title = view.running ? "다른 실행이 끝난 뒤에 실행할 수 있습니다." : "이 지침으로 Codex를 실행합니다.";
  $("#prompt-back").onclick = () => go(previousOf(stageKey));
  confirm.onclick = () => startRun(stageKey);
}

async function startRun(stageKey) {
  const stage = stageInfo(stageKey);
  if (stage?.demo_no_run) {
    // 데모: 기록이 없는 방식은 실행하지 않는다. 마지막으로 본 실행의 결과로 넘어갈 수 있게 한다.
    const last = view.runs.at(-1);
    return showDemoNoRun(stage, last ? `#/${last.stage}/result/${last.id}` : null);
  }
  const confirm = $("#confirm");
  confirm.disabled = true;
  confirm.textContent = "준비 중…";
  try {
    const { id } = await api("/api/runs", { method: "POST", body: { stage: stageKey, ...prompt.forRun() } });
    view.running = id;
    view.clock = { at: Date.now(), elapsed: 0 };
    await refreshRuns();
    startPolling();
    go(`#/${stageKey}/run/${id}`);
  } catch (error) {
    alert(error.message);
    confirm.disabled = false;
  } finally {
    confirm.textContent = "실행";
  }
}

// ---------------------------------------------------------------- 3. 실행

async function renderRun(route) {
  const id = route.runId || (view.running && runOf(view.running)?.stage === route.stage ? view.running : currentOf(route.stage)?.id);
  if (!id || !runOf(id)) return go(`#/${route.stage}/prompt`);
  const run = runOf(id);
  const isLive = id === view.running;
  const replay = view.state.demo && isLive
    ? [el("p", { class: "demo-notice", text: `리플레이 중입니다. 실제로 테스트한 결과를 ${view.state.demo.speed}배속으로 다시 보여 주고 있습니다.` })]
    : [];
  head("#run-head", run.stage, "run", [el("p", { class: "does", text: "Codex가 작업 지침에 따라 과제를 수행합니다." }), ...replay], "one-line", run);
  $("#stop").hidden = !isLive;
  $("#to-result").hidden = isLive;
  $("#to-result").onclick = () => go(`#/${run.stage}/result/${id}`);
  sawRun(run.stage, run.id);
  questions.show(stageInfo(run.stage), run.id);
  if (view.drawnRun !== id || !isLive) {
    const text = await fetch(`/api/runs/${id}/raw/AGENTS.md`).then((response) => (response.ok ? response.text() : "")).catch(() => "");
    live.reset({ chars: text.length });
    view.drawnRun = id;
    const detail = await api(`/api/runs/${id}`);
    live.update(detail);
    showRunStatus(isLive ? null : detail.summary);
  }
}

$("#stop").addEventListener("click", async () => {
  $("#run-status").textContent = "중단하는 중입니다…";
  await api("/api/stop", { method: "POST", body: {} }).catch((error) => alert(error.message));
});

function startPolling() {
  clearInterval(view.timer);
  view.timer = setInterval(poll, POLL_MS);
}

let polling = false;
async function poll() {
  if (!view.running || polling) return;
  polling = true;
  const id = view.running;
  try {
    const watching = view.route.page === "run" && view.drawnRun === id;
    const detail = await api(`/api/runs/${id}?after=${watching ? live.stepCount() : 1000000}`);
    if (detail.elapsed != null) view.clock = { at: Date.now(), elapsed: detail.elapsed };
    if (watching) live.update(detail);
    if (!detail.running) await finish(id, detail);
  } catch (error) {
    $("#run-status").textContent = error.message;
  } finally {
    polling = false;
  }
}

/** 실행 화면 아래 줄의 글. summary가 없으면 아직 실행 중이다. */
function showRunStatus(summary) {
  const node = $("#run-status");
  node.classList.toggle("done", Boolean(summary));
  if (!summary) node.textContent = "Codex가 실행 중입니다.";
  else if (summary.status === "completed") node.textContent = `실행이 완료되었습니다. (${duration(summary.elapsed_seconds)})`;
  else node.textContent = `${summary.status_message} (${duration(summary.elapsed_seconds)})`;
}

async function finish(id, detail) {
  clearInterval(view.timer);
  view.running = null;
  await refreshRuns();
  renderTrail();
  const here = view.route.page === "run" && view.drawnRun === id;
  if (here) {
    $("#run-head .demo-notice")?.remove(); // 리플레이가 끝났으니 안내도 내린다
    $("#stop").hidden = true;
    $("#to-result").hidden = false;
    // 끝나도 저절로 넘어가지 않는다. 실행 화면을 더 살펴볼 수 있게 두고, 버튼을 눌러야 결과로 간다.
    showRunStatus(detail.summary);
  } else if (view.route.page !== "intro") render();
}

/** 실행 시계가 흐르는 빠르기. 데모 모드는 기록을 빨리 감아 보여 주므로 시계도 그만큼 빨리 흐른다. */
function clockSpeed() {
  return view.state?.demo?.speed || 1;
}

// 서버에 묻는 사이사이에도 시계는 흐르게 한다.
setInterval(() => {
  if (!view.running || !view.clock) return;
  renderBarStatus();
  if (view.route.page === "run" && view.drawnRun === view.running) live.tick(view.clock.elapsed + ((Date.now() - view.clock.at) / 1000) * clockSpeed());
}, 250);

// ---------------------------------------------------------------- 4. 결과

function nextActions(run) {
  const actions = [
    // 결과의 앞 페이지는 그 실행의 실행 화면이다.
    el("button", { class: "ghost", text: "이전 페이지", onclick: () => go(`#/${run.stage}/run/${run.id}`) }),
    el("span", { class: "grow" }),
  ];
  const keys = view.state.stages.map((stage) => stage.key);
  const next = stageInfo(keys[keys.indexOf(run.stage) + 1]);
  if (run.stage === "step3") actions.push(el("button", { class: "primary", text: "지침 다시 고치기", onclick: () => go("#/step3/prompt") }));
  if (next) {
    actions.push(
      el("button", {
        class: run.stage === "step3" ? "ghost" : "primary",
        text: "다음 단계",
        // 넘어가기 전에 이 방식의 질문과 해설을 보여 준다. 다음이 준비 중이면 그다음에 안내를 띄운다.
        onclick: () => showReview(stageInfo(run.stage), () => (next.ready || !next.notice ? go(`#/${next.key}/prompt`) : showNotice(next))),
      }),
    );
  }
  return actions;
}

async function renderResult(route) {
  const run = route.runId ? runOf(route.runId) : currentOf(route.stage);
  if (!run) return go(`#/${route.stage}/prompt`);
  if (run.id === view.running) return go(`#/${run.stage}/run/${run.id}`);
  sawRun(run.stage, run.id);
  view.hash = `#/${run.stage}/result/${run.id}`; // 주소에 실행이 없이 들어왔어도 어느 실행인지까지 기억한다
  const conditions = run.conditions || {};
  const setup = [conditions.model && `모델 ${conditions.model}`, conditions.reasoning_effort && `추론 강도 ${conditions.reasoning_effort}`].filter(Boolean).join(", ");
  head("#result-head", run.stage, "result", [el("p", { class: "does", text: setup })], "w-result one-line", run);
  results.render(view.runs, run.id);
  $("#result-actions").replaceChildren(...nextActions(run));
  await questions.settle(); // 실행 화면에서 방금 적은 답까지 결과에 나오게 한다
  const detail = await api(`/api/runs/${run.id}`);
  results.renderDetail(detail, run, view.state.documents.length);
}

// ---------------------------------------------------------------- 리더보드

async function renderBoard() {
  await refreshRuns(); // 방금 끝난 실행도 올릴 수 있게 내 실행 기록을 다시 받는다
  await board.show(view.runs);
}

$("#board-back").addEventListener("click", () => go(view.beforeBoard || "#/intro"));

// 상단 바 오른쪽의 "누적 예상 크레딧": 이 PC의 실습에서 모델을 부른 사용량을 모두 더해 크레딧으로 보인다.
// 끝난 실행과 끝내지 못한 실행, 지금 돌고 있는 실행을 서버가 더한다(runner/site_server.py의 usage).
// 실행이 도는 동안에도 오르므로 몇 초마다 다시 묻는다. 데모는 모델을 부르지 않아 보이지 않는다. 실습 2와 같다.
const CREDIT_POLL_MS = 5000;
async function refreshCredit() {
  const node = $("#bar-credit");
  if (!view.state || view.state.demo) return void (node.hidden = true);
  try {
    const { credits } = await api("/api/usage");
    if (credits === null || credits === undefined) return void (node.hidden = true);
    $("#bar-credit-value").textContent = credits.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    node.hidden = false;
  } catch {
    // 못 받았으면 앞의 값을 그대로 둔다.
  }
}
setInterval(refreshCredit, CREDIT_POLL_MS);

// ---------------------------------------------------------------- 시작

async function refreshRuns() {
  const data = await api("/api/runs");
  view.runs = labelRuns(data.runs, view.state.stages);
  return data;
}

async function init() {
  try {
    view.state = await api("/api/state");
  } catch (error) {
    document.body.replaceChildren(el("p", { style: { padding: "24px" }, text: error.message }));
    return;
  }
  live = createLive(view.state.documents);
  questions = createQuestions();
  prompt.setReference(await fetch("reference.html").then((response) => (response.ok ? response.text() : "")).catch(() => ""));
  const data = await refreshRuns();
  if (data.running) {
    view.running = data.running;
    view.clock = { at: Date.now(), elapsed: 0 };
    startPolling();
  }
  await render();
  refreshCredit();
}

init();
