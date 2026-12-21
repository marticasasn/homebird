import { get, post, patch, del, stream, ApiError } from "../api.js";
import { h, clear, button, icon, iconButton, toast, skeleton, empty, copyText, announce } from "../dom.js";
import { t } from "../texts.js";
import { render as markdown } from "../md.js";
import { prepare } from "../image.js";
import { openSheet, confirmSheet } from "../sheets.js";
import { errorBox, codeFor } from "./errors.js";
import { clock } from "../format.js";
import * as caps from "../caps.js";
import { usageBox, engineName } from "../usage.js";

export const id = "chat";
export const nav = { icon: "chat", label: "nav.chat" };
export const title = "nav.chat";
export const bleed = true;
export const immersive = (args) => Boolean(args[0]);

export async function render(view, args, ctx) {
  const layout = h("div", { class: "chatlayout" });
  const list = h("section", { class: "threads", "aria-label": t("chat.list") });
  const convo = h("section", { class: "convo", "aria-label": t("chat.convo") });
  layout.append(list, convo);
  clear(view).append(layout);
  let clients = [];
  if (caps.studio()) try { clients = await get("studio/clients"); } catch { /* chat works without a client */ }
  const names = Object.fromEntries(clients.map((c) => [c.id, c.name]));
  let threads = [];
  try { threads = (await get("threads")).filter((x) => x.id !== 0); } catch { list.append(errorBox("offline_server")); }
  drawList(list, threads, names, args[0], ctx);
  if (args[0]) layout.dataset.open = "";
  const session = { stopped: false, handle: null };
  if (args[0] && !caps.hasEngine()) convo.append(head(t("chat.title")), noEngine(ctx));
  else if (args[0] === "new") newChat(convo, clients, ctx);
  else if (args[0]) await openChat(convo, Number(args[0]), threads, clients, ctx, session);
  else if (!matchMedia("(max-width: 899px)").matches) convo.append(empty(t("chat.pick.title"), t(caps.studio() ? "chat.pick.text" : "chat.pick.text_plain"),
    button(t("chat.new"), { kind: "primary", onclick: () => ctx.go("#/chat/new") }, "plus")));
  return () => { session.stopped = true; };
}

function noEngine(ctx) {
  return empty(t("chat.noengine.title"), t("chat.noengine.text"), button(t("chat.noengine.go"), { kind: "primary", onclick: () => ctx.go("#/settings") }));
}

function drawList(list, threads, names, current, ctx) {
  const nuevo = button(t("chat.new"), { kind: "primary", onclick: () => ctx.go("#/chat/new") }, "plus");
  list.replaceChildren(h("header", { class: "page-head" }, h("h1", { text: t("chat.title") }), nuevo),
    threads.length ? h("ul", { class: "list" }, threads.map((x) => h("li", {},
      h("a", { class: "item", href: `#/chat/${x.id}`, "aria-current": String(x.id) === current ? "true" : null },
        h("div", { class: "item-main" }, h("div", { class: "item-title", text: x.title }),
          h("div", { class: "item-sub", text: [names[x.client_id], clock(x.created)].filter(Boolean).join(" · ") })),
        x.unread ? h("span", { class: "unread", text: x.unread }) : null))))
      : (current ? null : h("p", { class: "muted", text: t("chat.none") })));
}

function head(title, back, tools = []) {
  return h("header", { class: "convo-head" },
    h("a", { class: "ibtn back", href: "#/chat", "aria-label": t("common.back") }, icon("back", 20)),
    h("h2", { text: title }), tools);
}

function newChat(convo, clients, ctx) {
  const plain = !caps.studio();
  const pick = plain ? null : h("select", { "aria-label": t("chat.client") }, h("option", { value: "", text: t("chat.no_client") }),
    clients.map((c) => h("option", { value: c.id, text: c.name })));
  const fixed = Number(new URLSearchParams(location.hash.split("?")[1] || "").get("client")) || "";
  if (pick) pick.value = String(fixed);
  const state = { id: null };
  const log = h("div", { class: "log", role: "log", "aria-live": "off" },
    empty(t("chat.empty.title"), t(plain ? "chat.empty.text_plain" : clients.length ? "chat.empty.text" : "chat.empty.text_noclient")));
  convo.append(head(t("chat.new")), log, composerFor(state, log, convo, { pick, clients, ctx }));
  if (plain) return;
  const line = h("div", { class: "client-line" }, h("label", { text: `${t("chat.client")}: ` }), pick);
  convo.insertBefore(line, log);
  convo.classList.add("with-client");
}

