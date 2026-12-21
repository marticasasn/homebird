// Money in: drafts for a client, the tax data they need, and following up until they are paid.
import { get, post, patch, del } from "../api.js";
import { h, fill, button, icon, field, toast, skeleton, empty, copyText } from "../dom.js";
import { confirmSheet } from "../sheets.js";
import { t } from "../texts.js";
import * as caps from "../caps.js";
import { eur, toCents, fromCents } from "../money.js";
import { isoDay, addDays, parseDay, dayLabel } from "../format.js";
import { head, back, failed, notice } from "./invoices-shared.js";

const FILTERS = ["all", "draft", "waiting", "overdue", "paid"];
const group = (s) => (s === "issued_elsewhere" ? "waiting" : s);
const day = (s) => dayLabel(parseDay(s), { day: "numeric", month: "short", year: "numeric" });
const stateBadge = (i) => h("span", { class: "badge", "data-s": `i-${i.state}`,
  text: i.state === "overdue" ? t("inv.state.overdue", { n: i.days_late }) : t(`inv.state.${i.state}`) });
let filter = "all";

async function clientNames() {
  if (!caps.studio()) return {};
  try { return Object.fromEntries((await get("studio/clients")).map((c) => [c.id, c.name])); } catch { return {}; }
}

export async function incomeList(view, ctx, page) {
  let items, names;
  try { [{ items }, names] = await Promise.all([get("invoices/income"), clientNames()]); } catch { return failed(view); }
  const add = () => button(t("inv.income.new"), { kind: "primary", disabled: !caps.studio(), onclick: () => ctx.go("#/invoices/income/new") }, "plus");
  const body = h("div", { class: "stack" });
  const draw = () => {
    const shown = items.filter((i) => filter === "all" || group(i.state) === filter);
    fill(body,
      items.length ? h("div", { class: "seg scroll", role: "group", "aria-label": t("inv.filter") }, FILTERS.map((f) => h("button", { type: "button", "aria-pressed": String(f === filter),
        text: t(`inv.filter.${f}`), onclick: () => { filter = f; draw(); } }))) : null,
      shown.length ? h("ul", { class: "list card" }, shown.map((i) => h("li", {}, h("a", { class: "item", href: `#/invoices/income/${i.id}` },
        h("div", { class: "item-main" }, h("div", { class: "item-title", text: i.billing?.name || names[i.client_id] || `#${i.id}` }),
          h("div", { class: "item-sub", text: [i.number || t("inv.no_number"), day(i.date)].join(" · ") })),
        h("div", { class: "item-end" }, h("strong", { text: eur(i.total) }), stateBadge(i)), icon("next", 18)))))
        : empty(t(items.length ? "inv.filter.empty" : "inv.income.empty.title"), items.length ? "" : t(caps.studio() ? "inv.income.empty.text" : "inv.needs_studio"), items.length ? null : add()));
  };
  page(t("nav.invoices"), h("div", { class: "row" }, add()), caps.studio() ? null : h("p", { class: "hint", text: t("inv.needs_studio") }), body);
  draw();
}

function line(label, value, strong) {
  return h("div", { class: "kv" }, h("span", { text: label }), h(strong ? "strong" : "span", { text: value }));
}

