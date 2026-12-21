// Invoices: money in (drafts), expenses with a receipt, and the quarter summary.
// Homebird prepares; the official invoice is issued by the person's own billing program.
import { get, post } from "../api.js";
import { h, clear, button, icon, field, toast, skeleton, empty } from "../dom.js";
import { t } from "../texts.js";
import * as caps from "../caps.js";
import { eur } from "../money.js";
import { approvalCard } from "../approvals.js";
import { head, notice, failed } from "./invoices-shared.js";
import { incomeList, incomeView, incomeForm } from "./invoices-income.js";
import { expenseList, expenseForm } from "./invoices-expenses.js";

export const id = "invoices";
export const needs = "invoices";
export const nav = { icon: "invoice", label: "nav.invoices" };
export const title = "nav.invoices";

function tabs(now, ctx) {
  return h("div", { class: "seg", role: "group", "aria-label": t("nav.invoices") }, ["income", "expenses", "quarter"].map((k) =>
    h("button", { type: "button", "aria-pressed": String(k === now), text: t(`inv.tab.${k}`), onclick: () => ctx.go(`#/invoices/${k}`) })));
}

export async function render(view, args, ctx) {
  clear(view).append(skeleton(4));
  const [area = "income", sub, extra] = args;
  const page = (title, ...body) => clear(view).append(head(title), notice(), tabs(area, ctx), ...body.filter(Boolean));
  if (area === "income" && sub === "new") return incomeForm(view, null, ctx);
  if (area === "income" && sub && extra === "edit") return incomeForm(view, Number(sub), ctx);
  if (area === "income" && sub) return incomeView(view, Number(sub), ctx);
  if (area === "expenses" && sub) return expenseForm(view, sub === "new" ? null : Number(sub), ctx);
  if (area === "expenses") return expenseList(view, ctx, page);
  if (area === "quarter") return quarter(view, ctx, page);
  return incomeList(view, ctx, page);
}

const now = new Date();
const state = { year: now.getFullYear(), quarter: Math.floor(now.getMonth() / 3) + 1 };

async function quarter(view, ctx, page) {
  const year = h("input", { type: "number", min: 2000, max: 2100, value: state.year, inputMode: "numeric" });
  const q = h("select", {}, [1, 2, 3, 4].map((n) => h("option", { value: n, text: t("inv.q", { n }), selected: n === state.quarter })));
  const out = h("div", { class: "stack" });
  const show = async () => {
    state.year = Number(year.value) || state.year; state.quarter = Number(q.value);
    clear(out).append(skeleton(2));
    let r;
    try { r = await post("invoices/quarter", { year: state.year, quarter: state.quarter }); } catch { return clear(out).append(empty(t("err.other.title"), t("err.other.text"))); }
    const row = (label, cents) => h("div", { class: "kv" }, h("span", { text: label }), h("strong", { text: eur(cents) }));
    const tt = r.totals || {};
    const slot = h("div", {});
    const exp = button(t("inv.export"), { kind: "primary", onclick: async () => {
      exp.disabled = true;
      try {
        const e = await post("invoices/export", { year: state.year, quarter: state.quarter });
        slot.replaceChildren(approvalCard({ id: e.id, payload_hash: e.hash, hash: e.hash, skill: e.skill, action: e.action, preview: e.preview }, () => { slot.replaceChildren(h("p", { class: "hint", text: t("inv.export.done") })); exp.disabled = false; }));
      } catch { toast(t("inv.export.fail")); exp.disabled = false; }
    } }, "download");
    clear(out).append(h("section", { class: "card stack" }, h("h2", { text: t("inv.q.title", { n: state.quarter, year: state.year }) }),
      row(t("inv.q.income"), tt.income), row(t("inv.q.vat_charged"), tt.vat_charged), row(t("inv.q.expenses"), tt.expenses), row(t("inv.q.vat_paid"), tt.vat_paid),
      row(t("inv.q.withheld"), tt.withheld), h("p", { class: "hint", text: t("inv.q.hint", { s: r.sales.length, c: r.costs.length }) })),
    h("section", { class: "card stack" }, h("h2", { text: t("inv.export.title") }), h("p", { text: t("inv.export.text") }), h("div", { class: "row" }, exp), slot));
  };
  page(t("nav.invoices"), h("section", { class: "card" }, h("div", { class: "row" }, field(t("inv.year"), year), field(t("inv.quarter"), q)), h("p", { class: "hint", text: t("inv.q.not_tax") }),
    h("div", { class: "row" }, button(t("inv.q.show"), { kind: "primary", onclick: show }))), out);
  show();
}

// Whether income drafts can be made at all: they need a client with a billing sheet, and clients come from the studio.
export const canIncome = () => caps.studio();
