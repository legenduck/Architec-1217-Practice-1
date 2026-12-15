// 화면에서 고친 문서를 마크다운으로 되돌린다. markdown.js의 반대 방향이다.
// 브라우저가 고치는 동안 만들어 내는 모양(div, 겹친 목록, 빈 문단, 글자 모양을 담은 span)도 받아들인다.

const BLOCKS = new Set(["P", "DIV", "H1", "H2", "H3", "H4", "H5", "H6", "UL", "OL", "LI", "PRE", "BLOCKQUOTE", "HR", "TABLE"]);
const isBlock = (node) => node.nodeType === 1 && BLOCKS.has(node.tagName);
const clean = (text) => text.replace(/​/g, "").replace(/ /g, " ");

/** 앞뒤의 빈칸은 표시 밖으로 뺀다: "**굵게 **" → "**굵게** " */
function wrap(text, mark) {
  const [, before, body, after] = text.match(/^(\s*)([\s\S]*?)(\s*)$/);
  return body ? `${before}${mark}${body}${mark}${after}` : text;
}

/** 한 줄 안의 글자. <br>은 줄바꿈이 된다. */
function inline(node) {
  let out = "";
  for (const child of node.childNodes) {
    if (child.nodeType === 3) out += clean(child.data);
    else if (child.nodeType !== 1 || isBlock(child)) continue;
    else if (child.tagName === "BR") out += "\n";
    else if (child.tagName === "CODE") out += wrap(clean(child.textContent), "`");
    else if (child.tagName === "STRONG" || child.tagName === "B") out += wrap(inline(child), "**");
    else if (child.tagName === "EM" || child.tagName === "I") out += wrap(inline(child), "*");
    else if (child.classList.contains("md-link")) out += `[${inline(child)}](${child.title})`;
    else out += inline(child);
  }
  return out;
}

const oneLine = (node) => inline(node).replace(/\s*\n\s*/g, " ").trim();

function listLines(list, indent = "") {
  const lines = [];
  let number = 0;
  for (const child of list.children) {
    // 들여 쓴 목록을 브라우저가 항목 안이 아니라 목록 바로 아래에 두기도 한다.
    if (child.tagName === "UL" || child.tagName === "OL") {
      lines.push(...listLines(child, `${indent}  `));
      continue;
    }
    number += 1;
    const mark = list.tagName === "OL" ? `${number}. ` : "- ";
    const own = [child, ...child.querySelectorAll(":scope > p, :scope > div")].map(oneLine).filter(Boolean).join(" ");
    const nested = [...child.children].filter((inner) => inner.tagName === "UL" || inner.tagName === "OL");
    if (own) lines.push(`${indent}${mark}${own}`);
    for (const inner of nested) lines.push(...listLines(inner, indent + " ".repeat(mark.length)));
  }
  return lines;
}

function tableLines(table) {
  const rows = [...table.rows].map((row) => `| ${[...row.cells].map((cell) => oneLine(cell).replace(/\|/g, "\\|")).join(" | ")} |`);
  if (rows.length) rows.splice(1, 0, `|${"---|".repeat(table.rows[0].cells.length)}`);
  return rows;
}

/** 블록마다 { heading, text } */
function collect(parent, out) {
  let loose = null; // 블록 안에 들지 않은 글자를 모아 문단으로 만든다
  const flush = () => {
    if (loose) {
      const text = inline(loose).trim();
      if (text) out.push({ text });
    }
    loose = null;
  };
  for (const node of parent.childNodes) {
    if (!isBlock(node)) {
      loose ??= document.createElement("p");
      loose.append(node.cloneNode(true));
      continue;
    }
    flush();
    const tag = node.tagName;
    if (/^H[1-6]$/.test(tag)) {
      const text = oneLine(node);
      if (text) out.push({ heading: true, text: `${"#".repeat(Number(tag[1]))} ${text}` });
    } else if (tag === "UL" || tag === "OL") {
      const lines = listLines(node);
      if (lines.length) out.push({ text: lines.join("\n") });
    } else if (tag === "PRE") out.push({ text: `\`\`\`\n${clean(inline(node.querySelector("code") || node)).replace(/\n+$/, "") || clean(node.textContent)}\n\`\`\`` });
    else if (tag === "HR") out.push({ text: "---" });
    else if (tag === "TABLE") out.push({ text: tableLines(node).join("\n") });
    else if (tag === "BLOCKQUOTE") {
      const inner = toMarkdown(node).trimEnd();
      if (inner) out.push({ text: inner.split("\n").map((line) => `> ${line}`.trimEnd()).join("\n") });
    } else if (node.classList.contains("md-note")) {
      const text = oneLine(node);
      if (text) out.push({ text: `<!-- ${text} -->` });
    } else collect(node, out); // 문단과 div: 글자는 문단으로, 안에 든 목록 등은 그것대로
  }
  flush();
}

export function toMarkdown(root) {
  const out = [];
  collect(root, out);
  // 제목 바로 아래 내용은 붙이고, 그 밖에는 한 줄을 띄운다.
  return out.map((block, index) => (index ? (out[index - 1].heading && !block.heading ? "\n" : "\n\n") : "") + block.text).join("") + (out.length ? "\n" : "");
}
