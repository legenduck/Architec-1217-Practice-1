// 마크다운을 화면 요소로 바꾼다. 외부 라이브러리 없이, 지침과 요청문에 쓰이는 문법만 다룬다.
// 글자는 항상 글자로 넣으므로(HTML로 해석하지 않으므로) 지침에 무엇을 적어도 화면이 깨지지 않는다.
// 반대 방향(화면 → 마크다운)은 to-markdown.js에 있다. 여기에 문법을 더하면 그쪽에도 더해야 한다.

import { el } from "./util.js";

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\[[^\]\n]+\]\([^)\n]+\))|(\*[^*\s][^*\n]*\*)/g;

/** 한 줄 안의 `코드`, **굵게**, *기울임*, [링크](주소) */
function inline(text) {
  const nodes = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    if (match[1]) nodes.push(el("code", { text: token.slice(1, -1) }));
    else if (match[2]) nodes.push(el("strong", {}, inline(token.slice(2, -2))));
    else if (match[3]) {
      const [, label, target] = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      // 문서끼리의 링크는 이 화면에서 열 수 없으므로 어디를 가리키는지만 보여 준다.
      nodes.push(el("span", { class: "md-link", title: target }, inline(label)));
    } else nodes.push(el("em", {}, inline(token.slice(1, -1))));
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

const isBlank = (line) => !line.trim();
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const LIST = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const TABLE_DIVIDER = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const FENCE = /^\s*(```|~~~)/;

function cells(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function table(lines) {
  const head = cells(lines[0]);
  const node = el("table", {}, el("thead", {}, el("tr", {}, head.map((cell) => el("th", {}, inline(cell))))));
  const body = el("tbody");
  for (const line of lines.slice(2)) body.append(el("tr", {}, cells(line).map((cell) => el("td", {}, inline(cell)))));
  node.append(body);
  return el("div", { class: "md-table" }, node);
}

/** 들여쓰기에 따라 목록을 겹쳐 만든다. */
function list(items) {
  const top = []; // 가장 바깥 목록들
  const stack = []; // 지금 항목을 품고 있는 바깥 항목들 { indent, li, sub }
  let current = null;
  for (const item of items) {
    while (stack.length && item.indent <= stack[stack.length - 1].indent) stack.pop();
    const li = el("li", {}, inline(item.text));
    const tag = item.ordered ? "ol" : "ul";
    if (!stack.length) {
      if (!current || current.ordered !== item.ordered) {
        current = { ordered: item.ordered, node: el(tag) };
        top.push(current.node);
      }
      current.node.append(li);
    } else {
      const parent = stack[stack.length - 1];
      if (!parent.sub || parent.sub.ordered !== item.ordered) {
        parent.sub = { ordered: item.ordered, node: el(tag) };
        parent.li.append(parent.sub.node);
      }
      parent.sub.node.append(li);
    }
    stack.push({ indent: item.indent, li, sub: null });
  }
  return top;
}

const startsTable = (lines, i) => lines[i].includes("|") && i + 1 < lines.length && TABLE_DIVIDER.test(lines[i + 1]);

/** 문서를 위에서부터 읽으며 화면 요소를 만든다. */
function blocks(text) {
  const out = [];
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (isBlank(line)) {
      i += 1;
      continue;
    }
    // 코드 블록
    const fence = line.match(FENCE);
    if (fence) {
      const body = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i++]);
      i = Math.min(lines.length, i + 1);
      out.push(el("pre", {}, el("code", { text: body.join("\n") })));
      continue;
    }
    // <!-- 주석 -->: 출처 표시로 쓰이므로 작은 글씨로 보여 준다.
    if (line.trim().startsWith("<!--")) {
      const body = [];
      while (i < lines.length) {
        body.push(lines[i]);
        if (lines[i++].includes("-->")) break;
      }
      const note = body.join(" ").replace(/<!--|-->/g, "").trim();
      out.push(el("p", { class: "md-note", text: note || "(주석)" }));
      continue;
    }
    const heading = line.match(HEADING);
    if (heading) {
      i += 1;
      out.push(el(`h${heading[1].length}`, {}, inline(heading[2])));
      continue;
    }
    if (RULE.test(line)) {
      i += 1;
      out.push(el("hr"));
      continue;
    }
    if (startsTable(lines, i)) {
      const rows = [line, lines[i + 1]];
      i += 2;
      while (i < lines.length && lines[i].includes("|") && !isBlank(lines[i])) rows.push(lines[i++]);
      out.push(table(rows));
      continue;
    }
    // 인용
    if (line.trim().startsWith(">")) {
      const body = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) body.push(lines[i++].replace(/^\s*>\s?/, ""));
      out.push(el("blockquote", {}, blocks(body.join("\n"))));
      continue;
    }
    // 목록
    if (LIST.test(line)) {
      const items = [];
      while (i < lines.length) {
        const match = lines[i].match(LIST);
        if (match) {
          items.push({ indent: match[1].replace(/\t/g, "    ").length, ordered: /\d/.test(match[2]), text: match[3] });
        } else if (!isBlank(lines[i]) && /^\s+/.test(lines[i]) && items.length) {
          items[items.length - 1].text += " " + lines[i].trim(); // 항목이 다음 줄로 이어진 경우
        } else break;
        i += 1;
      }
      out.push(...list(items));
      continue;
    }
    // 문단: 줄바꿈은 그대로 줄바꿈으로 보여 준다.
    const body = [];
    while (
      i < lines.length && !isBlank(lines[i]) && !HEADING.test(lines[i]) && !LIST.test(lines[i]) && !FENCE.test(lines[i]) &&
      !RULE.test(lines[i]) && !lines[i].trim().startsWith(">") && !lines[i].trim().startsWith("<!--") && !startsTable(lines, i)
    ) body.push(lines[i++]);
    const paragraph = el("p");
    body.forEach((part, index) => {
      if (index) paragraph.append(el("br"));
      paragraph.append(...inline(part.trim()));
    });
    out.push(paragraph);
  }
  return out;
}

export function renderMarkdown(text) {
  return el("div", { class: "md" }, blocks(text));
}
