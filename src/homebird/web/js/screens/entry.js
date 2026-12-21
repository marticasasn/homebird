import { post } from "../api.js";
import { h, clear, field, button } from "../dom.js";
import { t } from "../texts.js";

const guessName = () => {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return "iPhone";
  if (/iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return "iPad";
  if (/Android/.test(ua)) return "Android";
  return /Mac/.test(ua) ? "Mac" : t("entry.device_default");
};

// Shown whenever this browser has no valid session. The Mac links itself through `homebird open`;
// any other device types the one-off code shown in Settings on the Mac.
export function showEntry(root, { reason, onDone }) {
  const input = h("input", { class: "code-input", inputMode: "text", autocomplete: "one-time-code", autocapitalize: "off",
    autocorrect: "off", spellcheck: false, maxLength: 24, placeholder: "xxxxx xxxxx" });
  const name = h("input", { type: "text", value: guessName(), maxLength: 80, autocomplete: "off" });
  const message = h("p", { class: "hint", role: "alert" });
  const submit = button(t("entry.pair"), { kind: "primary wide", type: "submit" });
  const form = h("form", { class: "card" },
    h("h2", { text: t("entry.phone.title") }),
    h("p", { class: "muted", text: t("entry.phone.text") }),
    field(t("entry.code"), input), field(t("entry.name"), name), message, submit);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const code = input.value.replace(/\s+/g, "").toLowerCase();
    if (!code) return fail(t("entry.code_empty"));
    submit.disabled = true;
    try {
      const { id } = await post("pair", { code, name: name.value.trim() || guessName() });
      onDone(id);
    } catch (e) {
      submit.disabled = false;
      fail(t(e.status === 429 ? "entry.too_many" : e.status === 0 ? "net.offline" : "entry.bad_code"));
    }
  });
  const fail = (text) => {
    message.textContent = text;
    message.classList.add("bad");
    input.setAttribute("aria-invalid", "true");
    form.classList.remove("shake");
    void form.offsetWidth;
    form.classList.add("shake");
    input.focus();
  };
  const why = reason ? h("div", { class: "notice", role: "status" }, h("p", { text: t(`entry.why.${reason}`) })) : null;
  clear(root).append(h("div", { class: "entry" }, h("div", { class: "entry-card" },
    h("div", { class: "entry-brand" }, h("img", { src: "/logo.svg", alt: "", width: 48, height: 48 }), h("span", { text: "Homebird" })),
    h("h1", { text: t("entry.title") }), why,
    h("div", { class: "card" }, h("h2", { text: t("entry.mac.title") }),
      h("p", { class: "muted", text: t("entry.mac.text") }), h("code", { class: "cmd", text: t("entry.mac.cmd") })),
    form, h("p", { class: "hint", text: t("entry.pwa") }))));
}
