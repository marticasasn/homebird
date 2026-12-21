// Pieces every invoices page shares.
import { h, clear, icon, empty } from "../dom.js";
import { t } from "../texts.js";

// The same short line on every page: what Homebird does and does not do.
export const notice = () => h("section", { class: "notice", role: "note" },
  h("div", { class: "notice-head" }, icon("spark", 20), h("strong", { text: t("inv.draft") })), h("p", { text: t("inv.notice") }));

export const head = (text, extra) => h("header", { class: "page-head" }, h("h1", { text }), extra);
export const back = (to, label) => h("a", { class: "btn quiet", href: to }, icon("back", 18), h("span", { text: label }));
export const failed = (view) => clear(view).append(empty(t("err.other.title"), t("err.other.text")));

