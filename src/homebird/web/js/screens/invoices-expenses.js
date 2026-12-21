// Expenses: a photo of the receipt, what was read from it (or typed), VAT by rate, and the receipt kept next to it.
import { get, post, patch, del } from "../api.js";
import { h, clear, button, icon, field, toast, empty } from "../dom.js";
import { confirmSheet } from "../sheets.js";
import { prepare } from "../image.js";
import { t } from "../texts.js";
import { eur, toCents, fromCents, vatOf } from "../money.js";
import { isoDay, parseDay, dayLabel } from "../format.js";
import { head, back, failed, notice } from "./invoices-shared.js";

const day = (s) => dayLabel(parseDay(s), { day: "numeric", month: "short", year: "numeric" });

export async function expenseList(view, ctx, page) {
  let items;
  try { ({ items } = await get("invoices/expenses")); } catch { return failed(view); }
  const add = () => button(t("inv.exp.new"), { kind: "primary", onclick: () => ctx.go("#/invoices/expenses/new") }, "photo");
  page(t("nav.invoices"), h("div", { class: "row" }, add()),
    items.length ? h("ul", { class: "list card" }, items.map((e) => h("li", {}, h("a", { class: "item", href: `#/invoices/expenses/${e.id}` },
      h("div", { class: "item-main" }, h("div", { class: "item-title", text: e.supplier }), h("div", { class: "item-sub", text: [day(e.date), e.category].filter(Boolean).join(" · ") })),
      h("strong", { text: eur(e.total) }), icon("next", 18)))))
      : empty(t("inv.exp.empty.title"), t("inv.exp.empty.text"), add()));
}

const toBase64 = (file) => new Promise((ok, no) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(",")[1] || "");
  r.onerror = no;
  r.readAsDataURL(file);
});

async function readReceipt(file) {
  if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) {
    if (file.size > 8 * 1048576) throw new Error("big");
    return { base64: await toBase64(file), pdf: true, name: file.name };
  }
  return prepare(file);
}

// The proposal from the server (or an empty one) as the shape the form edits.
function start(e) {
  const taxes = e?.taxes?.length ? e.taxes : e && e.base != null ? [{ base: e.base, rate: e.vat_rate ?? 0, vat: e.vat ?? 0 }] : [{ base: null, rate: null, vat: 0 }];
  return { supplier: e?.supplier || "", tax_id: e?.tax_id || "", date: e?.date || isoDay(new Date()), category: e?.category || "", paid_with: e?.paid_with || "",
    taxes: taxes.map((x) => ({ base: x.base == null ? "" : fromCents(x.base), rate: x.rate == null ? "" : String(x.rate), vat: x.vat })), withheld: e?.withheld ? fromCents(e.withheld) : "" };
}

export async function expenseForm(view, eid, ctx) {
  let saved = null;
  if (eid) { try { saved = await get(`invoices/expenses/${eid}`); } catch { return ctx.go("#/invoices/expenses"); } }
  const slot = h("div", { class: "stack" });
  clear(view).append(head(saved ? saved.supplier : t("inv.exp.new")), notice(), slot,
    h("div", { class: "row" }, back("#/invoices/expenses", t("nav.invoices"))));
  if (saved) return fields(slot, start(saved), { eid, saved }, ctx);
  chooser(slot, ctx);
}

function chooser(slot, ctx) {
  const input = h("input", { type: "file", accept: "image/*,application/pdf", class: "sr", id: "rfile" });
  slot.replaceChildren(h("section", { class: "card stack" }, h("h2", { text: t("inv.exp.photo") }), h("p", { text: t("inv.exp.photo.text") }),
    h("label", { class: "drop", for: "rfile" }, icon("photo", 28), h("strong", { text: t("inv.exp.choose") }), h("span", { text: t("inv.exp.choose.hint") })), input,
  ));
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    let r;
    try { r = await readReceipt(file); } catch (e) { return toast(t(e.message === "heic" ? "chat.heic_unsupported" : "inv.exp.unreadable")); }
    review(slot, r, ctx);
  });
}

