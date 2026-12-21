// Human sentences for every failure the user can meet. One place, so every screen says the same thing.
import { h, icon, button } from "../dom.js";
import { t } from "../texts.js";

const KNOWN = ["login_needed", "plan_limit", "plan_not_eligible", "offline", "other",
  "busy", "daily", "server", "bad_input", "offline_server"];
const isLocal = () => location.hostname === "127.0.0.1" || location.hostname === "localhost";

// code: provider code from the stream/model call, or "busy", "daily", "gone", "server".
export function errorBox(code, { retry, goSettings } = {}) {
  const key = KNOWN.includes(code) ? code : "other";
  const actions = [];
  if (key === "login_needed" || key === "plan_not_eligible") {
    actions.push(button(t(isLocal() ? "err.open_settings" : "err.use_mac"), {
      kind: "primary", disabled: !isLocal(), onclick: goSettings || (() => { location.hash = "#/settings"; }) }));
  }
  if (retry && !["daily"].includes(key)) actions.push(button(t("err.retry"), { onclick: retry }));
  return h("div", { class: "errbox", role: "alert" },
    h("div", { class: "errbox-head" }, icon(key.startsWith("offline") ? "wifi" : "alert", 20), h("strong", { text: t(`err.${key}.title`) })),
    h("p", { text: t(`err.${key}.text`) }),
    key === "login_needed" && !isLocal() ? h("p", { class: "hint", text: t("err.login_remote") }) : null,
    actions.length ? h("div", { class: "row" }, actions) : null);
}

// Map an ApiError status into the same vocabulary.
export function codeFor(error) {
  if (!error || error.status == null) return "other";
  if (error.status === 0) return "offline_server";
  if (error.status === 429) return "daily";
  if (error.status === 409) return "busy";
  if (error.status === 400) return "bad_input";
  return error.status >= 500 ? "server" : "other";
}
