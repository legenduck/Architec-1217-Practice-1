// 화면 조각들이 함께 쓰는 작은 도구.

export const $ = (selector, root = document) => root.querySelector(selector);

/** 요소를 만든다. 내용은 항상 글자로 넣는다(HTML로 해석하지 않는다). */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "style") Object.assign(node.style, value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** 화면 글의 강조 표시를 요소로 바꾼다: **굵게**, __밑줄__. 그 밖의 글자는 그대로 글자로 넣는다. */
export function rich(text) {
  const nodes = [];
  let last = 0;
  for (const match of String(text).matchAll(/\*\*([^*]+)\*\*|__([^_]+)__/g)) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    nodes.push(match[1] !== undefined ? el("strong", { text: match[1] }) : el("u", { text: match[2] }));
    last = match.index + match[0].length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

export const num = (value) => (value == null ? "–" : Number(value).toLocaleString("ko-KR"));

export function duration(seconds) {
  if (seconds == null) return "–";
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  return minutes ? `${minutes}분 ${total % 60}초` : `${total}초`;
}

export function percent(ratio) {
  const value = Math.round(ratio * 1000) / 10;
  return `${value > 0 ? "+" : ""}${value}%`;
}

/** 서버에 요청한다. 실패하면 서버가 준 이유를 담아 던진다. */
export async function api(path, { method = "GET", body } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new Error("실습 사이트 서버에 연결할 수 없습니다. 시작 창이 닫히지 않았는지 확인하세요.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `요청이 실패했습니다 (${response.status}).`);
  return data;
}

export const baseName = (path) => path.split("/").pop();
export const folderOf = (path) => (path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "");

// 계기판 지표의 설명. 지표 이름 옆 동그라미(i)에 마우스를 올리거나 키보드로 가면 보인다.
// 결과 화면과 실행 화면이 같은 이름의 지표에 같은 설명을 쓴다.
export const GAUGE_HELP = {
  "채점": "쿠폰을 적용한 요금이 맞는지(요금 검사), 원래 있던 기능이 그대로 동작하는지(기존 테스트)를 자동으로 검사한 결과입니다. Codex가 코드를 고치고 스스로 작업을 끝낸 실행만 채점합니다.",
  "경과 시간": "Codex가 작업을 시작해서 끝낼 때까지 걸린 시간입니다. 채점하는 시간은 들어가지 않습니다.",
  "모델 호출": "Codex가 모델을 부른 횟수입니다. Codex는 모델의 답에 따라 명령을 실행하고, 그 결과를 넣어 모델을 다시 부릅니다.",
  "총 입력 token": "모델을 부를 때마다 들어간 입력을 모두 더한 양입니다. 아래의 '새로운 입력'은 이 중 cache로 재사용하지 못한 부분입니다.",
  "총 출력 token": "모델이 쓴 양을 모두 더한 값입니다. 답, 명령, 코드 수정, 추론(reasoning)이 모두 들어 있습니다.",
  "예상 비용": "토큰 사용량을 실제 OpenAI 정책으로 환산해본 예상 비용입니다.",
  "평균 context token": "모델을 한 번 부를 때 들어간 입력의 평균입니다(총 입력 token ÷ 모델 호출). 모델이 한 번에 읽는 양을 보여 줍니다.",
  "cache hit": "입력 중 앞선 호출과 같아서 재사용한 비율입니다.",
  "읽은 문서": "작업 폴더의 문서 중 Codex가 명령으로 내용을 읽은 문서 수 / 전체 문서 수입니다.",
};

let helpCount = 0;

/** 계기판 한 칸의 이름 줄과 설명 상자. 설명이 없는 지표는 이름만 돌려준다. */
export function gaugeLabel(label) {
  const help = GAUGE_HELP[label];
  const name = el("span", { class: "name", text: label });
  if (!help) return [el("div", { class: "k" }, name), null];
  const id = `gauge-help-${++helpCount}`;
  const icon = el("span", { class: "help", tabindex: "0", role: "button", "aria-label": `${label} 설명`, "aria-describedby": id, text: "i" });
  return [el("div", { class: "k" }, name, icon), el("div", { class: "tip", id, role: "tooltip", text: help })];
}
