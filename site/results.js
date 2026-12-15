// 결과: 왼쪽에는 이번 실행의 지표와 그래프를, 오른쪽에는 지금까지의 실행을 견주는 지표와 그래프를 둔다.
// 비교 기준은 입력 token 총량이고, 채점을 통과한 실행끼리만 비교한다.

import { $, duration, el, gaugeLabel, num, percent } from "./util.js";

const STATUS_KO = { applied: "사용", unused: "반환", expired: "만료" };
const COLORS = ["#2f5fd0", "#c2410c", "#17794b", "#7c3aed", "#b45309", "#0e7490", "#be185d", "#4d7c0f"];
const RAW = [
  ["events.jsonl", "원본 로그"],
  ["codex-stderr.txt", "오류 출력"],
  ["AGENTS.md", "이 실행의 지침"],
  ["request.md", "Codex에게 시킨 일"],
];

export const passed = (run) => run.grade?.status === "passed";

/** 절감률의 기준: 과제, 모델, 추론 강도가 같고 채점을 통과한 첫 기본 방식 실행. 없으면 비교하지 않는다. */
export function baselineOf(run, runs) {
  const same = (other) =>
    other.task === run.task && ["model", "reasoning_effort"].every((name) => other.conditions?.[name] === run.conditions?.[name]);
  return runs.find((other) => other.stage === "step1" && passed(other) && other.tokens?.input_total && same(other));
}

/** 실행에 "기본 방식", "직접 설계 #2" 같은 이름을 붙인다. */
export function labelRuns(runs, stages) {
  const names = Object.fromEntries(stages.map((stage) => [stage.key, stage.name]));
  const seen = {};
  return runs.map((run) => {
    seen[run.stage] = (seen[run.stage] || 0) + 1;
    const repeated = runs.filter((other) => other.stage === run.stage).length > 1;
    return { ...run, name: names[run.stage] || run.stage, order: repeated ? `#${seen[run.stage]}` : "" };
  });
}

// ---- 그래프의 틀: 축 이름과 눈금 ----

/** 0부터 max를 덮는 깔끔한 눈금(1, 2, 2.5, 5의 배수, 정수만). 마지막 눈금이 축의 끝이다. */
function niceTicks(max, count = 4) {
  const rough = Math.max(1, max) / count;
  const unit = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * unit).find((n) => n >= rough && Number.isInteger(n)) || 1;
  const ticks = [0];
  while (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

/** 축 이름과 눈금이 있는 빈 그래프. x는 칸의 번호(0~maxX), y는 값(0~마지막 눈금)을 화면 위치로 바꾼다. */
function plot({ width, height, maxX, maxY, xName, yName, xOffset = 0 }) {
  const NS = "http://www.w3.org/2000/svg";
  const L = 78, R = 12, T = 26, B = 42;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("width", width);
  svg.setAttribute("height", height);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `${xName}에 따른 ${yName}`);
  const add = (name, attrs, text, parent = svg) => {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text != null) node.textContent = text;
    parent.append(node);
    return node;
  };
  const yTicks = niceTicks(maxY);
  const top = yTicks[yTicks.length - 1];
  const x = (value) => L + ((width - L - R) * value) / Math.max(1, maxX);
  const y = (value) => height - B - ((height - T - B) * value) / top;
  for (const tick of yTicks) {
    add("line", { x1: L, x2: width - R, y1: y(tick), y2: y(tick), class: tick ? "grid" : "axis" });
    add("text", { x: L - 8, y: y(tick) + 4, "text-anchor": "end" }, num(tick));
  }
  // x축 눈금: 1번째 호출과 그 뒤의 깔끔한 번호들
  const step = niceTicks(maxX, 5)[1];
  const xTicks = [1];
  for (let tick = step > 1 ? step : 2; tick <= maxX; tick += step) xTicks.push(tick);
  for (const tick of xTicks) {
    add("line", { x1: x(tick - xOffset), x2: x(tick - xOffset), y1: height - B, y2: height - B + 4, class: "axis" });
    add("text", { x: x(tick - xOffset), y: height - B + 17, "text-anchor": "middle" }, num(tick));
  }
  add("text", { x: 0, y: 13, class: "axis-name" }, yName);
  add("text", { x: L + (width - L - R) / 2, y: height - 5, "text-anchor": "middle", class: "axis-name" }, xName);
  return { svg, add, x, y };
}