// The photo is chosen. Reading it sends it to the engine the person set up, so it is a separate, explicit tap.
function review(slot, receipt, ctx) {
  const msg = h("p", { class: "hint", role: "status" });
  const read = button(t("inv.exp.read"), { kind: "primary", onclick: async () => {
    read.disabled = true; msg.textContent = t("inv.exp.reading");
    let r = null;
    try { r = await post("invoices/extract", { receipt: receipt.base64 }); } catch (e) { msg.textContent = t(e.status === 415 ? "inv.exp.read.no_images" : "inv.exp.read.fail"); }
    if (r?.proposal) return fields(slot, start(r.proposal), { eid: null, receipt, duplicates: r.duplicates || [] }, ctx, true);
    if (r) msg.textContent = t("inv.exp.read.fail");
    read.disabled = false;
  } }, "spark");
  slot.replaceChildren(h("section", { class: "card stack" }, receipt.pdf ? h("p", { class: "item-title", text: receipt.name }) : h("img", { class: "receipt", src: receipt.preview, alt: t("inv.exp.receipt") }),
    receipt.pdf ? null : h("p", { class: "hint", text: t("inv.exp.read.cost") }), msg,
    h("div", { class: "row" }, receipt.pdf ? null : read, button(t("inv.exp.manual"), { onclick: () => fields(slot, start(null), { eid: null, receipt }, ctx) }),
      button(t("inv.exp.other"), { kind: "quiet", onclick: () => chooser(slot, ctx) }))));
}

