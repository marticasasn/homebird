import { get, post, patch } from "../api.js";
import { h, clear, button, icon, field, toast, skeleton, empty } from "../dom.js";
import { t } from "../texts.js";

export const needs = "studio";
export const id = "clients";
export const nav = { icon: "clients", label: "nav.clients" };
export const title = "nav.clients";
const initial = (n) => (n || "?").trim().slice(0, 1).toUpperCase();

// Free-text list with chips: Enter or comma adds, x removes. Read back with .values().
export function chipInput(label, values, hint, onChange) {
  const list = [...values];
  const box = h("div", { class: "chips" });
  const input = h("input", { type: "text", enterKeyHint: "done", autocomplete: "off", maxLength: 200 });
  const draw = () => box.replaceChildren(...list.map((v, i) => h("span", { class: "chip" }, v,
    h("button", { type: "button", "aria-label": t("common.remove", { name: v }), onclick: () => { list.splice(i, 1); draw(); onChange?.(); } }, icon("close", 14)))));
  const take = () => { const v = input.value.replace(/,$/, "").trim(); const added = v && !list.includes(v); if (added) list.push(v); input.value = ""; draw(); if (added) onChange?.(); };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); take(); } });
  input.addEventListener("blur", take);
  draw();
  const el = field(label, input, hint);
  el.insertBefore(box, input);
  el.values = () => { take(); return list; };
  return el;
}

export async function render(view, args, ctx) {
  clear(view).append(skeleton(4));
  if (args[0]) return form(view, args[0] === "new" ? null : Number(args[0]), ctx);
  let clients;
  try { clients = await get("studio/clients"); } catch { return clear(view).append(empty(t("err.other.title"), t("err.other.text"))); }
  const add = () => button(t("clients.add"), { kind: "primary", onclick: () => ctx.go("#/clients/new") }, "plus");
  clear(view).append(h("header", { class: "page-head" }, h("h1", { text: t("clients.title") }), clients.length ? add() : null),
    clients.length ? h("ul", { class: "list card" }, clients.map((c) => h("li", {},
      h("a", { class: "item", href: `#/clients/${c.id}` }, h("span", { class: "avatar", text: initial(c.name) }),
        h("div", { class: "item-main" }, h("div", { class: "item-title", text: c.name }),
          h("div", { class: "item-sub", text: [c.handle && `@${c.handle.replace(/^@/, "")}`, c.activity].filter(Boolean).join(" · ") })),
        icon("next", 18)))))
      : empty(t("clients.empty.title"), t("clients.empty.text"), add()));
}

async function form(view, cid, ctx) {
  let c = { name: "", handle: "", activity: "", tone: "", language: "", avoid: [], hashtags: [], notes: "", examples: [] };
  if (cid) { try { c = await get(`studio/clients/${cid}`); } catch { return ctx.go("#/clients"); } }
  const text = (v, props = {}) => h("input", { type: "text", value: v || "", maxLength: 300, ...props });
  const f = {
    name: text(c.name, { required: true, autocomplete: "off" }), handle: text(c.handle, { autocapitalize: "off", placeholder: "forn_placa" }),
    activity: text(c.activity), tone: h("textarea", { rows: 3, value: c.tone || "", maxLength: 2000 }),
    language: h("select", {}, [["", t("clients.lang.any")], ["ca", "Català"], ["es", "Castellano"], ["en", "English"]]
      .map(([v, l]) => h("option", { value: v, text: l, selected: v === (c.language || "") }))),
    notes: h("textarea", { rows: 3, value: c.notes || "", maxLength: 4000 }),
  };
  const avoid = chipInput(t("clients.avoid"), c.avoid, t("clients.avoid_hint"));
  const tags = chipInput(t("clients.tags"), c.hashtags, t("clients.tags_hint"));
  const examples = chipInput(t("clients.examples"), c.examples, t("clients.examples_hint"));
  const msg = h("p", { class: "hint", role: "alert" });
  const save = button(t("common.save"), { kind: "primary", type: "submit" });
  const el = h("form", { class: "card stack" },
    field(t("clients.name"), f.name), field(t("clients.handle"), f.handle), field(t("clients.activity"), f.activity),
    field(t("clients.tone"), f.tone, t("clients.tone_hint")), avoid, field(t("clients.language"), f.language),
    examples, tags, field(t("clients.notes"), f.notes), msg, h("div", { class: "row" }, save));
  el.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!f.name.value.trim()) { msg.textContent = t("clients.need_name"); f.name.setAttribute("aria-invalid", "true"); return f.name.focus(); }
    save.disabled = true;
    const body = { name: f.name.value.trim(), handle: f.handle.value.trim().replace(/^@/, ""), activity: f.activity.value.trim(),
      tone: f.tone.value.trim(), language: f.language.value, notes: f.notes.value.trim(),
      avoid: avoid.values(), hashtags: tags.values().map((x) => x.replace(/^#/, "")), examples: examples.values() };
    try {
      if (cid) await patch(`studio/clients/${cid}`, body); else await post("studio/clients", body);
      toast(t("clients.saved"));
      ctx.refresh();
      ctx.go("#/clients");
    } catch { save.disabled = false; msg.textContent = t("err.other.text"); }
  });
  clear(view).append(h("header", { class: "page-head" },
    h("a", { class: "btn quiet", href: "#/clients" }, icon("back", 18), h("span", { text: t("nav.clients") })),
    h("h1", { text: cid ? c.name : t("clients.new") })), el);
  if (!cid) f.name.focus();
}
