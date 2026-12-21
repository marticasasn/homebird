import { get, post } from "../api.js";
import { h, clear, button, icon, skeleton } from "../dom.js";
import { t } from "../texts.js";
import { isoDay, addDays, mondayOf, parseDay, plannedDay, plannedTime, dayLabel, plain } from "../format.js";
import { approvalCard } from "../approvals.js";
import { errorBox } from "./errors.js";
import * as gpt from "../chatgpt.js";
import * as caps from "../caps.js";

export const id = "today";
export const nav = { icon: "today", label: "nav.today" };
export const title = "nav.today";

const safe = (p, fallback) => p.catch(() => fallback);

export async function render(view, args, ctx) {
  clear(view).append(h("header", { class: "page-head" }, h("div", { class: "page-title" }, h("h1", { text: t("today.title") }),
    h("p", { class: "page-sub", text: dayLabel(new Date()) }))), skeleton(4));
  const today = new Date();
  const studio = caps.studio();
  const [clients, posts, gapList, approvals, status, threads, notes] = await Promise.all([
    studio ? safe(get("studio/clients"), null) : [], studio ? safe(get("studio/posts"), []) : [],
    studio ? safe(post("studio/gaps", { days: 7 }), []) : [], safe(get("approvals"), []),
    caps.engine() === "chatgpt" ? safe(gpt.status(), { status: "authorized" }) : { status: "authorized" }, safe(get("threads"), []), safe(get("threads/0/messages"), [])]);
  if (clients === null) return clear(view).append(errorBox("offline_server", { retry: () => ctx.rerender() }));
  const state = { clients, posts, gaps: gapList, approvals, status, chats: threads.filter((x) => x.id !== 0), notes, ctx, studio };
  const page = h("div", { class: "stack" });
  const steps = guide(state);
  if (steps) page.append(steps);
  else page.append(mainAction(state));
  page.append(h("div", { class: "today-grid" }, studio ? agenda(state, today) : null, ...side(state)));
  view.querySelector(".skeleton")?.replaceWith(page);
}

function guide({ clients, posts, status, chats, ctx, studio }) {
  const connected = status.status === "authorized";
  const items = [];
  if (caps.engine() === "chatgpt") items.push({ done: connected, key: "chatgpt", action: gpt.onHost()
    ? button(t("guide.chatgpt.go"), { kind: "primary", onclick: () => ctx.go("#/settings") }) : h("p", { class: "hint", text: t("guide.chatgpt.host_only") }) });
  if (studio) items.push({ done: clients.length > 0, key: "client", action: button(t("guide.client.go"), { kind: "primary", onclick: () => ctx.go("#/clients/new") }) });
  if (caps.hasEngine()) items.push({ done: posts.length > 0 || chats.length > 0, key: studio ? "proposal" : "ask",
    action: button(t(studio ? "guide.proposal.go" : "guide.ask.go"), { kind: "primary", onclick: () => ctx.go("#/chat/new") }) });
  if (items.every((x) => x.done)) return null;
  const now = items.findIndex((x) => !x.done);
  return h("section", { class: "card" }, h("h2", { text: t("guide.title") }), h("p", { class: "muted", text: t("guide.text") }),
    h("ol", { class: "guide" }, items.map((x, i) => {
      const st = x.done ? "done" : i === now ? "now" : "todo";
      return h("li", { class: "guide-step", "data-state": st },
        h("span", { class: "guide-mark", "aria-hidden": "true" }, x.done ? icon("check", 16) : String(i + 1)),
        h("div", { class: "guide-body" }, h("strong", { text: t(`guide.${x.key}.title`) }),
          h("p", { text: t(`guide.${x.key}.text`) }), st === "now" ? x.action : null));
    })));
}

