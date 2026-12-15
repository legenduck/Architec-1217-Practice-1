// 문서를 보이는 모양 그대로 고친다. 커서를 두고 바로 쓰고, Enter로 다음 줄로 간다.
// 글자 입력은 브라우저의 편집 기능이 하고, 여기서는 마크다운 표시를 모양으로 바꾸는 일만 한다.
//   줄 앞에 "# "  제목    "- "  목록    "1. "  번호 목록    "``` "  코드
//   `코드`와 **굵게**는 닫는 순간 모양이 바뀐다.
// 고치는 동안 화면을 다시 그리지 않는다. 그래야 한글 입력과 되돌리기(Ctrl+Z)가 끊기지 않는다.

import { renderMarkdown } from "./markdown.js";
import { toMarkdown } from "./to-markdown.js";

const run = (command, value) => document.execCommand(command, false, value);
const caret = () => {
  const selection = getSelection();
  return selection.rangeCount && selection.isCollapsed ? selection.getRangeAt(0) : null;
};

/** 고칠 수 있는 문서를 만든다. 고칠 때마다 onChange(마크다운)를 부른다. */
export function createWriter(source, onChange) {
  const root = renderMarkdown(source);
  root.classList.add("editable");
  root.contentEditable = "true";
  root.spellcheck = false;
  root.setAttribute("role", "textbox");
  root.setAttribute("aria-multiline", "true");
  root.setAttribute("aria-label", "작업 지침");
  if (!root.children.length) root.append(emptyLine());

  /** 커서가 있는 줄(문단, 제목, 목록 항목, 코드) */
  const lineAt = (node) => (node.nodeType === 1 ? node : node.parentElement)?.closest("p, div:not(.md), h1, h2, h3, h4, h5, h6, li, pre, td, th");
  /** 줄의 처음부터 커서까지의 범위 */
  function before(range) {
    const line = lineAt(range.startContainer) || root;
    const part = document.createRange();
    part.setStart(line, 0);
    part.setEnd(range.startContainer, range.startOffset);
    return { line, part, text: part.toString().replace(/​/g, "") };
  }

  function select(range) {
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  // ---- 줄 앞의 표시: 빈칸을 치는 순간 제목이나 목록이 된다
  function shortcut() {
    const range = caret();
    if (!range) return false;
    const { line, part, text } = before(range);
    if (line.closest("li, pre, td, th")) return false;
    const heading = text.match(/^#{1,4}$/);
    const kind = heading ? `h${text.length}` : { "-": "ul", "*": "ul", "1.": "ol", "```": "pre" }[text];
    if (!kind || (/^H/.test(line.tagName) && !heading)) return false;
    select(part);
    run("delete");
    if (kind === "ul") run("insertUnorderedList");
    else if (kind === "ol") run("insertOrderedList");
    else run("formatBlock", kind);
    return true;
  }

  // ---- `코드`와 **굵게**: 닫는 표시를 치는 순간 모양이 된다
  function inlineMark() {
    const range = caret();
    if (!range || range.startContainer.nodeType !== 3 || range.startContainer.parentElement.closest("code, pre")) return;
    const node = range.startContainer;
    const typed = node.data.slice(0, range.startOffset);
    const match = typed.match(/`([^`]+)`$/) || typed.match(/\*\*([^*]+)\*\*$/);
    if (!match) return;
    const whole = document.createRange();
    whole.setStart(node, range.startOffset - match[0].length);
    whole.setEnd(node, range.startOffset);
    select(whole);
    const shape = document.createElement(match[0][0] === "`" ? "code" : "strong");
    shape.textContent = match[1];
    run("insertHTML", `${shape.outerHTML}​`); // 뒤의 보이지 않는 글자가 커서를 모양 밖에 둔다. 저장할 때는 빠진다.
  }

  function changed() {
    onChange(toMarkdown(root));
  }

  root.addEventListener("focus", () => run("defaultParagraphSeparator", "p"));

  root.addEventListener("keydown", (event) => {
    if (event.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
    const range = caret();
    const line = range && lineAt(range.startContainer);
    if (event.key === " " && shortcut()) event.preventDefault();
    else if (event.key === "Tab" && line?.closest("li")) {
      event.preventDefault();
      run(event.shiftKey ? "outdent" : "indent");
    } else if (event.key === "Enter" && line?.closest("pre")) {
      event.preventDefault();
      run("insertLineBreak");
    } else if (event.key === "Backspace" && line && !before(range).text) {
      // 제목이나 목록의 맨 앞에서 지우면 먼저 보통 문단이 된다.
      if (/^(H[1-6]|PRE)$/.test(line.tagName)) {
        event.preventDefault();
        run("formatBlock", "p");
      } else if (line.closest("li")) {
        event.preventDefault();
        run("outdent");
      }
    }
  });

  root.addEventListener("input", (event) => {
    if (!event.isComposing && (event.data === "`" || event.data === "*")) inlineMark();
    if (!root.children.length) root.replaceChildren(emptyLine()); // 모두 지웠을 때도 쓸 자리를 남긴다
    changed();
  });

  // 붙여 넣기: 글자만 가져온다. 여러 줄이거나 제목, 목록이면 마크다운으로 읽어 모양을 만든다.
  root.addEventListener("paste", (event) => {
    event.preventDefault();
    const text = event.clipboardData.getData("text/plain").replace(/\r\n?/g, "\n");
    const inCode = (getSelection().anchorNode?.parentElement || root).closest("pre");
    if (inCode || !/\n|^\s*(#{1,4} |[-*] |\d+[.)] )/.test(text.trim())) run("insertText", inCode ? text : text.trim());
    else run("insertHTML", renderMarkdown(text).innerHTML);
  });
  // 복사와 잘라내기: 고른 부분을 마크다운으로 담는다. 다른 곳에 옮겨 적거나, 다시 붙여 넣어도 모양이 남는다.
  const take = (event) => {
    const selection = getSelection();
    if (selection.isCollapsed || !event.clipboardData) return;
    const range = selection.getRangeAt(0);
    const box = document.createElement("div");
    box.append(range.cloneContents());
    const start = range.commonAncestorContainer;
    const list = (start.nodeType === 1 ? start : start.parentElement).closest("ul, ol");
    if (list && box.querySelector(":scope > li")) {
      const copy = document.createElement(list.tagName); // 목록의 일부만 골랐으면 항목만 남으므로 목록으로 다시 감싼다
      copy.append(...box.childNodes);
      box.append(copy);
    }
    event.preventDefault();
    const text = toMarkdown(box);
    event.clipboardData.setData("text/plain", text.trim().includes("\n") || box.querySelector("li, h1, h2, h3, h4") ? text : text.trimEnd());
    if (event.type === "cut") run("delete");
  };
  root.addEventListener("copy", take);
  root.addEventListener("cut", take);
  root.addEventListener("drop", (event) => event.preventDefault());

  // 글 아래의 빈 곳을 누르면 새 줄에서 이어 쓴다.
  root.addEventListener("mousedown", (event) => {
    const last = root.lastElementChild;
    if (event.target !== root || !last || event.clientY <= last.getBoundingClientRect().bottom) return;
    event.preventDefault();
    const line = last.tagName === "P" && !last.textContent.trim() ? last : root.appendChild(emptyLine());
    root.focus();
    const range = document.createRange();
    range.setStart(line, 0);
    select(range);
  });

  return root;
}

function emptyLine() {
  const line = document.createElement("p");
  line.append(document.createElement("br"));
  return line;
}
