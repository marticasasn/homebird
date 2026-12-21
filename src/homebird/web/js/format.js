import { lang } from "./texts.js";

export const pad = (n) => String(n).padStart(2, "0");
export const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseDay = (s) => new Date(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10));
export const mondayOf = (d) => { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
export const addDays = (d, n) => { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); x.setDate(x.getDate() + n); return x; };

// `planned` arrives as local ISO time ("2030-01-02T10:00:00+01:00"): the wall clock is what she typed.
export const plannedDay = (p) => (p ? p.slice(0, 10) : null);
export const plannedTime = (p) => (p ? p.slice(11, 16) : "");
export const plannedInput = (p) => (p ? p.slice(0, 16) : "");

export function dayLabel(d, opts = { weekday: "long", day: "numeric", month: "long" }) {
  return new Intl.DateTimeFormat(lang(), opts).format(d);
}
export const daySpan = (a, b) => new Intl.DateTimeFormat(lang(), { day: "numeric", month: "short" }).formatRange(a, b);
export const shortDay = (d) => dayLabel(d, { weekday: "short", day: "numeric" });

export function clock(seconds) {
  return new Intl.DateTimeFormat(lang(), { dateStyle: "medium", timeStyle: "short" }).format(new Date(seconds * 1000));
}

export function untilDays(seconds) {
  return Math.max(0, Math.round((seconds * 1000 - Date.now()) / 86400000));
}

// One plain line for lists and previews: no Markdown marks, first non-empty line, cut at a word.
export function plain(text, max = 90) {
  const line = String(text || "").split("\n").map((x) => x.replace(/[*_`#>]+/g, "").replace(/^\s*[-\d.]+\s+/, "").trim()).find(Boolean) || "";
  if (line.length <= max) return line;
  return line.slice(0, max).replace(/\s+\S*$/, "") + "…";
}
