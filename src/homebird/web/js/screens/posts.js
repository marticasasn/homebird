import * as caps from "../caps.js";
import { get, post, patch } from "../api.js";
import { h, fill, button, icon, iconButton, field, toast, skeleton, empty, copyText } from "../dom.js";
import { t } from "../texts.js";
import { isoDay, parseDay, mondayOf, addDays, plannedDay, plannedTime, plannedInput, dayLabel, daySpan, shortDay, clock, plain } from "../format.js";
import { openSheet } from "../sheets.js";
import { approvalCard } from "../approvals.js";
import { errorBox, codeFor } from "./errors.js";
import { chipInput } from "./clients.js";

export const needs = "studio";
export const id = "posts";
export const nav = { icon: "posts", label: "nav.posts" };
export const title = "nav.posts";
export const wide = true;

const TYPES = ["reel", "photo", "carousel", "story"];
const ORDER = ["idea", "draft", "ready", "client_ok", "published"];
const label = (p) => plain(p.idea) || plain(p.hook) || t("posts.untitled");

export async function render(view, args, ctx) {
  fill(view, skeleton(4));
  if (args[0] && args[0] !== "list") return editor(view, Number(args[0]), ctx);
  return overview(view, args[0] === "list" ? "list" : (localStorage.getItem("hb-posts") || "week"), ctx);
}

async function overview(view, mode, ctx) {
  let clients, posts;
  try { [clients, posts] = await Promise.all([get("studio/clients"), get("studio/posts")]); }
  catch (e) { return fill(view, errorBox(codeFor(e), { retry: () => ctx.rerender() })); }
  const names = Object.fromEntries(clients.map((c) => [c.id, c.name]));
  const day = new URLSearchParams(location.hash.split("?")[1] || "").get("day");
  const start = mondayOf(day ? parseDay(day) : new Date());
  const to = (d) => `#/posts${mode === "list" ? "/list" : ""}?day=${isoDay(d)}`;
  const setMode = (m) => { localStorage.setItem("hb-posts", m); ctx.go(m === "list" ? "#/posts/list" : "#/posts"); };
  const modes = h("div", { class: "seg", role: "group", "aria-label": t("posts.view") },
    h("button", { type: "button", "aria-pressed": String(mode === "week"), onclick: () => setMode("week") }, icon("week", 16), h("span", { text: t("posts.week") })),
    h("button", { type: "button", "aria-pressed": String(mode === "list"), onclick: () => setMode("list") }, icon("list", 16), h("span", { text: t("posts.list") })));
  const add = button(t("posts.new"), { kind: "primary", onclick: () => newPost(clients, ctx) }, "plus");
  fill(view, h("header", { class: "page-head" }, h("h1", { text: t("posts.title") }), add), h("div", { class: "row mb4" }, modes));
  if (!posts.length) return view.append(empty(t("posts.empty.title"), t("posts.empty.text"),
    button(t("posts.new"), { kind: "primary", onclick: () => newPost(clients, ctx) }, "plus")));
  view.append(mode === "week" ? weekView(posts, names, start, to) : listView(posts, names));
}

function chip(p, names) {
  return h("a", { class: "chip-post", href: `#/posts/${p.id}`, "data-s": p.status },
    h("b", { text: label(p) }), h("small", { text: [plannedTime(p.planned), names[p.client_id], t(`status.${p.status}`)].filter(Boolean).join(" · ") }));
}

function weekView(posts, names, start, to) {
  const today = isoDay(new Date());
  const end = addDays(start, 6);
  const nav = h("div", { class: "weeknav" },
    iconButton("back", t("posts.prev"), () => { location.hash = to(addDays(start, -7)); }),
    h("h2", { text: daySpan(start, end) }),
    button(t("posts.today"), { onclick: () => { location.hash = to(new Date()); } }),
    iconButton("next", t("posts.next"), () => { location.hash = to(addDays(start, 7)); }));
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const loose = posts.filter((p) => !p.planned && p.status !== "published");
  return h("div", {}, nav, h("div", { class: "week" }, days.map((d) => {
    const iso = isoDay(d);
    const mine = posts.filter((p) => plannedDay(p.planned) === iso);
    return h("section", { class: "day", "data-today": iso === today ? "" : null, "aria-label": dayLabel(d) },
      h("h3", {}, h("span", { text: shortDay(d) })), mine.length ? mine.map((p) => chip(p, names)) : h("p", { class: "none", text: t("posts.free_day") }));
  })), loose.length ? h("section", { class: "card mt5" }, h("h2", { text: t("posts.unplanned") }),
    loose.map((p) => chip(p, names))) : null);
}

