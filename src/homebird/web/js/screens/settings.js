import { get, post, del } from "../api.js";
import { h, fill, button, icon, toast, skeleton, copyText } from "../dom.js";
import { t, setLang, stored, LANGS } from "../texts.js";
import { openSheet, confirmSheet } from "../sheets.js";
import { clock } from "../format.js";
import * as gpt from "../chatgpt.js";
import * as caps from "../caps.js";
import { usageBox } from "../usage.js";

export const id = "settings";
export const nav = { icon: "settings", label: "nav.settings" };
export const title = "nav.settings";

function seg(options, current, pick) {
  const box = h("div", { class: "seg", role: "group" });
  const draw = (now) => fill(box, ...options.map(([value, label]) =>
    h("button", { type: "button", "aria-pressed": String(value === now), text: label, onclick: () => { pick(value); draw(value); } })));
  draw(current);
  return box;
}

export async function render(view, args, ctx) {
  let alive = true;
  const chat = h("section", { class: "card" }, skeleton(2));
  const usage = usageBox();
  const phone = h("section", { class: "card" }, skeleton(2));
  const devs = h("section", { class: "card" }, skeleton(2));
  fill(view, h("header", { class: "page-head" }, h("h1", { text: t("settings.title") })),
    h("div", { class: "stack" }, use(ctx), engineCard(ctx), usage, chat, phone, devs, look()));
  if (caps.engine() === "chatgpt") drawChat(chat, () => alive); else chat.remove();
  const info = drawPhone(phone);
  drawDevices(devs, ctx, info);
  return () => { alive = false; };
}

// Modules the server reports. Switching one is a PATCH; the menu follows the answer.
function use(ctx) {
  const list = caps.names().filter((n) => ["studio", "video", "invoices"].includes(n));
  if (!list.length) return null;
  const rows = h("div", { class: "choices", role: "group", "aria-label": t("settings.use") });
  const card = h("section", { class: "card" }, h("h2", { text: t("settings.use") }), rows);
  list.forEach((n) => {
    const row = h("button", { type: "button", class: "choice", role: "checkbox", "aria-checked": String(caps.has(n)),
      onclick: async () => {
        row.disabled = true;
        try { await caps.setModule(n, !caps.has(n)); ctx.rerender(); } catch { row.disabled = false; toast(t("module.failed")); }
      } }, h("strong", { text: t(`module.${n}`) }),
      h("span", { text: t(`module.${n}.text`) }));
    rows.append(row);
  });
  return card;
}

// Which engine answers. The choice here shapes what the app shows; the engines themselves are set up on the computer
// running Homebird, and no key is ever typed in the browser.
function engineCard(ctx) {
  const now = caps.engine() || "none";
  const options = [...caps.engines(), "none"];
  const rows = h("div", { class: "choices", role: "radiogroup", "aria-label": t("settings.engine") }, options.map((e) =>
    h("button", { type: "button", class: "choice", role: "radio", "aria-checked": String(e === now),
      onclick: () => { if (e !== now) { caps.setEngine(e); ctx.rerender(); } } },
    h("strong", { text: t(`engine.${e}`) }), h("span", { text: t(`engine.${e}.text`) }))));
  return h("section", { class: "card" }, h("h2", { text: t("settings.engine") }), rows,
    h("p", { class: "muted", text: t(`engine.${now}.help`) }));
}

function look() {
  const theme = localStorage.getItem("hb-theme") || "auto";
  const setTheme = (v) => {
    document.body.classList.add("no-transitions");
    if (v === "auto") { localStorage.removeItem("hb-theme"); delete document.documentElement.dataset.theme; }
    else { localStorage.setItem("hb-theme", v); document.documentElement.dataset.theme = v; }
    requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.remove("no-transitions")));
  };
  return h("section", { class: "card" }, h("h2", { text: t("settings.look") }),
    h("div", { class: "field" }, h("label", { text: t("settings.language") }),
      seg([["auto", t("settings.auto")], ...LANGS.map((l) => [l, t(`lang.${l}`)])], stored() || "auto", (v) => setLang(v === "auto" ? null : v))),
    h("div", { class: "field" }, h("label", { text: t("settings.theme") }),
      seg([["auto", t("settings.auto")], ["light", t("settings.light")], ["dark", t("settings.dark")]], theme, setTheme)));
}

