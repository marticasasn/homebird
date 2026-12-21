import { get, post, bus } from "./api.js";
import { h, icon, clear, toast } from "./dom.js";
import { t, lang, onLang } from "./texts.js";
import { screens } from "./screens/index.js";
import { showEntry } from "./screens/entry.js";
import { showWelcome } from "./screens/welcome.js";
import * as caps from "./caps.js";

const root = document.getElementById("root");
const store = {
  get device() { try { return Number(localStorage.getItem("hb-device")) || null; } catch { return null; } },
  set device(id) { try { localStorage.setItem("hb-device", String(id)); } catch { /* ignore */ } },
};
let view = null, tabs = null, cleanup = null, banner = null, started = false, badgeTimer = 0;

export const ctx = {
  get device() { return store.device; },
  go(hash) { if (location.hash === hash) route(); else location.hash = hash; },
  rest: () => rest(),
  refresh: () => badges(),
  rerender: () => start(),
};

async function open(secret) {
  history.replaceState(null, "", location.pathname);
  try {
    store.device = (await post("open", { secret })).id;
    return true;
  } catch {
    return false;
  }
}

async function boot() {
  document.documentElement.lang = lang();
  let linkFailed = false;
  const hash = location.hash.slice(1);
  if (hash && !hash.startsWith("/") && location.hostname === "127.0.0.1") linkFailed = !(await open(hash));
  try {
    await get("devices");
  } catch (e) {
    if (e.status === 401) return entry(linkFailed ? "link" : "");
    return fatal();
  }
  await caps.load();
  if (!caps.chosen()) return showWelcome(root, () => { if (!location.hash.startsWith("#/")) location.hash = "#/today"; start(); });
  start();
}

const active = () => screens.filter(caps.on);
// A phone's bar holds five tabs. With more screens than that, the first four stay and the rest live under "More".
const MAX_TABS = 5;
const navigable = () => active().filter((s) => s.nav);
const rest = () => (navigable().length > MAX_TABS ? navigable().slice(MAX_TABS - 1) : []);

function entry(reason) {
  started = false;
  clearInterval(badgeTimer);
  cleanup?.(); cleanup = null;
  document.body.classList.remove("immersive");
  showEntry(root, { reason, onDone: async (id) => { store.device = id; location.hash = "#/today"; await caps.load(); if (caps.chosen()) start(); else showWelcome(root, start); } });
}

function fatal() {
  clear(root).append(h("div", { class: "entry" }, h("div", { class: "entry-card" },
    h("h1", { text: t("boot.fail.title") }), h("p", { text: t("boot.fail.text") }),
    h("button", { type: "button", class: "btn primary", text: t("err.retry"), onclick: () => location.reload() }))));
}

function start() {
  document.documentElement.lang = lang();
  started = true;
  view = h("main", { class: "view", id: "main", tabindex: "-1" });
  tabs = h("nav", { class: "tabs", "aria-label": t("nav.label") },
    h("div", { class: "brand" }, h("img", { src: "/logo.svg", alt: "", width: 36, height: 36 }), h("span", { text: "Homebird" })),
    navigable().map((s) => h("a", { class: rest().includes(s) ? "tab extra" : "tab", href: `#/${s.id}`, "data-id": s.id },
      icon(s.nav.icon, 22), h("span", { text: t(s.nav.label) }))),
    rest().length ? h("a", { class: "tab more", href: "#/more", "data-id": "more" }, icon("more", 22), h("span", { text: t("nav.more") })) : null);
  clear(root).append(h("div", { class: "shell" }, tabs, view));
  if (!location.hash.startsWith("#/")) history.replaceState(null, "", "#/today");
  route();
  badges();
  clearInterval(badgeTimer);
  badgeTimer = setInterval(() => { if (!document.hidden) badges(); }, 30000);
}

async function route() {
  if (!started) return;
  const [id, ...args] = location.hash.slice(2).split("?")[0].split("/");
  const screen = active().find((s) => s.id === id) || screens[0];
  cleanup?.(); cleanup = null;
  document.body.classList.toggle("immersive", Boolean(screen.immersive?.(args)));
  view.parentElement.classList.toggle("chat-shell", Boolean(screen.bleed));
  view.classList.toggle("bleed", Boolean(screen.bleed));
  view.classList.toggle("wide", Boolean(screen.wide));
  for (const tab of tabs.querySelectorAll(".tab")) {
    const here = tab.dataset.id === screen.id || (tab.classList.contains("more") && rest().includes(screen));
    if (here) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
  }
  clear(view);
  document.title = `${t(screen.nav?.label || screen.title)} · Homebird`;
  cleanup = (await screen.render(view, args, ctx)) || null;
  window.scrollTo(0, 0);
}

async function badges() {
  try {
    const [threads, approvals] = await Promise.all([get("threads"), get("approvals")]);
    const unread = threads.filter((x) => x.id !== 0).reduce((n, x) => n + (x.unread || 0), 0);
    const notes = (threads.find((x) => x.id === 0)?.unread || 0);
    mark("chat", unread);
    mark("today", approvals.length + notes);
  } catch { /* the offline banner already says it */ }
}

function mark(id, n) {
  const tab = tabs?.querySelector(`[data-id="${id}"]`);
  if (!tab) return;
  tab.querySelector(".dot")?.remove();
  if (n > 0) tab.append(h("b", { class: "dot", text: n > 9 ? "9+" : n, "aria-label": t("nav.pending", { n }) }));
}

bus.addEventListener("unauthorized", () => { if (started) entry("expired"); });
bus.addEventListener("offline", () => {
  if (banner) return;
  banner = h("div", { class: "banner", role: "status" }, icon("wifi", 18), h("span", { text: t("net.offline") }));
  document.body.prepend(banner);
});
bus.addEventListener("online", () => { banner?.remove(); banner = null; });
window.addEventListener("offline", () => bus.dispatchEvent(new Event("offline")));
window.addEventListener("online", () => bus.dispatchEvent(new Event("online")));
if (!navigator.onLine) bus.dispatchEvent(new Event("offline"));
window.addEventListener("hashchange", route);
onLang(() => { document.documentElement.lang = lang(); if (started) start(); });
boot();
