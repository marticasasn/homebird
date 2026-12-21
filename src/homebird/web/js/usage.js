// Quota meter. Paints what GET /api/usage says and nothing more: no endpoint (404) or any error draws nothing,
// and a number is only shown when the server sent it. An estimate is always called an estimate.
import { get } from "./api.js";
import { h } from "./dom.js";
import { t, lang } from "./texts.js";

const LEVELS = new Set(["ok", "low", "out", "unknown"]);
const num = (v) => typeof v === "number" && Number.isFinite(v) && v >= 0;

// The server sends Unix seconds. Anything else (null, text, a negative number) means "no time known": say nothing.
function when(at) {
  if (!num(at) || at <= 0) return "";
  return new Date(at * 1000).toLocaleString(lang(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
}

// The engine's name as a person would say it ("My ChatGPT"), never the internal id.
export function engineName(id) {
  const key = `engine.${id}`;
  return t(key) === key ? t("engine.other") : t(key);
}

// Detail card (Settings). An estimate is never shown as an exact count: words and a rough bar in steps of 10 %.
export function paint(u) {
  const level = LEVELS.has(u?.level) ? u.level : "unknown";
  const est = u?.source === "estimate";
  const lines = [h("strong", { text: t(`usage.${level}`) })];
  if (num(u.used) && num(u.limit) && u.limit > 0) {
    const shown = Math.min(u.used, u.limit);
    const pct = Math.min(100, Math.round((shown / u.limit) * 100));
    if (!est) {
      const text = u.unit === "usd" ? t("usage.unit.usd", { used: shown, limit: u.limit }) : t("usage.count", { used: shown, limit: u.limit });
      lines.push(h("span", { class: "usage-count", text }));
    }
    lines.push(h("progress", { max: 100, value: est ? Math.round(pct / 10) * 10 : pct, "aria-label": t("usage.title") }));
  }
  if (est) lines.push(h("span", { class: "hint", text: t("usage.estimate") }));
  if (typeof u.provider === "string" && u.provider) lines.push(h("span", { class: "hint", text: t("usage.provider", { name: engineName(u.provider) }) }));
  if (when(u.resets_at)) lines.push(h("span", { class: "hint", text: t("usage.resets", { when: when(u.resets_at) }) }));
  if (when(u.retry_at) && u.retry_at !== u.resets_at) lines.push(h("span", { class: "hint", text: t("usage.retry", { when: when(u.retry_at) }) }));
  if (num(u.queued) && u.queued > 0) lines.push(h("span", { class: "hint", text: t("usage.queued", { n: u.queued }) }));
  return h("div", { class: "usage", "data-level": level, "data-estimate": est ? "1" : "0", role: "status" }, lines);
}

// One discreet line for the chat: nothing when the level is ok or unknown.
export function line(u) {
  const level = u?.level;
  if (level !== "low" && level !== "out") return null;
  const name = typeof u.provider === "string" && u.provider ? engineName(u.provider) : t("engine.other");
  return h("p", { class: "usage-line", "data-level": level, role: "status", text: t(`usage.line.${level}`, { name }) });
}

// Returns an element that fills itself in, or stays empty (and hidden) when there is nothing true to say.
// box.reload() asks again. { compact: true } is the chat line; box.hush(true) hides it while the "waiting" card says the same.
export function usageBox({ compact = false } = {}) {
  const box = h("div", { class: "usage-slot", hidden: true });
  let last = null, hushed = false;
  const draw = () => {
    const shown = compact ? line(last) : paint(last || {});
    const el = last && !hushed && shown ? (compact ? shown : h("section", { class: "card" }, h("h2", { text: t("usage.title") }), shown)) : null;
    box.replaceChildren(...(el ? [el] : []));
    box.hidden = !el;
  };
  box.reload = () => get("usage").then((u) => { last = u && typeof u === "object" ? u : null; draw(); }).catch(() => {});
  box.hush = (on) => { hushed = on; draw(); };
  box.reload();
  return box;
}