async function openChat(convo, tid, threads, clients, ctx, session) {
  const thread = threads.find((x) => x.id === tid);
  if (!thread) { convo.append(head(t("chat.gone")), empty(t("chat.gone"), t("chat.gone_text"))); return; }
  const log = h("div", { class: "log", role: "log" }, skeleton(3));
  const trash = iconButton("trash", t("chat.delete"), () => confirmSheet(t("chat.delete"), t("chat.delete_text"), t("chat.delete"),
    async () => { await del(`threads/${tid}`); ctx.go("#/chat"); }, "danger"));
  const state = { id: tid, client: thread.client_id, title: thread.title };
  const composer = composerFor(state, log, convo, { clients, ctx, session });
  convo.append(head(thread.title, true, trash), log, composer);
  let rows = [];
  try { rows = await get(`threads/${tid}/messages`); } catch (e) { clear(log).append(errorBox(codeFor(e))); return; }
  ctx.refresh();
  clear(log);
  if (!rows.length) log.append(empty(t("chat.empty.title"), t("chat.empty.text")));
  for (const row of rows) log.append(bubble(row.role, row.text, { image: row.image, interrupted: row.interrupted, state, clients, ctx }));
  log.scrollTop = log.scrollHeight;
  // A request parked for the quota survives a reload: the server says so, and the same choices come back.
  try { const q = await get(`threads/${tid}/queue`); if (q?.parked) composer.showQueue(q); } catch { /* an older server: nothing to restore */ }
}

function bubble(role, text, { image, interrupted, state, clients, ctx } = {}) {
  if (role === "user") {
    return h("div", { class: "msg user" }, image && !image.endsWith(".heic") ? h("img", { src: `/api/images/${image}`, alt: t("chat.photo_alt") }) : null,
      image && image.endsWith(".heic") ? h("p", { class: "hint", text: t("chat.heic_sent") }) : null, text);
  }
  const body = markdown(text);
  const el = h("div", { class: "msg assistant" }, body,
    interrupted ? h("p", { class: "interrupted", text: t("chat.interrupted") }) : null);
  el.append(h("div", { class: "msg-tools" },
    button(t("common.copy"), { onclick: () => copyText(text) }, "copy"),
    caps.studio() ? button(t("chat.make_post"), { onclick: () => makePost(text, state, clients, ctx) }, "spark") : null));
  return el;
}

// Turn an answer into a post idea: the client and the type are chosen here, the rest is edited in the calendar.
async function makePost(text, state, clients, ctx) {
  if (!clients.length) return openSheet(t("chat.make_post"), h("p", { text: t("chat.need_client") }),
    [button(t("clients.add"), { kind: "primary", onclick: () => ctx.go("#/clients/new") })]);
  const who = h("select", { "aria-label": t("chat.client") }, clients.map((c) => h("option", { value: c.id, text: c.name, selected: c.id === state?.client })));
  const kind = h("select", { "aria-label": t("posts.type") }, ["reel", "photo", "carousel", "story"].map((k) => h("option", { value: k, text: t(`type.${k}`) })));
  const ok = button(t("chat.make_post"), { kind: "primary", onclick: async () => {
    ok.disabled = true;
    try {
      const made = await post("studio/posts", { client_id: Number(who.value), type: kind.value, idea: text.slice(0, 1500) });
      close();
      ctx.go(`#/posts/${made.id}`);
    } catch { ok.disabled = false; toast(t("err.other.title")); }
  } });
  const close = openSheet(t("chat.make_post"), h("div", { class: "stack" }, h("p", { text: t("chat.make_post_text") }),
    h("div", { class: "field" }, h("label", { text: t("chat.client") }), who), h("div", { class: "field" }, h("label", { text: t("posts.type") }), kind)), [ok]);
}

