// The phone's fifth tab: whatever did not fit in the bar. The sidebar on a computer shows every screen, so this is only for small screens.
import { h, clear, icon } from "../dom.js";
import { t } from "../texts.js";

export const id = "more";
export const nav = null;
export const title = "nav.more";

export function render(view, args, ctx) {
  clear(view).append(h("header", { class: "page-head" }, h("h1", { text: t("nav.more") })),
    h("ul", { class: "list card" }, ctx.rest().map((s) => h("li", {}, h("a", { class: "item", href: `#/${s.id}` },
      icon(s.nav.icon, 22), h("div", { class: "item-main" }, h("div", { class: "item-title", text: t(s.nav.label) })), icon("next", 18))))));
}