async function drawChat(box, alive) {
  const paint = (s) => {
    if (!alive()) return;
    const busy = s.state === "login" || s.state === "logout";
    const parts = [h("h2", { text: t("settings.chatgpt") })];
    let key = "settings.gpt.none";
    if (busy) key = s.state === "login" ? "settings.gpt.waiting" : "settings.gpt.leaving";
    else if (s.status === "authorized") key = "settings.gpt.ready";
    else if (s.status === "plan_not_eligible") key = "settings.gpt.disabled";
    parts.push(h("p", { text: t(key) }));
    if (s.state === "error") parts.push(h("p", { class: "hint", role: "alert", text: t("settings.gpt.error") }));
    if (!gpt.onHost()) parts.push(h("p", { class: "hint", text: t("settings.gpt.only_host") }));
    else if (!busy) parts.push(h("div", { class: "row" }, s.status === "login_needed"
      ? button(t("settings.gpt.connect"), { kind: "primary", onclick: () => act(gpt.login) })
      : [button(t("settings.gpt.reconnect"), { onclick: () => act(gpt.login) }),
         button(t("settings.gpt.disconnect"), { kind: "quiet", onclick: () => confirmSheet(t("settings.gpt.disconnect"),
           t("settings.gpt.disconnect_text"), t("settings.gpt.disconnect"), () => act(gpt.logout), "danger") })]));
    else parts.push(h("p", { class: "hint", text: t("settings.gpt.browser") }));
    fill(box, ...parts);
  };
  const act = async (fn) => {
    try { await fn(); } catch { toast(t("err.other.title")); }
    paint(await gpt.status());
    gpt.until(paint).then(paint);
  };
  try {
    const s = await gpt.status();
    paint(s);
    if (s.state === "login" || s.state === "logout") gpt.until(paint).then(paint);
  } catch { fill(box, h("p", { text: t("err.offline_server.text") })); }
}

async function drawPhone(box) {
  const info = await get("phone").catch(() => ({ state: "check" }));
  const command = '~/Library/Application\\ Support/Homebird/app/bin/homebird phone ';
  const value = info.origin || command + (info.state === "off" ? "on" : "status");
  fill(box, h("h2", { text: "iPhone" }),
    h("p", { text: t(`phone.${info.state}`) }),
    info.restart ? h("p", { class: "hint", text: t("phone.restart") }) : null,
    h("code", { class: "cmd", text: value }),
    button(t("common.copy"), { kind: "quiet", onclick: () => copyText(value) }, "copy"),
    h("p", { class: "muted", text: t("phone.steps") }));
  return info.origin;
}

async function drawDevices(box, ctx, info) {
  const load = async () => {
    let list = [];
    try { list = await get("devices"); } catch { return; }
    fill(box, h("h2", { text: t("settings.devices") }),
      h("ul", { class: "list" }, list.map((d) => h("li", { class: "item" },
        icon(/iPhone|iPad|Android/.test(d.name) ? "phone" : "laptop", 22),
        h("div", { class: "item-main" }, h("div", { class: "item-title", text: d.name + (d.id === ctx.device ? ` · ${t("settings.this")}` : "") }),
          h("div", { class: "item-sub", text: t("settings.until", { date: clock(d.expires) }) })),
        d.id === ctx.device ? null : button(t("settings.revoke"), { kind: "quiet", onclick: () => confirmSheet(
          t("settings.revoke_title", { name: d.name }), t("settings.revoke_text"), t("settings.revoke"),
          async () => { await del(`devices/${d.id}`); toast(t("settings.revoked")); load(); }, "danger") })))),
      button(t("settings.add_phone"), { kind: "primary", onclick: async () => addPhone(await info) }, "phone"));
  };
  load();
}

async function addPhone(origin) {
  let info;
  try { info = await post("pair/code"); } catch { return toast(t("err.other.title")); }
  const left = h("p", { class: "hint" });
  const body = h("div", { class: "pairbox" }, h("p", { text: t("settings.pair_text") }),
    h("div", { class: "code", text: `${info.code.slice(0, 5)} ${info.code.slice(5)}` }), left,
    h("p", { class: "hint", text: t("settings.pair_where", { where: origin || location.host }) }));
  const tick = () => {
    const s = Math.max(0, Math.round(info.expires - Date.now() / 1000));
    left.textContent = t("settings.pair_left", { m: Math.floor(s / 60), s: String(s % 60).padStart(2, "0") });
    if (!s) clearInterval(timer);
  };
  const timer = setInterval(tick, 1000);
  tick();
  const close = openSheet(t("settings.add_phone"), body, [
    button(t("common.copy"), { onclick: () => copyText(info.code) }, "copy"),
    button(t("common.done"), { kind: "primary", onclick: () => close() })]);
  document.querySelector("dialog.sheet").addEventListener("close", () => clearInterval(timer));
}
