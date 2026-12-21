// Bottom sheet on the phone, centred card on the Mac. Native <dialog>: focus trap and Esc come for free.
import { h, iconButton } from "./dom.js";
import { t } from "./texts.js";

export function openSheet(title, body, actions = []) {
  const dialog = h("dialog", { class: "sheet", "aria-label": title });
  const close = () => { dialog.close(); };
  dialog.append(
    h("div", { class: "sheet-grab", "aria-hidden": "true" }),
    h("header", { class: "sheet-head" }, h("h2", { text: title }), iconButton("close", t("common.close"), close)),
    h("div", { class: "sheet-body" }, body),
    actions.length ? h("footer", { class: "sheet-foot" }, actions) : null);
  dialog.addEventListener("close", () => dialog.remove());
  dialog.addEventListener("click", (e) => { if (e.target === dialog) close(); });
  document.body.append(dialog);
  dialog.showModal();
  return close;
}

export function confirmSheet(title, text, label, onConfirm, kind = "primary") {
  const ok = h("button", { type: "button", class: `btn ${kind}`, text: label, onclick: async () => { close(); await onConfirm(); } });
  const no = h("button", { type: "button", class: "btn", text: t("common.cancel"), onclick: () => close() });
  const close = openSheet(title, h("p", { text }), [no, ok]);
}