function composerFor(state, log, convo, opts) {
  const input = h("textarea", { rows: 1, placeholder: t("chat.placeholder"), "aria-label": t("chat.placeholder"), enterKeyHint: "send", maxLength: 32000 });
  const file = h("input", { type: "file", accept: "image/*,.heic,.heif", class: "sr", tabindex: -1 });
  const preview = h("div", { class: "attach-preview", hidden: true });
  const send = h("button", { type: "button", class: "ibtn send", "aria-label": t("chat.send"), disabled: true }, icon("send", 20));
  const attach = iconButton("photo", t("chat.attach"), () => file.click());
  const box = h("div", { class: "composer-box" }, attach, input, send);
  const usage = usageBox({ compact: true });
  let image = null, running = false;
  const sync = () => { send.disabled = running ? false : !input.value.trim(); };
  const setRunning = (on) => {
    running = on;
    send.replaceChildren(icon(on ? "stop" : "send", 20));
    send.setAttribute("aria-label", t(on ? "chat.stop" : "chat.send"));
    sync();
  };
  const drop = () => { image = null; preview.hidden = true; preview.replaceChildren(); file.value = ""; };
  file.addEventListener("change", async () => {
    const f = file.files[0];
    if (!f) return;
    try {
      image = await prepare(f);
      preview.replaceChildren(h("img", { src: image.preview, alt: t("chat.photo_alt") }), h("span", { class: "grow muted", text: f.name }),
        iconButton("close", t("common.remove", { name: f.name }), drop));
      preview.hidden = false;
    } catch (e) { drop(); toast(t(e.message === "heic" ? "chat.heic_unsupported" : "chat.photo_failed")); }
  });
  input.addEventListener("input", sync);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(hover: hover)").matches) { e.preventDefault(); go(); } });
  send.addEventListener("click", () => { if (running) halt(); else go(); });
  const halt = () => post(`threads/${state.id}/stop`).catch(() => {});

  async function ensure() {
    if (state.id) return true;
    try {
      const pick = opts.pick?.value;
      const made = await post("threads", { title: t("chat.default_title"), client_id: pick ? Number(pick) : null });
      state.id = made.id; state.client = pick ? Number(pick) : null;
      history.replaceState(null, "", `#/chat/${made.id}`);
      opts.pick?.setAttribute("disabled", "");
      return true;
    } catch (e) { log.append(errorBox(codeFor(e))); return false; }
  }

  async function go() {
    const text = input.value.trim();
    if (!text || running) return;
    setRunning(true);
    if (!(await ensure())) return setRunning(false);
    log.querySelector(".empty")?.remove();
    const first = !state.title;
    log.append(bubble("user", text, { image: null }));
    const mine = log.lastChild;
    if (image) mine.prepend(h("img", { src: image.preview, alt: t("chat.photo_alt") }));
    const body = { text };
    if (image) body.image = image.base64;
    input.value = ""; drop();
    await turn(`threads/${state.id}/messages`, body, text, first);
  }

  // One request to the model and its stream. `retryText` is what "Try again" puts back in the box.
  async function turn(path, body, retryText, first = false) {
    setRunning(true);
    const live = h("div", { class: "msg assistant" }, h("p", { class: "thinking", text: t("chat.thinking") }));
    log.append(live);
    log.scrollTop = log.scrollHeight;
    let acc = "", failed = null, cut = false, queued = null;
    const paint = () => { live.replaceChildren(markdown(acc)); log.scrollTop = log.scrollHeight; };
    try {
      await stream(path, body, {
        delta: ({ text: piece }) => { acc += piece; paint(); },
        done: (d) => { cut = Boolean(d.interrupted); },
        queued: (q) => { queued = q; },
        quota: () => usage.reload(),
        error: (e) => { failed = e.code || "other"; },
      });
    } catch (e) {
      failed = e instanceof ApiError ? codeFor(e) : "other";
    }
    setRunning(false);
    live.remove();
    if (acc) log.append(bubble("assistant", acc, { interrupted: cut || (failed === "offline"), state, clients: opts.clients, ctx: opts.ctx }));
    usage.reload();
    if (queued) log.append(queuedCard(queued));
    else if (failed) log.append(errorBox(failed, { retry: acc ? null : () => { input.value = retryText; go(); } }));
    log.scrollTop = log.scrollHeight;
    if (!queued) usage.hush(false);
    if (!failed && !queued) announce(t("chat.answered"));
    if (first && acc) {
      state.title = retryText.slice(0, 60);
      patch(`threads/${state.id}`, { title: state.title }).then(() => convo.querySelector(".convo-head h2").replaceChildren(state.title)).catch(() => {});
    }
    opts.ctx.refresh();
  }

  // The request is parked on the server. Sending it through another engine is always an explicit tap, with the cost said.
  function queuedCard(q) {
    usage.hush(true);
    const card = h("div", { class: "notice", role: "status" },
      h("div", { class: "notice-head" }, icon("clock", 20), h("strong", { text: t("quota.queued.title") })),
      h("p", { text: t("quota.queued.text") }));
    const choices = Array.isArray(q.choices) ? q.choices.filter((n) => typeof n === "string") : [];
    if (choices.length) {
      card.append(h("p", { class: "hint", text: t("quota.queued.alt") }),
        h("div", { class: "row" }, choices.map((name) => button(t("quota.queued.use", { name: engineName(name) }), { onclick: () => {
          card.remove();
          usage.hush(false);
          turn(`threads/${state.id}/retry`, { provider: name }, "");
        } }))));
    }
    card.append(h("div", { class: "row" }, button(t("quota.cancel"), { onclick: async () => {
      try { await post(`threads/${state.id}/stop`); card.remove(); usage.hush(false); usage.reload(); toast(t("quota.cancelled")); } catch { toast(t("err.other.title")); }
    } })));
    return card;
  }
  const root = h("div", { class: "composer" }, usage, preview, box, file);
  root.showQueue = (q) => { log.append(queuedCard(q)); log.scrollTop = log.scrollHeight; };
  return root;
}