// 최종 context를 채우고 있던 것. 색은 실행 화면의 "context에 들어온 것"과 같다.
// guess: 명령 결과 전체의 token은 기록에서 나오지만, 그것을 종류별로 나눈 값은 출력 글자 수의 비율로 어림한 것이다.
const FINAL_CONTEXT = [
  { key: "base", label: "기본 입력", note: "Codex 기본 지침, 작업 지침, 요청", color: "var(--k-base)" },
  { key: "docs", label: "문서 읽기", color: "var(--k-docs)", guess: true },
  { key: "tests", label: "테스트 출력", color: "var(--k-tests)", guess: true },
  { key: "code", label: "코드 읽기", color: "var(--k-code)", guess: true },
  { key: "other", label: "그 밖의 명령", color: "var(--k-other)", guess: true },
  { key: "written", label: "Codex가 쓴 내용", color: "var(--k-written)" },
];

const GUESS_NOTE = "'약'이 붙은 값은 출력 글자 수로 추정한 token입니다.";

/** 조각의 token과 비율. 어림한 값은 "약"을 붙이고 자세한 자릿수를 버린다. */
function partText(part, value, total) {
  const share = (value / total) * 100;
  if (!part.guess) return { tokens: num(value), share: `${share.toFixed(1)}%` };
  const unit = value >= 1000 ? 100 : 10;
  return { tokens: `약 ${num(Math.max(unit, Math.round(value / unit) * unit))}`, share: share < 1 ? "1% 미만" : `${Math.round(share)}%` };
}

/** 도넛과 그 옆의 목록. 조각마다 이름, token, 비율을 적는다. */
function contextDonut(data) {
  const NS = "http://www.w3.org/2000/svg";
  const size = 190, middle = size / 2, radius = 76, thick = 28;
  const around = 2 * Math.PI * radius;
  const svg = document.createElementNS(NS, "svg");
  for (const [key, value] of Object.entries({ viewBox: `0 0 ${size} ${size}`, width: size, height: size, role: "img", "aria-label": "최종 context 구성" })) svg.setAttribute(key, value);
  const add = (name, attrs, text, parent = svg) => {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text != null) node.textContent = text;
    parent.append(node);
    return node;
  };
  const parts = FINAL_CONTEXT.map((part) => ({ ...part, value: data[part.key] || 0 })).filter((part) => part.value > 0)
    .map((part) => ({ ...part, text: partText(part, part.value, data.total) }));
  const gap = parts.length > 1 ? 2 : 0; // 조각 사이의 틈
  let start = 0;
  for (const part of parts) {
    const length = (part.value / data.total) * around;
    const arc = add("circle", {
      cx: middle, cy: middle, r: radius, fill: "none", "stroke-width": thick, class: "slice", style: `stroke: ${part.color}`,
      "stroke-dasharray": `${Math.max(0.5, length - gap)} ${around}`, "stroke-dashoffset": -start, transform: `rotate(-90 ${middle} ${middle})`,
    });
    add("title", {}, `${part.label}\n${part.text.tokens} token (${part.text.share})`, arc);
    start += length;
  }
  add("text", { x: middle, y: middle + 2, "text-anchor": "middle", class: "total" }, num(data.total));
  add("text", { x: middle, y: middle + 20, "text-anchor": "middle", class: "axis-name" }, "token");
  return el("div", { class: "donut" }, svg,
    el("ul", {}, parts.map((part) =>
      el("li", {}, el("i", { style: { background: part.color } }), el("span", { class: "name" }, part.label, part.note ? el("small", { text: part.note }) : null), el("b", { text: part.text.tokens }), el("span", { class: "share", text: part.text.share })))),
  );
}