function listView(posts, names) {
  const sorted = [...posts].sort((a, b) => (a.planned || "9").localeCompare(b.planned || "9") || a.id - b.id);
  return h("ul", { class: "list card" }, sorted.map((p) => h("li", {}, h("a", { class: "item", href: `#/posts/${p.id}` },
    h("div", { class: "item-main" }, h("div", { class: "item-title", text: label(p) }),
      h("div", { class: "item-sub", text: [names[p.client_id], t(`type.${p.type}`), p.planned ? `${dayLabel(parseDay(plannedDay(p.planned)), { weekday: "short", day: "numeric", month: "short" })} ${plannedTime(p.planned)}` : t("posts.no_date")].filter(Boolean).join(" · ") })),
    h("span", { class: "badge", "data-s": p.status, text: t(`status.${p.status}`) })))));
}

function newPost(clients, ctx) {
  if (!clients.length) return openSheet(t("posts.new"), h("p", { text: t("chat.need_client") }),
    [button(t("clients.add"), { kind: "primary", onclick: () => { ctx.go("#/clients/new"); } })]);
  const who = h("select", {}, clients.map((c) => h("option", { value: c.id, text: c.name })));
  const kind = h("select", {}, TYPES.map((k) => h("option", { value: k, text: t(`type.${k}`) })));
  const idea = h("textarea", { rows: 3, maxLength: 1500, placeholder: t("posts.idea_ph") });
  const ok = button(t("common.create"), { kind: "primary", onclick: async () => {
    ok.disabled = true;
    try { const made = await post("studio/posts", { client_id: Number(who.value), type: kind.value, idea: idea.value.trim() }); close(); ctx.go(`#/posts/${made.id}`); }
    catch { ok.disabled = false; toast(t("err.other.title")); }
  } });
  const close = openSheet(t("posts.new"), h("div", { class: "stack" }, field(t("chat.client"), who), field(t("posts.type"), kind), field(t("posts.idea"), idea)), [ok]);
}

