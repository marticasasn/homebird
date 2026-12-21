// Tiny DOM helpers. Text always goes in through textContent: nothing here ever parses HTML.
import { t } from "./texts.js";

const SVG = "http://www.w3.org/2000/svg";

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key in el && key !== "list" && key !== "form") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  add(el, kids);
  return el;
}

export function add(el, kids) {
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

export function clear(el) {
  el.replaceChildren();
  return el;
}

// Replaces what is inside; skips null and false, which append() would print as words.
export const fill = (el, ...kids) => { add(clear(el), kids); };

// Line icons, 24 px grid, 2 px stroke. Drawn for Homebird; no icon library.
const ICONS = {
  clock: "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z M12 7.5V12l3 2",
  today: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 2.5v2 M12 19.5v2 M4.6 4.6l1.4 1.4 M18 18l1.4 1.4 M2.5 12h2 M19.5 12h2 M4.6 19.4L6 18 M18 6l1.4-1.4",
  chat: "M20.5 11.5a8 8 0 0 1-11.7 7.1L3.5 20l1.4-4.9A8 8 0 1 1 20.5 11.5z",
  clients: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6 M16 4.6a3.5 3.5 0 0 1 0 6.8 M18 14.3c2.2.6 3.5 2.6 3.5 5.7",
  posts: "M6 4h12a3 3 0 0 1 3 3v11a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3z M3 10h18 M8 2.5v3 M16 2.5v3",
  settings: "M4 7h9 M17 7h3 M4 17h3 M11 17h9 M15 4.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5z M9 14.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5z",
  copy: "M10 9h9a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z M5 15V6a2 2 0 0 1 2-2h8",
  stop: "M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z",
  send: "M12 19V5 M5.5 11.5L12 5l6.5 6.5",
  photo: "M6 4h12a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3z M9 8.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z M21 16l-5-5-9 9",
  plus: "M12 5v14 M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7",
  back: "M15 5l-7 7 7 7",
  next: "M9 5l7 7-7 7",
  close: "M6 6l12 12 M18 6L6 18",
  spark: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z M18.5 16l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z",
  phone: "M8 2.5h8a2 2 0 0 1 2 2v15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2z M10.5 18.5h3",
  laptop: "M5 5h14a1 1 0 0 1 1 1v9H4V6a1 1 0 0 1 1-1z M2.5 19h19",
  trash: "M4 7h16 M9 7V4.5h6V7 M6.5 7l1 13h9l1-13",
  undo: "M9 14L4 9l5-5 M4 9h10a6 6 0 0 1 0 12h-3",
  alert: "M12 3.5l9.5 16.5h-19z M12 10v4.5 M12 17.5v.1",
  wifi: "M3 9.5a14 14 0 0 1 18 0 M6 13a9.5 9.5 0 0 1 12 0 M9.2 16.4a5 5 0 0 1 5.6 0 M12 19.5v.1 M3.5 3.5l17 17",
  download: "M12 4v11 M7 10.5l5 5 5-5 M4.5 20h15",
  edit: "M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z",
  list: "M8 6h12 M8 12h12 M8 18h12 M4 6v.1 M4 12v.1 M4 18v.1",
  week: "M4 5h16v14H4z M9.3 5v14 M14.7 5v14",
  video: "M4 6h10a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z M16 10.5l5.5-3v9l-5.5-3",
  invoice: "M6 3h12v18l-3-2-3 2-3-2-3 2z M9 8h6 M9 12h6",
  more: "M4 6.5h16 M4 12h16 M4 17.5h16",
  upload: "M12 16V5 M7 9.5l5-5 5 5 M4.5 20h15",
  dots: "M5 12v.1 M12 12v.1 M19 12v.1",
};

export function icon(name, size = 22) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", size);
  svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", ICONS[name]);
  if (name === "stop") path.setAttribute("class", "solid");
  svg.append(path);
  return svg;
}

export function button(label, props = {}, iconName) {
  const { kind = "", ...rest } = props;
  return h("button", { type: "button", ...rest, class: `btn ${kind} ${rest.class || ""}`.trim() },
    iconName && icon(iconName, 18), h("span", { text: label }));
}

export function iconButton(iconName, label, onclick, extra = "") {
  return h("button", { type: "button", class: `ibtn ${extra}`.trim(), "aria-label": label, title: label, onclick },
    icon(iconName, 20));
}

export function announce(text) {
  const live = document.getElementById("live");
  live.textContent = "";
  setTimeout(() => { live.textContent = text; }, 30);
}

export function toast(text, action) {
  const box = document.getElementById("toasts");
  const node = h("div", { class: "toast", role: "status" }, h("span", { text }));
  const remove = () => node.remove();
  if (action) node.append(h("button", { type: "button", class: "toast-action", text: action.label,
    onclick: () => { remove(); action.run(); } }));
  box.replaceChildren(node);
  setTimeout(remove, action ? 7000 : 3500);
  return remove;
}

export function skeleton(lines = 3) {
  return h("div", { class: "skeleton", "aria-busy": "true", "aria-label": t("common.loading") },
    Array.from({ length: lines }, (_, i) => h("div", { class: "sk-line", "data-n": i % 3 })));
}

export function empty(title, text, ...actions) {
  return h("div", { class: "empty" }, h("h3", { text: title }), text && h("p", { text }),
    actions.length ? h("div", { class: "row" }, actions) : null);
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = h("textarea", { value: text, readOnly: true, class: "sr" });
    document.body.append(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
  toast(t("common.copied"));
}

export function field(label, control, hint) {
  const id = "f" + Math.random().toString(36).slice(2, 8);
  control.id = id;
  return h("div", { class: "field" }, h("label", { for: id, text: label }), control,
    hint && h("p", { class: "hint", text: hint }));
}