function fields(slot, init, o, ctx, fromRead) {
  const f = {
    supplier: h("input", { type: "text", maxLength: 200, value: init.supplier, autocomplete: "off", required: true }),
    tax_id: h("input", { type: "text", maxLength: 60, value: init.tax_id, autocapitalize: "characters", autocomplete: "off" }),
    date: h("input", { type: "date", value: init.date, required: true }),
    category: h("input", { type: "text", maxLength: 80, value: init.category, autocomplete: "off" }),
    paid_with: h("input", { type: "text", maxLength: 80, value: init.paid_with, autocomplete: "off" }),
    withheld: h("input", { type: "text", inputMode: "decimal", value: init.withheld, placeholder: "0,00" }),
  };
  const taxes = init.taxes;
  const rows = h("div", { class: "stack" });
  const total = h("strong", {});
  const sums = () => {
    let sum = 0;
    const out = taxes.map((x) => {
      const base = toCents(x.base), rate = x.rate === "" ? null : Number(x.rate);
      if (base == null || rate == null || !Number.isInteger(rate)) return null;
      const vat = x.edited ? x.vat : vatOf(base, rate);
      sum += base + vat;
      return { base, rate, vat };
    });
    return { lines: out, sum: sum - (toCents(f.withheld.value) || 0) };
  };
  const paintTotal = () => { const s = sums(); total.textContent = eur(s.sum); return s; };
  const drawTaxes = () => {
    rows.replaceChildren(...taxes.map((x, n) => {
      const base = h("input", { type: "text", inputMode: "decimal", value: x.base, placeholder: "0,00", "aria-label": t("inv.exp.base") });
      const rate = h("input", { type: "number", min: 0, max: 100, step: 1, inputMode: "numeric", value: x.rate, placeholder: "%", "aria-label": t("inv.vat_rate") });
      const vat = h("span", { class: "vat-out" });
      const paint = () => { const b = toCents(base.value), r = rate.value === "" ? null : Number(rate.value); vat.textContent = b != null && r != null ? eur(x.edited ? x.vat : vatOf(b, r)) : "—"; };
      base.addEventListener("input", () => { x.base = base.value; paint(); paintTotal(); });
      rate.addEventListener("input", () => { x.rate = rate.value; paint(); paintTotal(); });
      paint();
      return h("div", { class: "tax-row" }, h("label", { class: "tax-cell" }, h("span", { text: t("inv.exp.base") }), base), h("label", { class: "tax-cell" }, h("span", { text: t("inv.vat_rate") }), rate),
        h("div", { class: "tax-cell" }, h("span", { text: t("inv.exp.vat") }), vat),
        taxes.length > 1 ? h("button", { type: "button", class: "ibtn", "aria-label": t("inv.line.remove"), onclick: () => { taxes.splice(n, 1); drawTaxes(); paintTotal(); } }, icon("close", 18)) : null);
    }));
    paintTotal();
  };
  f.withheld.addEventListener("input", paintTotal);
  const msg = h("p", { class: "hint bad", role: "alert" });
  const save = button(t("common.save"), { kind: "primary", type: "submit" });
  const dup = o.duplicates?.length ? h("div", { class: "notice", role: "note" }, h("div", { class: "notice-head" }, icon("alert", 20), h("strong", { text: t("inv.exp.dup.title") })), h("p", { text: t("inv.exp.dup.text") })) : null;
  const shown = o.eid ? h("section", { class: "card stack" }, h("h2", { text: t("inv.exp.receipt") }), receiptView(o.eid)) : o.receipt && !o.receipt.pdf ? h("section", { class: "card" }, h("img", { class: "receipt", src: o.receipt.preview, alt: t("inv.exp.receipt") })) : null;
  const form = h("form", { class: "stack" }, fromRead ? h("p", { class: "hint", text: t("inv.exp.check") }) : null, dup, shown,
    h("section", { class: "card" }, field(t("inv.exp.supplier"), f.supplier), field(t("inv.exp.tax_id"), f.tax_id), field(t("inv.date"), f.date), field(t("inv.exp.category"), f.category), field(t("inv.exp.paid_with"), f.paid_with)),
    h("section", { class: "card stack" }, h("h2", { text: t("inv.exp.amounts") }), rows,
      button(t("inv.exp.add_rate"), { onclick: () => { taxes.push({ base: "", rate: "", vat: 0 }); drawTaxes(); } }, "plus"),
      field(t("inv.exp.withheld"), f.withheld, t("inv.exp.withheld.hint")), h("div", { class: "kv" }, h("span", { text: t("inv.total") }), total)), msg,
    h("div", { class: "row" }, save, o.eid ? button(t("inv.delete"), { kind: "danger", onclick: () => confirmSheet(t("inv.exp.delete.title"), t("inv.exp.delete.text"), t("inv.delete"), async () => {
      try { await del(`invoices/expenses/${o.eid}`); toast(t("inv.deleted")); ctx.go("#/invoices/expenses"); } catch { toast(t("inv.err.save")); } }, "danger") }, "trash") : null));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const s = sums();
    if (!f.supplier.value.trim() || s.lines.includes(null) || !s.lines.length || !f.date.value) { msg.textContent = t("inv.err.fill"); return; }
    save.disabled = true; msg.textContent = "";
    const body = { supplier: f.supplier.value.trim(), tax_id: f.tax_id.value.trim(), date: f.date.value, category: f.category.value.trim(), paid_with: f.paid_with.value.trim(),
      taxes: s.lines, withheld: toCents(f.withheld.value) || 0, total: s.sum };
    try {
      if (o.eid) await patch(`invoices/expenses/${o.eid}`, body);
      else if (!o.receipt) throw new Error("no receipt");
      else await post("invoices/expenses", { ...body, receipt: o.receipt.base64 });
      toast(t("inv.saved"));
      ctx.go("#/invoices/expenses");
    } catch (err) { save.disabled = false; msg.textContent = t(err.message === "no receipt" ? "inv.exp.need_receipt" : "inv.err.save"); }
  });
  slot.replaceChildren(form);
  drawTaxes();
}

// The stored original: a picture shows as one, anything else (a PDF) as a link.
function receiptView(eid) {
  const src = `/api/invoices/expenses/${eid}/receipt`;
  const link = h("a", { class: "btn", href: src, download: "" }, icon("download", 18), h("span", { text: t("inv.exp.receipt.open") }));
  const img = h("img", { class: "receipt", src, alt: t("inv.exp.receipt") });
  const box = h("div", { class: "stack" }, img);
  img.addEventListener("error", () => box.replaceChildren(link));
  return box;
}
