// Basic Markdown painted as DOM nodes. Model text only ever reaches textContent/createTextNode.
const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(__[^_\n]+__)|(\*[^*\s][^*\n]*\*)|(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/;

function inline(parent, text) {
  while (text) {
    const m = INLINE.exec(text);
    if (!m) { parent.append(text); return; }
    if (m.index) parent.append(text.slice(0, m.index));
    const token = m[0];
    let node;
    if (m[1]) node = Object.assign(document.createElement("code"), { textContent: token.slice(1, -1) });
    else if (m[2] || m[3]) { node = document.createElement("strong"); inline(node, token.slice(2, -2)); }
    else if (m[4]) { node = document.createElement("em"); inline(node, token.slice(1, -1)); }
    else {
      const close = token.indexOf("](");
      node = document.createElement("a");
      node.href = token.slice(close + 2, -1);
      node.rel = "noopener noreferrer";
      node.target = "_blank";
      node.textContent = token.slice(1, close);
    }
    parent.append(node);
    text = text.slice(m.index + token.length);
  }
}

function el(tag, text) {
  const node = document.createElement(tag);
  if (text != null) inline(node, text);
  return node;
}

export function render(source) {
  const root = document.createElement("div");
  root.className = "md";
  const lines = String(source).replace(/\r\n?/g, "\n").split("\n");
  let para = [], list = null, code = null;
  const flush = () => {
    if (para.length) { root.append(el("p", para.join("\n"))); para = []; }
    list = null;
  };
  for (const line of lines) {
    if (code) {
      if (/^```/.test(line)) { root.append(code.node); code = null; }
      else code.text.push(line);
      if (!code) continue;
      code.node.firstChild.textContent = code.text.join("\n");
      continue;
    }
    if (/^```/.test(line)) {
      flush();
      const pre = document.createElement("pre");
      pre.append(document.createElement("code"));
      code = { node: pre, text: [] };
      continue;
    }
    let m;
    if ((m = /^(#{1,4})\s+(.*)$/.exec(line))) { flush(); root.append(el("h" + Math.min(6, m[1].length + 2), m[2])); continue; }
    if ((m = /^\s*([-*+]|\d+[.)])\s+(.*)$/.exec(line))) {
      const tag = /\d/.test(m[1]) ? "ol" : "ul";
      if (para.length) flush();
      if (!list || list.tagName.toLowerCase() !== tag) { list = document.createElement(tag); root.append(list); }
      list.append(el("li", m[2]));
      continue;
    }
    if (!line.trim()) { flush(); continue; }
    if (list) list = null;
    para.push(line);
  }
  if (code) root.append(code.node);
  flush();
  return root;
}