function mainAction({ approvals, gaps, posts, ctx }) {
  if (!caps.hasEngine() && !approvals.length) return noEngine(ctx);
  const todayIso = isoDay(new Date());
  const open = posts.find((p) => plannedDay(p.planned) === todayIso && (p.status === "idea" || p.status === "draft"));
  let title, text, label, run;
  if (approvals.length) {
    [title, text, label] = [approvals.length === 1 ? t("main.approvals.one") : t("main.approvals.title", { n: approvals.length }), t("main.approvals.text"), t("main.approvals.go")];
    run = () => document.getElementById("approvals")?.scrollIntoView({ behavior: "smooth", block: "start" });
  } else if (open) {
    [title, text, label] = [t("main.open.title"), plain(open.idea) || plain(open.hook) || t("posts.untitled"), t("main.open.go")];
    run = () => ctx.go(`#/posts/${open.id}`);
  } else if (gaps.length) {
    [title, text, label] = [t("main.gap.title", { name: gaps[0].name }), t("main.gap.text"), t("main.gap.go")];
    run = () => ctx.go(`#/chat/new?client=${gaps[0].id}`);
  } else {
    [title, text, label] = [t("main.free.title"), t("main.free.text"), t("main.free.go")];
    run = () => ctx.go("#/chat/new");
  }
  return h("section", { class: "mainaction" }, h("div", {}, h("h2", { text: title }), h("p", { text })), button(label, { onclick: run }, "next"));
}

function noEngine(ctx) {
  return h("section", { class: "mainaction" }, h("div", {}, h("h2", { text: t("main.noengine.title") }), h("p", { text: t("main.noengine.text") })),
    button(t("main.noengine.go"), { onclick: () => ctx.go("#/settings") }, "next"));
}

function agenda({ clients, posts, ctx }, today) {
  const names = Object.fromEntries(clients.map((c) => [c.id, c.name]));
  const start = mondayOf(today), end = addDays(start, 7);
  const week = posts.filter((p) => p.planned && parseDay(plannedDay(p.planned)) >= start && parseDay(plannedDay(p.planned)) < end)
    .sort((a, b) => a.planned.localeCompare(b.planned));
  const line = (p) => h("li", {}, h("a", { class: "item", href: `#/posts/${p.id}` },
    h("div", { class: "item-main" }, h("div", { class: "item-title", text: plain(p.idea) || plain(p.hook) || t("posts.untitled") }),
      h("div", { class: "item-sub", text: [names[p.client_id], parseDay(plannedDay(p.planned)).getTime() === parseDay(isoDay(today)).getTime() ? t("today.at", { time: plannedTime(p.planned) }) : dayLabel(parseDay(plannedDay(p.planned)), { weekday: "short", day: "numeric" })].filter(Boolean).join(" · ") })),
    h("span", { class: "badge", "data-s": p.status, text: t(`status.${p.status}`) })));
  const todays = week.filter((p) => plannedDay(p.planned) === isoDay(today));
  return h("section", { class: "card" }, h("div", { class: "section-head" }, h("h2", { text: t("today.agenda") }),
    h("a", { class: "btn quiet", href: "#/posts" }, h("span", { text: t("today.calendar") }))),
    todays.length ? h("ul", { class: "list" }, todays.map(line)) : h("p", { class: "muted", text: t("today.nothing") }),
    week.length > todays.length ? [h("h3", { class: "mt5", text: t("today.week") }),
      h("ul", { class: "list" }, week.filter((p) => !todays.includes(p)).map(line))] : null);
}

// Thread 0 holds both plain text and coded notices ({"code": ...}). Only text a person can read is shown.
export function noticeText(m) {
  const raw = String(m?.text ?? "").trim();
  if (!raw.startsWith("{")) return raw;
  let body;
  try { body = JSON.parse(raw); } catch { return raw; }
  const key = `notice.${body?.code}`;
  return body && typeof body.code === "string" && t(key) !== key ? t(key) : "";
}

function side({ gaps, approvals, notes, ctx }) {
  const out = [];
  if (approvals.length) out.push(h("section", { class: "card", id: "approvals" }, h("h2", { text: t("today.approvals") }),
    approvals.map((a) => approvalCard(a, () => ctx.rerender()))));
  if (gaps.length) out.push(h("section", { class: "card" }, h("h2", { text: t("today.gaps") }), h("p", { class: "muted", text: t("today.gaps_text") }),
    h("ul", { class: "list" }, gaps.map((c) => h("li", {}, h("a", { class: "item", href: `#/chat/new?client=${c.id}` },
      h("div", { class: "item-main" }, h("div", { class: "item-title", text: c.name }), h("div", { class: "item-sub", text: t("today.gap_cta") })), icon("next", 18)))))));
  const notices = notes.filter((m) => (!m.buttons || m.buttons === "null") && noticeText(m)).slice(-4).reverse();
  if (notices.length) out.push(h("section", { class: "card" }, h("h2", { text: t("today.notices") }),
    h("ul", { class: "list" }, notices.map((m) => h("li", { class: "item" }, icon("spark", 20), h("div", { class: "item-main" }, noticeText(m)))))));
  return out;
}