export function createResults({ onSelect }) {
  const compare = $("#compare");
  const curve = $("#curve");
  const contexts = $("#contexts");
  const detail = $("#detail");
  const top = $("#result-top");

  // ---- 실행 비교 ----
  function badge(run) {
    if (run.status === "running") return el("span", { class: "badge wait", text: "실행 중" });
    const grade = run.grade;
    if (!grade) return el("span", { class: "badge wait", text: run.status_message || "채점 없음" });
    const checks = grade.checks || {};
    const count = checks.total ? ` ${checks.passed}/${checks.total}` : "";
    if (grade.status === "passed") return el("span", { class: "badge pass", text: `채점 통과${count}` });
    if (grade.status === "failed") return el("span", { class: "badge fail", text: `채점 실패${count}` });
    return el("span", { class: "badge wait", text: "채점 못 함" });
  }

  function renderCompare(runs, selectedId) {
    compare.replaceChildren();
    const card = el("div", { class: "card" }, el("h3", {}, "실행별 총 token 비교", el("small", { text: "입력은 입력끼리, 출력은 출력끼리 비교합니다." })));
    compare.append(card);
    if (!runs.length) {
      card.append(el("p", { class: "empty", text: "아직 실행한 것이 없습니다." }));
      return;
    }
    // 출력은 입력보다 훨씬 적어서 같은 기준으로 그리면 보이지 않는다. 그래서 막대의 기준을 따로 둔다.
    const most = { input: Math.max(1, ...runs.map((run) => run.tokens?.input_total || 0)), output: Math.max(1, ...runs.map((run) => run.tokens?.output || 0)) };
    card.append(
      el(
        "div",
        { class: "legend" },
        el("span", {}, el("i", { style: { background: "var(--new)" } }), "새로운 입력"),
        el("span", {}, el("i", { style: { background: "var(--cached)" } }), "cache 재사용 입력"),
        el("span", {}, el("i", { style: { background: "var(--k-written)" } }), "출력"),
        el("span", {}, el("i", { style: { background: "#8d96a3" } }), "채점을 통과하지 못한 실행"),
      ),
    );
    const bar = (name, value, parts, title) => [
      el("span", { class: "what", text: name }),
      el("span", { class: "track", title }, parts.map(([kind, amount, whole]) => el("i", { class: kind, style: { width: `${((amount || 0) / whole) * 100}%` } }))),
      el("b", { text: num(value) }),
    ];
    for (const run of runs) {
      const tokens = run.tokens || {};
      const total = tokens.input_total;
      const facts = [tokens.calls != null ? `모델 호출 ${num(tokens.calls)}회` : null, run.elapsed_seconds != null ? duration(run.elapsed_seconds) : null].filter(Boolean);
      const bars = el("div", { class: "bars" },
        bar("입력", total, [["new", tokens.new_input, most.input], ["cached", tokens.cached_input, most.input]], `새로운 입력 ${num(tokens.new_input)}\ncache 재사용 입력 ${num(tokens.cached_input)}`),
        bar("출력", tokens.output, [["out", tokens.output, most.output]], `출력 ${num(tokens.output)}`),
      );
      const base = baselineOf(run, runs);
      if (base && run.id !== base.id && passed(run) && total) {
        const ratio = total / base.tokens.input_total - 1;
        bars.append(el("span", { class: `delta ${ratio <= 0 ? "down" : "up"}`, text: `기본 방식 대비 입력 ${percent(ratio)}` }));
      }
      card.append(
        el("div", {
          class: `runrow${run.id === selectedId ? " on" : ""}${run.status !== "running" && !passed(run) ? " excluded" : ""}`,
          title: "이 실행의 결과 보기",
          onclick: () => onSelect(run.id),
        },
          el("div", { class: "label" }, `${run.name} ${run.order}`, facts.map((text) => el("small", { text })), badge(run)),
          bars),
      );
    }
  }

  // ---- 누적 입력 곡선: 실행들을 한 그래프에 겹친다 ----
  function renderCurve(runs) {
    curve.replaceChildren();
    const lines = runs
      .map((run, index) => ({ run, color: COLORS[index % COLORS.length], calls: run.tokens?.per_call || [] }))
      .filter((line) => line.calls.length > 1);
    if (!lines.length) return;
    const series = lines.map((line) => {
      let sum = 0;
      return { ...line, points: line.calls.map((call) => (sum += call.input || 0)) };
    });
    const maxX = Math.max(...series.map((line) => line.points.length));
    const maxY = Math.max(...series.map((line) => line.points[line.points.length - 1]));
    const { svg, add, x, y } = plot({ width: Math.max(320, (compare.clientWidth || 600) - 34), height: 250, maxX, maxY, xName: "모델 호출 횟수", yName: "총 입력 token" });
    for (const line of series) {
      const d = line.points.map((value, i) => `${i ? "L" : "M"}${x(i + 1).toFixed(1)},${y(value).toFixed(1)}`).join(" ");
      add("path", { d: `M${x(0)},${y(0)} ${d.replace(/^M/, "L")}`, fill: "none", stroke: line.color, "stroke-width": 2, opacity: passed(line.run) ? 1 : 0.45, "stroke-dasharray": passed(line.run) ? "" : "4 3" });
      add("circle", { cx: x(line.points.length), cy: y(line.points[line.points.length - 1]), r: 4, fill: line.color, stroke: "#fff", "stroke-width": 2 });
    }
    curve.append(
      el("div", { class: "card" }, el("h3", {}, "총 입력 token 추이", el("small", { text: "점선은 채점을 통과하지 못한 실행입니다." })),
        el("div", { class: "legend" }, series.map((line) => el("span", {}, el("i", { style: { background: line.color } }), `${line.run.name} ${line.run.order}`))),
        svg),
    );
  }

  // ---- 최종 context 구성 비교: 실행마다 막대 하나. 조각은 왼쪽 도넛과 같은 종류와 색이다 ----
  function renderContexts(runs) {
    contexts.replaceChildren();
    const rows = runs.filter((run) => run.final_context);
    if (!rows.length) return;
    const NS = "http://www.w3.org/2000/svg";
    const width = Math.max(320, (compare.clientWidth || 600) - 34);
    const L = 92, R = 66, T = 8, B = 42, rowHeight = 36, thick = 20;
    const height = T + rows.length * rowHeight + B;
    const ticks = niceTicks(Math.max(...rows.map((run) => run.final_context.total)));
    const x = (value) => L + ((width - L - R) * value) / ticks[ticks.length - 1];
    const svg = document.createElementNS(NS, "svg");
    for (const [key, value] of Object.entries({ viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": "실행별 최종 context 구성" })) svg.setAttribute(key, value);
    const add = (name, attrs, text, parent = svg) => {
      const node = document.createElementNS(NS, name);
      for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
      if (text != null) node.textContent = text;
      parent.append(node);
      return node;
    };
    for (const tick of ticks) {
      add("line", { x1: x(tick), x2: x(tick), y1: T, y2: height - B, class: tick ? "grid" : "axis" });
      add("text", { x: x(tick), y: height - B + 17, "text-anchor": "middle" }, num(tick));
    }
    add("text", { x: L + (width - L - R) / 2, y: height - 5, "text-anchor": "middle", class: "axis-name" }, "최종 context token");
    rows.forEach((run, index) => {
      const data = run.final_context;
      const top = T + index * rowHeight + (rowHeight - thick) / 2;
      const parts = FINAL_CONTEXT.filter((part) => data[part.key] > 0);
      const group = add("g", { opacity: passed(run) ? 1 : 0.4 });
      add("text", { x: L - 10, y: top + thick / 2 + 4, "text-anchor": "end", class: "row-name" }, `${run.name} ${run.order}`.trim());
      let sum = 0;
      parts.forEach((part, at) => {
        const left = x(sum);
        sum += data[part.key];
        const piece = add("rect", { x: left, y: top, width: Math.max(0.5, x(sum) - left - (at < parts.length - 1 ? 2 : 0)), height: thick, class: "slice", style: `fill: ${part.color}` }, null, group);
        const text = partText(part, data[part.key], data.total);
        add("title", {}, `${run.name} ${run.order}\n${part.label} ${text.tokens} token (${text.share})`, piece);
      });
      add("text", { x: x(data.total) + 6, y: top + thick / 2 + 4, class: "row-total" }, num(data.total));
    });
    contexts.append(
      el("div", { class: "card" }, el("h3", {}, "최종 context 구성 비교", rows.some((run) => !passed(run)) ? el("small", { text: "흐린 막대는 채점을 통과하지 못한 실행입니다." }) : null),
        el("div", { class: "legend" }, FINAL_CONTEXT.map((part) => el("span", {}, el("i", { style: { background: part.color } }), part.label))),
        svg),
    );
  }

  // ---- 고른 실행 ----
  function gauge(label, value, sub = "") {
    const [name, tip] = gaugeLabel(label);
    return el("div", { class: "gauge" }, name, el("div", { class: "v", text: value }), sub ? el("div", { class: "s", text: sub }) : null, tip);
  }

  function minutes(entry, exit) {
    const value = Math.ceil((new Date(exit) - new Date(entry)) / 60000);
    return Number.isFinite(value) ? `${num(value)}분` : "";
  }

  /** ["--vehicle-type", "compact", "--member"] → ["차종 compact", "멤버십 회원"] */
  function optionTexts(options = []) {
    const texts = [];
    for (let i = 0; i < options.length; i += 1) {
      if (options[i] === "--member") texts.push("멤버십 회원");
      else if (options[i] === "--vehicle-type") texts.push(`차종 ${options[++i]}`);
      else if (options[i] === "--reduction") texts.push(`감면 ${options[++i]}`);
      else texts.push(options[i]);
    }
    return texts;
  }

  function expectedText(check) {
    const expected = check.expected || {};
    if (expected.error) return `오류 ${expected.error}`;
    const status = expected.status ? `쿠폰 ${STATUS_KO[expected.status] || expected.status}` : "쿠폰 없음";
    if (check.case?.format === "text") return `영수증에 쿠폰 코드와 "${STATUS_KO[expected.status] || expected.status}"`;
    return `${num(expected.total)}원, ${status}`;
  }

  function actualText(check) {
    const actual = check.actual || {};
    if (actual.total == null) {
      // 요금이 나오지 않은 경우. 프로그램의 영어 오류를 그대로 보여 주지 않고 무슨 일인지 적는다.
      if (/unrecognized arguments: --coupon/.test(check.reason || "")) return "--coupon 옵션이 없어 계산하지 못함";
      if (check.expected?.error) return "나와야 할 오류가 나오지 않음";
      return check.reason || `종료 코드 ${actual.exit_code}`;
    }
    const coupon = actual.coupon;
    let status = "쿠폰 항목 없음";
    if (coupon === null) status = "쿠폰 없음";
    else if (coupon && typeof coupon === "object") status = `쿠폰 ${STATUS_KO[coupon.status] || coupon.status}`;
    return `${num(actual.total)}원, ${status}`;
  }

  /** 주요 지표의 채점 칸. 기존 테스트와 요금 검사를 함께 보여 준다. */
  function gradeGauge(grade, reason) {
    const tests = grade?.existing_tests || {};
    const checks = grade?.checks || {};
    const state = { passed: ["통과", "pass"], failed: ["실패", "fail"] }[grade?.status] || [grade ? "채점 못 함" : "채점 안 함", ""];
    const parts = [];
    if (tests.total) parts.push(`기존 테스트 ${num(tests.total - (tests.failed_count || 0))}/${num(tests.total)}`);
    if (checks.total) parts.push(`요금 검사 ${checks.passed}/${checks.total}`);
    // 채점하지 않은 실행(중단, 시간 초과 등)은 그 사유를 적는다.
    const node = gauge("채점", state[0], parts.join(", ") || (grade ? "" : reason));
    node.classList.add("grade");
    if (state[1]) node.classList.add(state[1]);
    return node;
  }

  /** 채점에서 틀린 것. 통과한 실행에는 보여 줄 것이 없으므로 null이다. */
  function gradeBlock(grade) {
    if (!grade || grade.status === "passed") return null;
    const block = el("div", { class: "card" }, el("h3", { text: "채점에서 틀린 것" }));
    if (grade.status === "error") {
      block.append(el("p", { class: "empty", text: `채점하지 못했습니다: ${grade.message}` }));
      return block;
    }
    const tests = grade.existing_tests || {};
    const checks = grade.checks || {};
    if (tests.failed?.length) {
      const table = el("table", {}, el("tr", {}, el("th", { text: "깨진 기존 테스트" }), el("th", { text: "이유" })));
      for (const failure of tests.failed.slice(0, 20)) table.append(el("tr", {}, el("td", { class: "mono", text: failure.name }), el("td", { text: failure.reason })));
      block.append(table);
    } else if (tests.message) block.append(el("details", { class: "fold" }, el("summary", { text: "기존 테스트를 실행하지 못한 이유" }), el("pre", { text: tests.message })));
    if (checks.failed?.length) {
      const table = el("table", {}, el("tr", {}, el("th", { text: "틀린 요금 계산" }), el("th", { text: "계산시킨 것" }), el("th", { text: "맞는 답" }), el("th", { text: "나온 답" })));
      for (const check of checks.failed) {
        const c = check.case || {};
        const asked = [c.lot, minutes(c.entry, c.exit), c.coupon ? `쿠폰 ${c.coupon}` : "쿠폰 없음", ...optionTexts(c.options)]
          .filter(Boolean).join(", ");
        table.append(el("tr", {}, el("td", { text: check.label || check.name }), el("td", { class: "mono", text: asked }), el("td", { class: "mono", text: expectedText(check) }), el("td", { class: "mono bad", text: actualText(check) })));
      }
      block.append(table);
    }
    return block;
  }

  function renderDetail(data, run, documentsTotal) {
    detail.replaceChildren();
    top.replaceChildren();
    if (!data) return;
    const summary = data.summary;
    const tokens = summary.tokens || {};

    // ---- 위: 기본 정보와 주요 지표. 이름은 실행 화면의 계기판과 같다.
    const has = tokens.input_total != null;
    const calls = tokens.calls;
    if (summary.error) top.append(el("p", { class: "info", style: { color: "var(--fail)" }, text: summary.error }));
    top.append(
      el("div", { class: "gauges" },
        gradeGauge(summary.grade, summary.status_message),
        gauge("경과 시간", duration(summary.elapsed_seconds)),
        gauge("모델 호출", calls != null ? `${num(calls)}회` : "–"),
        gauge("총 입력 token", has ? num(tokens.input_total) : "–", has ? `새로운 입력 ${num(tokens.new_input)}` : ""),
        gauge("총 출력 token", tokens.output != null ? num(tokens.output) : "–"),
        // OpenAI API 표준 요금으로 계산한 값. 요금표와 계산은 runner/count_tokens.py의 estimated_cost에 있다.
        gauge("예상 비용", data.cost ? `$${data.cost.usd.toFixed(2)}` : "–",
          data.cost ? (data.cost.long_context_calls ? `272K 초과 호출 ${num(data.cost.long_context_calls)}회 포함` : "API 표준 요금 기준") : ""),
        gauge("평균 context token", has && calls ? num(Math.round(tokens.input_total / calls)) : "–", has && calls ? "호출 한 번의 입력" : ""),
        gauge("cache hit", has && tokens.input_total ? `${Math.round((tokens.cached_input / tokens.input_total) * 100)}%` : "–", has ? "입력 중 재사용한 비율" : ""),
        gauge("읽은 문서", `${(data.documents_read || []).length} / ${documentsTotal}`),
      ),
    );

    if (tokens.per_call?.length) {
      const list = tokens.per_call;
      const { svg, add, x, y } = plot({
        width: Math.max(320, (detail.clientWidth || 600) - 34), height: 230, maxX: list.length, maxY: Math.max(1, ...list.map((call) => call.input || 0)),
        xName: "모델 호출 횟수", yName: "입력 token", xOffset: 0.5, // 막대의 가운데에 번호를 둔다
      });
      const slot = x(1) - x(0);
      const bar = Math.min(24, Math.max(1, slot - 2));
      list.forEach((call, index) => {
        const left = x(index) + (slot - bar) / 2;
        const cached = call.cached_input || 0;
        const total = call.input || 0;
        const group = add("g", { class: "call" });
        // 마우스를 올리면 그 호출의 숫자가 나온다. 막대보다 넓은 투명한 칸이 마우스를 받는다.
        add("title", {}, `${index + 1}번째 호출\n입력 token ${num(total)}\n새로운 입력 ${num(total - cached)}\ncache 재사용 입력 ${num(cached)}`, group);
        add("rect", { x: x(index), y: y(total), width: slot, height: Math.max(0, y(0) - y(total)), fill: "transparent" }, null, group);
        add("rect", { x: left, y: y(cached), width: bar, height: Math.max(0, y(0) - y(cached)), fill: "var(--cached)" }, null, group);
        add("rect", { x: left, y: y(total), width: bar, height: Math.max(0, y(cached) - y(total)), fill: "var(--new)" }, null, group);
      });
      detail.append(
        el("div", { class: "card" }, el("h3", { text: "호출별 입력 token" }),
          el("div", { class: "legend" },
            el("span", {}, el("i", { style: { background: "var(--new)" } }), "새로운 입력"),
            el("span", {}, el("i", { style: { background: "var(--cached)" } }), "cache 재사용 입력")),
          svg),
      );
    }

    if (data.final_context) {
      detail.append(
        el("div", { class: "card" }, el("h3", {}, "최종 context 구성", el("small", { text: "마지막 모델 호출에 들어간 입력입니다." })), contextDonut(data.final_context), el("p", { class: "chart-note", text: GUESS_NOTE })),
      );
    }

    const wrong = gradeBlock(summary.grade);
    if (wrong) detail.append(wrong);

    const changes = summary.instructions?.changes;
    if (changes) {
      const block = el("div", { class: "card" }, el("h3", {}, "지침에서 고친 문장", el("small", { text: changes.compared_with === "start" ? "처음 지침과 비교" : "바로 앞 실행과 비교" })));
      if (changes.added.length || changes.removed.length) {
        block.append(el("ul", { class: "diff" }, changes.removed.map((line) => el("li", { class: "del", text: line })), changes.added.map((line) => el("li", { class: "add", text: line }))));
      } else block.append(el("p", { class: "empty", text: "고친 문장이 없습니다." }));
      const why = (data.answers?.change || "").trim();
      if (why) block.append(el("div", { class: "why" }, el("small", { text: "나의 답변" }), el("p", { text: why })));
      detail.append(block);
    }

    const tail = el("div", { class: "card" });
    if (summary.final_message) tail.append(el("details", { class: "fold" }, el("summary", { text: "Codex의 마지막 응답" }), el("pre", { text: summary.final_message })));
    tail.append(
      el("div", { class: "links" },
        el("a", { href: `#/${summary.stage}/run/${summary.id}`, text: "실행 화면 다시 보기" }),
        RAW.map(([file, text]) => el("a", { href: `/api/runs/${summary.id}/raw/${file}`, target: "_blank", rel: "noopener", text }))),
    );
    detail.append(tail);
  }

  return {
    render(runs, selectedId) {
      renderCompare(runs, selectedId);
      renderCurve(runs);
      renderContexts(runs);
    },
    renderDetail,
    clearDetail: () => {
      detail.replaceChildren();
      top.replaceChildren();
    },
  };
}
