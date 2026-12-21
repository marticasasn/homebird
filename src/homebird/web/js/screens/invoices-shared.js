// Pieces every invoices page shares.
import { h, fill, icon, empty } from "../dom.js";
import { t } from "../texts.js";

// The same short line on every page: what Homebird does and does not do.
const SEEN = "hb-inv-notice";
const seen = () => { try { return localStorage.getItem(SEEN) === "1"; } catch { return false; } };
const short = () => h("p", { class: "hint shortnote", role: "note", text: t("inv.notice.short") });

// The long card is for the list, the first time; everywhere else (and once dismissed) a short line.
export const notice = (full) => {
  if (!full || seen()) return short();
  const card = h("section", { class: "notice", role: "note" },
    h("div", { class: "notice-head" }, icon("spark", 20), h("strong", { text: t("inv.draft") })), h("p", { text: t("inv.notice") }),
    h("div", { class: "row" }, h("button", { type: "button", class: "btn", text: t("inv.notice.dismiss"), onclick: () => {
      try { localStorage.setItem(SEEN, "1"); } catch { /* ignore */ }
      card.replaceWith(short());
    } })));
  return card;
};

export const head = (text, extra) => h("header", { class: "page-head" }, h("h1", { text }), extra);
export const back = (to, label) => h("a", { class: "btn quiet", href: to }, icon("back", 18), h("span", { text: label }));
export const failed = (view) => fill(view, empty(t("err.other.title"), t("err.other.text")));