export async function incomeView(view, iid, ctx) {
  let i;
  try { i = await get(`invoices/income/${iid}`); } catch { return ctx.go("#/invoices/income"); }
  const edit = async (body) => { try { await patch(`invoices/income/${iid}`, body); incomeView(view, iid, ctx); } catch { toast(t("inv.err.save")); } };
  const number = h("input", { type: "text", maxLength: 40, autocomplete: "off", placeholder: t("inv.number.hint") });
  const issued = i.state !== "draft";
  const actions = [];
  if (!issued) actions.push(button(t("inv.edit"), { onclick: () => ctx.go(`#/invoices/income/${iid}/edit`) }, "edit"));
  actions.push(h("a", { class: "btn", href: `/api/invoices/income/${iid}/print`, target: "_blank", rel: "noopener" }, icon("download", 18), h("span", { text: t("inv.print") })));
  if (issued) actions.push(button(t(i.paid ? "inv.unpay" : "inv.pay"), { kind: i.paid ? "" : "primary", onclick: () => edit({ paid: !i.paid }) }, "check"));
  if (issued && !i.paid) actions.push(button(t("inv.reminder"), { onclick: async () => { try { copyText((await get(`invoices/income/${iid}/reminder`)).text); } catch { toast(t("inv.err.save")); } } }, "copy"));
  const sheet = i.billing || {};
  fill(view, head(i.number || t("inv.income.draft"), stateBadge(i)), notice(),
    h("section", { class: "card stack" }, h("h2", { text: sheet.name || "" }), h("p", { class: "hint", text: [sheet.tax_id, sheet.address].filter(Boolean).join(" · ") }),
      h("p", { class: "hint", text: t("inv.dates", { date: day(i.date), due: day(i.due) }) }),
      h("ul", { class: "plain" }, i.lines.map((l) => h("li", { class: "kv" }, h("span", { text: l.vat_rate == null ? l.description : `${l.description} (${t("inv.vat", { n: l.vat_rate })})` }), h("span", { text: eur(l.amount) })))),
      line(t("inv.base"), eur(i.base)), line(i.lines.some((l) => l.vat_rate != null) ? t("inv.vat.mixed") : t("inv.vat", { n: i.vat_rate }), eur(i.vat)), i.irpf_rate ? line(t("inv.withheld", { n: i.irpf_rate }), `−${eur(i.withheld)}`) : null,
      line(t("inv.total"), eur(i.total), true)),
    h("div", { class: "row" }, actions),
    !issued ? h("section", { class: "card stack" }, h("h2", { text: t("inv.issued.title") }), h("p", { text: t("inv.issued.text") }),
      field(t("inv.number"), number), h("div", { class: "row" }, button(t("inv.issued.save"), { kind: "primary", onclick: () => { if (number.value.trim()) edit({ number: number.value.trim() }); else number.focus(); } }))) : null,
    h("div", { class: "row" }, back("#/invoices/income", t("nav.invoices")),
      !i.number ? button(t("inv.delete"), { kind: "danger", onclick: () => confirmSheet(t("inv.delete.title"), t("inv.delete.text"), t("inv.delete"), async () => { try { await del(`invoices/income/${iid}`); toast(t("inv.deleted")); ctx.go("#/invoices/income"); } catch { toast(t("inv.err.save")); } }, "danger") }, "trash") : null));
}

const LAST = "hb-vat";
const remembered = () => { try { return JSON.parse(localStorage.getItem(LAST)) || {}; } catch { return {}; } };