// The editor: left the fields, right the status, the preview and the history.
async function editor(view, pid, ctx) {
  let p, client, history;
  try {
    p = await get(`studio/posts/${pid}`);
    [client, history] = await Promise.all([get(`studio/clients/${p.client_id}`), get(`studio/posts/${pid}/history`)]);
  } catch { return ctx.go("#/posts"); }
  const open = p.status === "idea" || p.status === "draft";
  let timer = 0, dirty = false;
  const saved = h("span", { class: "save-state", role: "status" });
  const input = (tag, value, props = {}) => h(tag, { value: value || "", disabled: !open, ...props });
  const f = {
    type: h("select", { disabled: !open }, TYPES.map((k) => h("option", { value: k, text: t(`type.${k}`), selected: k === p.type }))),
    idea: input("textarea", p.idea, { rows: 3, maxLength: 5000 }), hook: input("input", p.hook, { type: "text", maxLength: 500 }),
    script: input("textarea", p.script, { rows: 5, maxLength: 5000 }), caption: input("textarea", p.caption, { rows: 5, maxLength: 5000 }),
    planned: h("input", { type: "datetime-local", value: plannedInput(p.planned), disabled: !open }),
  };
  const tags = chipInput(t("posts.hashtags"), p.hashtags, null, () => changed());
  if (!open) tags.querySelector("input")?.setAttribute("disabled", "");
  const read = () => ({ type: f.type.value, idea: f.idea.value, hook: f.hook.value, script: f.script.value, caption: f.caption.value,
    hashtags: tags.values().map((x) => x.replace(/^#/, "")), planned: f.planned.value || null });
  async function save() {
    clearTimeout(timer);
    if (!dirty) return;
    dirty = false;
    saved.textContent = t("posts.saving");
    try { p = await patch(`studio/posts/${pid}`, read()); saved.textContent = t("posts.saved"); drawPreview(); }
    catch { dirty = true; saved.textContent = t("posts.not_saved"); }
  }
  function changed() { if (!open) return; dirty = true; saved.textContent = ""; clearTimeout(timer); timer = setTimeout(save, 900); drawPreview(); }
  for (const el of Object.values(f)) el.addEventListener("input", changed);
  f.type.addEventListener("change", changed);

  const assist = (task, target, source) => !caps.hasEngine() ? null : assistant(task, client, source, (v) => {
    const before = target.value;
    target.value = v; changed();
    toast(t("posts.applied"), { label: t("common.undo"), run: () => { target.value = before; changed(); } });
  });
  const preview = h("div", {});
  const media = (p.media || []).map((name, n) => {
    const src = `/api/studio/posts/${pid}/media/${n}`;
    if (/\.(jpe?g|png|webp)$/i.test(name)) return h("img", { class: "ig-file", src, alt: t("posts.media", { n: n + 1 }) });
    // #t makes iPhone show the first frame instead of a black box
    if (/\.(mp4|mov)$/i.test(name)) return h("video", { class: "ig-file", controls: true, playsInline: true, preload: "metadata", src: `${src}#t=0.1`, "aria-label": t("posts.media", { n: n + 1 }) });
    return null;
  }).filter(Boolean);
  function drawPreview() {
    const v = read();
    const caption = v.caption || "";
    const short = caption.length > 125;
    fill(preview, h("div", { class: "ig" },
      h("div", { class: "ig-head" }, h("span", { class: "avatar", text: (client.name || "?").slice(0, 1).toUpperCase() }), h("span", { text: client.handle || client.name })),
      media.length ? media : h("div", { class: "ig-media", "data-type": v.type, text: plain(v.idea, 120) || plain(v.hook, 120) || t("posts.preview_empty") }),
      h("div", { class: "ig-cap" }, h("b", { text: `${client.handle || client.name} ` }), short ? caption.slice(0, 125) : caption, short ? h("span", { class: "more", text: ` … ${t("posts.more")}` }) : null,
        v.hashtags.length ? h("div", { class: "ig-tags", text: v.hashtags.map((x) => `#${x}`).join(" ") }) : null),
      h("p", { class: "ig-note", text: t("posts.preview_note") })),
      button(t("posts.copy_caption"), { onclick: () => copyText([caption, v.hashtags.map((x) => `#${x}`).join(" ")].filter(Boolean).join("\n\n")) }, "copy"));
  }
  const left = h("div", { class: "card stack" }, h("div", { class: "section-head" }, h("h2", { text: t("posts.content") }), saved),
    open ? null : h("p", { class: "notice", text: t("posts.locked") }),
    field(t("posts.type"), f.type),
    field(t("posts.idea"), f.idea), open ? assist("ideas", f.idea, () => f.idea.value) : null,
    field(t("posts.hook"), f.hook, t("posts.hook_hint")), open ? assist("hooks", f.hook, () => f.idea.value) : null,
    h("div", { hidden: false, id: "script-field" }, field(t("posts.script"), f.script)),
    field(t("posts.caption"), f.caption), open ? assist("captions", f.caption, () => `${f.idea.value}\n${f.hook.value}`.trim()) : null,
    open ? assist("rewrite", f.caption, () => f.caption.value) : null,
    tags, field(t("posts.planned"), f.planned));
  const side = h("div", { class: "side stack" }, statusCard(p, history, ctx, save), h("div", { class: "card stack" }, h("h2", { text: t("posts.preview") }), preview));
  fill(view, h("header", { class: "page-head" },
    h("a", { class: "btn quiet", href: "#/posts" }, icon("back", 18), h("span", { text: t("nav.posts") })),
    h("h1", { text: label(p) })), h("div", { class: open ? "editor" : "editor closed" }, left, side));
  const toggleScript = () => { view.querySelector("#script-field").hidden = !["reel", "story"].includes(f.type.value); };
  f.type.addEventListener("change", toggleScript);
  toggleScript();
  drawPreview();
  return () => { clearTimeout(timer); if (dirty) { patch(`studio/posts/${pid}`, read()).catch(() => {}); } };
}

// A model helper: ask, get several texts, let her pick one. Nothing is written until she picks.
function assistant(task, client, source, apply) {
  const box = h("div", { class: "assist" });
  const ask = button(t(`assist.${task}`), { kind: "quiet", onclick: run }, "spark");
  const list = h("div", { class: "proposals", "aria-live": "polite" });
  box.append(ask, list);
  async function run() {
    ask.disabled = true;
    fill(list, h("p", { class: "thinking", text: t("chat.thinking") }));
    try {
      const r = await post("studio/model", { task, client_id: client.id, text: source() });
      if (r.error) return fill(list, errorBox(r.error, { retry: run }));
      fill(list, ...r.items.map((s) => h("div", { class: "proposal" }, h("p", { text: s }),
        h("div", { class: "row" }, button(t("assist.use"), { onclick: () => { apply(s); list.replaceChildren(); } }),
          button(t("assist.copy"), { kind: "quiet", onclick: () => copyText(s) }, "copy")))),
        button(t("assist.dismiss"), { kind: "quiet", onclick: () => list.replaceChildren() }));
    } catch (e) { fill(list, errorBox(codeFor(e), { retry: run })); } finally { ask.disabled = false; }
  }
  return box;
}

function statusCard(p, history, ctx, save) {
  const idx = ORDER.indexOf(p.status);
  const next = ORDER[idx + 1];
  const move = async (status, reason) => {
    await save();
    try { await post(`studio/posts/${p.id}/status`, { status, reason }); toast(t("posts.moved", { status: t(`status.${status}`) })); ctx.rerender(); }
    catch { toast(t("err.other.title")); }
  };
  const actions = [];
  if (next) actions.push(button(t(`posts.to.${next}`), { kind: "primary", onclick: () => move(next) }, "check"));
  if (p.status === "ready" || p.status === "client_ok") actions.push(button(t("posts.back_draft"), { kind: "quiet", onclick: () => goBack(move) }, "undo"));
  const exportBox = h("div", {});
  if (["ready", "client_ok", "published"].includes(p.status)) actions.push(button(t("posts.export"), { onclick: () => exportPost(p, exportBox, ctx) }, "download"));
  return h("div", { class: "card status-card" }, h("div", { class: "section-head" }, h("h2", { text: t("posts.status") }),
    h("span", { class: "badge", "data-s": p.status, text: t(`status.${p.status}`) })),
    h("p", { class: "muted", text: t(`posts.explain.${p.status}`) }), h("div", { class: "row" }, actions), exportBox,
    h("h3", { text: t("posts.history") }),
    h("ul", { class: "history" }, [...history].reverse().map((x) => h("li", { text: `${clock(x.changed)} · ${t(`status.${x.status}`)}${x.reason ? ` · ${x.reason}` : ""}` }))));
}

function goBack(move) {
  const reason = h("textarea", { rows: 3, maxLength: 1000, placeholder: t("posts.reason_ph") });
  const ok = button(t("posts.back_draft"), { kind: "primary", onclick: async () => {
    if (!reason.value.trim()) { reason.setAttribute("aria-invalid", "true"); return reason.focus(); }
    close(); await move("draft", reason.value.trim());
  } });
  const close = openSheet(t("posts.back_draft"), h("div", { class: "stack" }, h("p", { text: t("posts.reason_text") }), field(t("posts.reason"), reason)), [ok]);
}

async function exportPost(p, box, ctx) {
  fill(box, h("p", { class: "thinking", text: t("chat.thinking") }));
  try {
    const proposal = await post(`studio/posts/${p.id}/export`, {});
    const pending = (await get("approvals")).find((a) => a.id === proposal.id);
    fill(box, h("p", { class: "hint", text: t("posts.export_wait") }),
      pending ? approvalCard(pending, () => { fill(box, h("p", { class: "hint", text: t("posts.export_done") })); ctx.refresh(); }) : null);
  } catch { fill(box, errorBox("bad_input")); }
}
