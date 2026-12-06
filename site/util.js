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
