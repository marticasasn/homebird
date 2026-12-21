// Euro cents in, euro text out. The server only ever sees whole cents (docs/web-api-invoices.md).
import { lang } from "./texts.js";

export const eur = (cents) => new Intl.NumberFormat(lang(), { currency: "EUR", ["style"]: "currency" }).format((cents || 0) / 100);

// "12,50", "1.234,56", "1,234.56" and "12" all work. Returns null when it is not an amount.
export function toCents(text) {
  let s = String(text ?? "").replace(/[\s€]/g, "");
  if (!s) return null;
  const comma = s.lastIndexOf(","), dot = s.lastIndexOf(".");
  const decimal = Math.max(comma, dot);
  if (decimal >= 0 && s.length - decimal - 1 <= 2) s = s.slice(0, decimal).replace(/[.,]/g, "") + "." + s.slice(decimal + 1);
  else s = s.replace(/[.,]/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return null;
  return Math.round(Number(s) * 100);
}

export const fromCents = (cents) => (cents == null ? "" : (cents / 100).toFixed(2));

// Same rounding the server tolerates: half a cent up, per line.
export const vatOf = (base, rate) => Math.round((base * rate) / 100);