export async function incomeForm(view, iid, ctx) {
  if (!caps.studio()) return fill(view, head(t("inv.income.new")), empty(t("inv.needs_studio.title"), t("inv.needs_studio")));
  let clients, current = null;
  try { clients = await get("studio/clients"); if (iid) current = await get(`invoices/income/${iid}`); } catch { return failed(view); }
  if (!clients.length) return fill(view, head(t("inv.income.new")), empty(t("inv.no_clients.title"), t("inv.no_clients.text"), button(t("clients.add"), { kind: "primary", onclick: () => ctx.go("#/clients/new") })));
  const mem = remembered();
  const who = h("select", {}, clients.map((c) => h("option", { value: c.id, text: c.name, selected: c.id === current?.client_id })));
  const bill = { name: h("input", { type: "text", maxLength: 200, autocomplete: "off" }), tax_id: h("input", { type: "text", maxLength: 60, autocapitalize: "characters", autocomplete: "off" }), address: h("textarea", { rows: 2, maxLength: 400 }) };
  const date = h("input", { type: "date", value: current?.date || isoDay(new Date()), required: true });
  const due = h("input", { type: "date", value: current?.due || isoDay(addDays(new Date(), 30)), required: true });
  const vat = h("input", { type: "number", min: 0, max: 100, step: 1, inputMode: "numeric", value: current ? current.vat_rate : mem.vat ?? "", required: true });
  const irpf = h("input", { type: "number", min: 0, max: 100, step: 1, inputMode: "numeric", value: current ? current.irpf_rate : mem.irpf ?? 0, required: true });
  const rows = h("div", { class: "stack" });
  const lines = (current?.lines || [{ description: "", amount: null }]).map((l) => ({ description: l.description, amount: l.amount == null ? "" : fromCents(l.amount), vat: l.vat_rate == null ? "" : String(l.vat_rate) }));
  const drawLines = () => fill(rows, ...lines.map((l, n) => {
    const d = h("input", { type: "text", maxLength: 200, value: l.description, placeholder: t("inv.line.desc"), "aria-label": t("inv.line.desc"), autocomplete: "off" });
    const a = h("input", { type: "text", inputMode: "decimal", value: l.amount, placeholder: "0,00", "aria-label": t("inv.line.amount") });
    const v = h("input", { type: "number", min: 0, max: 100, step: 1, inputMode: "numeric", value: l.vat, placeholder: t("inv.vat_rate"), title: t("inv.vat.line"), "aria-label": t("inv.vat.line") });
    d.addEventListener("input", () => { l.description = d.value; }); a.addEventListener("input", () => { l.amount = a.value; }); v.addEventListener("input", () => { l.vat = v.value; });
    return h("div", { class: "line-row" }, d, a, v, lines.length > 1 ? h("button", { type: "button", class: "ibtn", "aria-label": t("inv.line.remove"), onclick: () => { lines.splice(n, 1); drawLines(); } }, icon("close", 18)) : null);
  }));
  const msg = h("p", { class: "hint bad", role: "alert" });
  const loadSheet = async () => {
    let b = { name: "", tax_id: "", address: "" };
    try { b = await get(`invoices/billing/${who.value}`); } catch { /* no sheet yet */ }
    bill.name.value = b.name || (clients.find((c) => c.id === Number(who.value))?.name ?? ""); bill.tax_id.value = b.tax_id || ""; bill.address.value = b.address || "";
  };
  who.addEventListener("change", loadSheet);
  const save = button(t("inv.save_draft"), { kind: "primary", type: "submit" });
  const form = h("form", { class: "stack" },
    h("section", { class: "card" }, field(t("inv.client"), who), h("h2", { text: t("inv.sheet") }), h("p", { class: "hint", text: t("inv.sheet.hint") }),
      field(t("inv.sheet.name"), bill.name), field(t("inv.sheet.tax_id"), bill.tax_id), field(t("inv.sheet.address"), bill.address)),
    h("section", { class: "card" }, h("h2", { text: t("inv.lines") }), rows, button(t("inv.line.add"), { onclick: () => { lines.push({ description: "", amount: "" }); drawLines(); } }, "plus"),
      h("div", { class: "row two" }, field(t("inv.vat_rate"), vat), field(t("inv.irpf_rate"), irpf)), h("p", { class: "hint", text: t("inv.rates.hint") }), h("p", { class: "hint", text: t("inv.vat.line.hint") })),
    h("section", { class: "card" }, h("div", { class: "row two" }, field(t("inv.date"), date), field(t("inv.due"), due))), msg, h("div", { class: "row" }, save));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const parsed = lines.map((l) => ({ description: l.description.trim(), amount: toCents(l.amount), ...(String(l.vat).trim() === "" ? {} : { vat_rate: Number(l.vat) }) }));
    if (parsed.some((l) => !l.description || l.amount == null) || !bill.name.value.trim() || !bill.tax_id.value.trim() || !bill.address.value.trim()) { msg.textContent = t("inv.err.fill"); return; }
    save.disabled = true; msg.textContent = "";
    try {
      await patch(`invoices/billing/${who.value}`, { name: bill.name.value.trim(), tax_id: bill.tax_id.value.trim(), address: bill.address.value.trim() });
      const body = { client_id: Number(who.value), lines: parsed, date: date.value, due: due.value, vat_rate: Number(vat.value), irpf_rate: Number(irpf.value) };
      const made = iid ? await patch(`invoices/income/${iid}`, body) : await post("invoices/income", body);
      try { localStorage.setItem(LAST, JSON.stringify({ vat: body.vat_rate, irpf: body.irpf_rate })); } catch { /* ignore */ }
      toast(t("inv.saved"));
      ctx.go(`#/invoices/income/${made.id ?? iid}`);
    } catch { save.disabled = false; msg.textContent = t("inv.err.save"); }
  });
  fill(view, head(iid ? t("inv.edit") : t("inv.income.new")), notice(), form);
  drawLines();
  loadSheet().then(() => { if (current) { const b = current.billing || {}; bill.name.value = b.name || bill.name.value; bill.tax_id.value = b.tax_id || bill.tax_id.value; bill.address.value = b.address || bill.address.value; } });
}
