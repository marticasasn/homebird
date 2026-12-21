import { h, clear, button } from "../dom.js";
import { t } from "../texts.js";
import * as caps from "../caps.js";

const KNOWN = ["studio", "video", "invoices"];

// First run on this device: which modules to have at hand (the server keeps the answer) and which engine answers.
// Both can be changed later in Settings.
export function showWelcome(root, onDone) {
  const offered = caps.names().filter((n) => KNOWN.includes(n));
  const pick = { engine: null, modules: Object.fromEntries(offered.map((n) => [n, caps.has(n)])) };
  const go = button(t("welcome.go"), { kind: "primary wide", type: "button", disabled: true, onclick: async () => {
    go.disabled = true;
    try { for (const n of offered) if (pick.modules[n] !== caps.has(n)) await caps.setModule(n, pick.modules[n]); } catch { /* keep the server's choice */ }
    caps.setEngine(pick.engine); onDone();
  } });
  const radios = (options) => {
    const box = h("div", { class: "choices", role: "radiogroup", "aria-label": t("welcome.engine.title") });
    const draw = () => box.replaceChildren(...options.map(([value, title, text]) => h("button", {
      type: "button", class: "choice", role: "radio", "aria-checked": String(pick.engine === value),
      onclick: () => { pick.engine = value; draw(); go.disabled = false; } },
      h("strong", { text: title }), h("span", { text }))));
    draw();
    return box;
  };
  const checks = () => {
    const box = h("div", { class: "choices", role: "group", "aria-label": t("welcome.use.title") });
    const draw = () => box.replaceChildren(...offered.map((n) => h("button", {
      type: "button", class: "choice", role: "checkbox", "aria-checked": String(pick.modules[n]),
      onclick: () => { pick.modules[n] = !pick.modules[n]; draw(); } },
      h("strong", { text: t(`module.${n}`) }), h("span", { text: t(`module.${n}.text`) }))));
    draw();
    return box;
  };
  const engines = [...caps.engines().map((e) => [e, t(`engine.${e}`), t(`engine.${e}.text`)]), ["none", t("engine.none"), t("engine.none.text")]];
  clear(root).append(h("div", { class: "entry" }, h("div", { class: "entry-card" },
    h("div", { class: "entry-brand" }, h("img", { src: "/logo.svg", alt: "", width: 48, height: 48 }), h("span", { text: "Homebird" })),
    h("h1", { text: t("welcome.title") }), h("p", { class: "muted", text: t("welcome.text") }),
    ...(offered.length ? [h("h2", { text: t("welcome.use.title") }), checks()] : []),
    h("h2", { text: t("welcome.engine.title") }), radios(engines),
    h("p", { class: "hint", text: t("welcome.keys") }), go)));
}
