// Video: upload clips in blocks, let Homebird draft a cut, adjust it, render, download or add to a post.
import { get, post, patch, del, postBlock, ApiError } from "../api.js";
import { h, fill, clear, button, icon, field, toast, skeleton, empty, announce } from "../dom.js";
import { confirmSheet } from "../sheets.js";
import { t } from "../texts.js";
import * as caps from "../caps.js";

export const id = "video";
export const needs = "video";
export const nav = { icon: "video", label: "nav.video" };
export const title = "nav.video";

const BUSY = ["analysing", "rendering"];
const mb = (n) => (n / 1048576 >= 10 ? Math.round(n / 1048576) : Math.round(n / 104857.6) / 10) + " MB";
const secs = (n) => (Math.round(n * 10) / 10).toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 });

// What this computer can and cannot do, said plainly. Empty when everything is there.
export function gaps(c) {
  const lines = [];
  if (!c.ffmpeg || !c.ffprobe) return [t("video.cap.ffmpeg")];
  if (!c.whisper || !c.model) lines.push(t("video.cap.whisper"));
  const f = c.filters || {};
  if (!f.ass && !f.subtitles) lines.push(t("video.cap.text"));
  if (!f.zscale || !f.tonemap) lines.push(t("video.cap.hdr"));
  return lines;
}

function capsNotice(c) {
  const lines = gaps(c);
  if (!lines.length) return null;
  const blocked = !c.ffmpeg || !c.ffprobe;
  return h("details", { class: "capnote", open: blocked },
    h("summary", {}, icon(blocked ? "alert" : "spark", 18), h("span", { text: t(blocked ? "video.cap.title.blocked" : "video.cap.one") })),
    lines.map((x) => h("p", { text: x })),
    blocked ? null : h("p", { class: "hint", text: t("video.cap.rest") }));
}

export async function render(view, args, ctx) {
  fill(view, skeleton(4));
  let c;
  try { c = await get("video/capabilities"); } catch { return fill(view, empty(t("err.other.title"), t("err.other.text"))); }
  if (args[0] === "new") return newVideo(view, c, ctx);
  if (args[0]) return project(view, args[0], c, ctx);
  return list(view, c, ctx);
}

function back(to, label) {
  return h("a", { class: "btn quiet", href: to }, icon("back", 18), h("span", { text: label }));
}

async function list(view, c, ctx) {
  let items;
  try { items = await get("video"); } catch { return fill(view, empty(t("err.other.title"), t("err.other.text"))); }
  const usable = c.ffmpeg && c.ffprobe;
  const add = () => button(t("video.new"), { kind: "primary", disabled: !usable, onclick: () => ctx.go("#/video/new") }, "plus");
  const hasAny = items.length > 0;
  fill(view, h("header", { class: "page-head" }, h("h1", { text: t("video.title") }), hasAny ? add() : null), capsNotice(c),
    hasAny ? h("ul", { class: "list card" }, items.map((p) => h("li", {}, h("a", { class: "item", href: `#/video/${p.id}` },
      poster(p), h("div", { class: "item-main" }, h("div", { class: "item-title", text: p.plan?.title || t("video.untitled", { n: p.id }) }),
        h("div", { class: "item-sub", text: p.files.length ? mb(p.bytes) : "" })),
      h("span", { class: "badge", "data-s": `v-${p.state}`, text: t(`video.state.${p.state}`) }), icon("next", 18)))))
      : empty(t("video.empty.title"), t("video.empty.text"), add()));
}

function poster(p, big = false) {
  return p.poster ? h("img", { class: big ? "vposter big" : "vposter", src: `/api/video/${p.id}/poster`, alt: "", loading: "lazy" })
    : h("span", { class: big ? "vposter big" : "vposter", "aria-hidden": "true" }, icon("video", 22));
}

// ---- uploading: blocks of at most chunk_bytes, in order, resumable from the offset the server reports ----

async function sendFrom(pid, fid, file, offset, chunk, ctl, onProgress) {
  let ready = false;
  while (!ready) {
    const r = await postBlock(`video/${pid}/files/${fid}/${offset}`, file.slice(offset, Math.min(file.size, offset + chunk)), ctl.signal);
    offset = r.offset; ready = r.ready; onProgress(offset);
  }
}

// jobs: [{file, audio, fid|null, done}]. Safe to call again after a failure: it asks the server where each file stands.
async function runJobs(pid, jobs, chunk, ctl, onProgress) {
  const current = await get(`video/${pid}`);
  for (const [i, job] of jobs.entries()) {
    if (job.done) continue;
    let offset = 0;
    if (job.fid == null) {
      const p = await post(`video/${pid}/files`, { size: job.file.size, audio: job.audio });
      job.fid = p.files.at(-1).id;
    } else {
      const known = current.files.find((f) => f.id === job.fid);
      offset = known && !known.ready ? known.offset : 0;
    }
    await sendFrom(pid, job.fid, job.file, offset, chunk, ctl, (o) => onProgress(i, o));
    job.done = true;
    onProgress(i, job.file.size);
  }
}

// The box that shows the files going up, with Cancel and, after a failure, Try again.
function uploadBox(pid, jobs, chunk, { onDone, onCancel }) {
  let ctl = new AbortController();
  const total = jobs.reduce((n, j) => n + j.file.size, 0);
  const sent = jobs.map(() => 0);
  const bar = h("progress", { max: total, value: 0, "aria-label": t("video.uploading") });
  const label = h("p", { class: "hint", "aria-live": "polite" });
  const err = h("div", { class: "stack" });
  const cancel = button(t("common.cancel"), { onclick: () => { ctl.abort(); } });
  const root = h("section", { class: "card stack" }, h("h2", { text: t("video.uploading") }),
    h("ul", { class: "plain" }, jobs.map((j) => h("li", { text: `${j.file.name} · ${mb(j.file.size)}` }))), bar, label, err, h("div", { class: "row" }, cancel));
  const paint = (i, o) => {
    sent[i] = o;
    const n = sent.reduce((a, b) => a + b, 0);
    bar.value = n;
    label.textContent = t("video.sent", { done: mb(n), total: mb(total) });
  };
  const run = async () => {
    clear(err); cancel.hidden = false;
    ctl = new AbortController();
    try {
      await runJobs(pid, jobs, chunk, ctl, paint);
      onDone();
    } catch (e) {
      if (e?.name === "AbortError") { announce(t("video.cancelled")); return onCancel(); }
      const why = e instanceof ApiError && e.status === 422 ? "video.err.invalid" : e instanceof ApiError && e.status === 507 ? "video.err.space" : "video.err.upload";
      if (e instanceof ApiError && e.status === 422) jobs.forEach((j) => { j.done = false; });
      err.append(h("div", { class: "errbox", role: "alert" }, h("div", { class: "errbox-head" }, icon("alert", 20), h("strong", { text: t("video.err.upload.title") })),
        h("p", { text: t(why) }), h("div", { class: "row" }, button(t("err.retry"), { kind: "primary", onclick: run }))));
    }
  };
  root.start = run;
  root.abort = () => ctl.abort();
  return root;
}

async function newVideo(view, c, ctx) {
  const cleanups = [];
  let posts = [];
  if (caps.studio()) { try { posts = (await get("studio/posts")).filter((p) => ["idea", "draft"].includes(p.status)); } catch { /* optional */ } }
  const input = h("input", { type: "file", accept: "video/*", multiple: true, class: "sr", id: "vfile" });
  const chosen = h("ul", { class: "plain" });
  const pick = h("select", {}, h("option", { value: "", text: t("video.post.none") }),
    posts.map((p) => h("option", { value: p.id, text: (p.hook || p.idea || `#${p.id}`).slice(0, 60) })));
  const go = button(t("video.upload"), { kind: "primary", disabled: true, class: "wide" }, "upload");
  const zone = h("label", { class: "drop", for: "vfile" }, icon("upload", 28), h("strong", { text: t("video.choose") }), h("span", { text: t("video.choose.hint") }));
  let files = [];
  input.addEventListener("change", () => {
    files = [...input.files].filter((f) => f.size > 0);
    fill(chosen, ...files.map((f) => h("li", { text: `${f.name} · ${mb(f.size)}` })));
    go.disabled = !files.length || files.length > 20;
  });
  const form = h("div", { class: "stack" }, zone, input, chosen, posts.length ? field(t("video.post"), pick, t("video.post.hint")) : null, go);
  go.addEventListener("click", async () => {
    go.disabled = true;
    let p;
    try { p = await post("video", pick.value ? { post_id: Number(pick.value) } : {}); } catch { go.disabled = false; return toast(t("video.err.create")); }
    const jobs = files.map((file) => ({ file, audio: false, fid: null, done: false }));
    const box = uploadBox(p.id, jobs, c.chunk_bytes || 8388608, {
      onDone: async () => { try { await post(`video/${p.id}/analyse`); } catch { /* the project page offers it again */ } ctx.go(`#/video/${p.id}`); },
      onCancel: async () => { try { await del(`video/${p.id}`); } catch { /* the list shows what is left */ } ctx.go("#/video"); },
    });
    form.replaceWith(box);
    cleanups.push(box.abort);
    box.start();
  });
  fill(view, h("header", { class: "page-head" }, back("#/video", t("nav.video")), h("h1", { text: t("video.new") })), capsNotice(c), form);
  return () => cleanups.forEach((f) => f());
}

// ---- one project ----

let refocus = null;

async function project(view, pid, c, ctx) {
  let timer = 0, dead = false, aborts = [], posts = [];
  if (caps.studio()) { try { posts = await get("studio/posts"); } catch { /* optional */ } }
  const stop = () => { dead = true; clearTimeout(timer); aborts.forEach((f) => f()); };
  const load = async () => {
    let p;
    try { p = await get(`video/${pid}`); } catch (e) { if (dead) return; if (e.status === 404) return ctx.go("#/video"); return fill(view, empty(t("err.other.title"), t("err.other.text"))); }
    if (dead) return;
    aborts = [];
    paint(p);
    if (BUSY.includes(p.state)) timer = setTimeout(load, 1500);
  };
  const act = async (path, body = {}) => {
    try { const p = await post(`video/${pid}/${path}`, body); if (dead) return; aborts = []; paint(p); if (BUSY.includes(p.state)) { clearTimeout(timer); timer = setTimeout(load, 1500); } return p; }
    catch (e) { toast(t(e.status === 429 ? "video.err.limit" : e.status === 409 ? "video.err.busy" : "video.err.action")); load(); }
  };
  const paint = (p) => {
    const keep = view.querySelector("textarea")?.value;
    fill(view, h("header", { class: "page-head" }, back("#/video", t("nav.video")), h("h1", { text: p.plan?.title || t("video.untitled", { n: p.id }) })),
      capsNotice(c), body(p, c, { act, load, ctx, pid, posts, add: (f) => aborts.push(f) }));
    if (refocus) { view.querySelector(`[data-h="${refocus}"]`)?.focus(); refocus = null; }
    const area = view.querySelector("textarea[data-keep]");
    if (area && keep) area.value = keep;
  };
  load();
  return stop;
}

function body(p, c, o) {
  if (p.state === "uploading") return uploading(p, c, o);
  if (BUSY.includes(p.state)) return working(p, o);
  const parts = [];
  if (p.state === "failed") parts.push(failure(p, o));
  const del = h("div", { class: "row end" }, button(t("video.delete"), { kind: "danger", onclick: () => remove(p, o) }, "trash"));
  if (!p.plan) {
    if (p.state !== "failed") parts.push(empty(t("video.err.no_plan"), "", button(t("video.analyse"), { kind: "primary", onclick: () => o.act("analyse") })));
    return h("div", { class: "stack" }, parts, del);
  }
  return h("div", { class: "stack" }, parts, h("div", { class: "vlayout" },
    h("div", { class: "vside" }, media(p, o), actionbar(p, o)),
    h("div", { class: "vmain stack" }, linkPost(p, o), editor(p, o), del)));
}

function actionbar(p, o) {
  return h("div", { class: "actionbar" }, button(t("video.make_preview"), { onclick: () => o.act("preview") }, "video"),
    button(t(p.final ? "video.render_again" : "video.render"), { kind: "primary", onclick: () => o.act("render") }, "video"));
}

// The 9:16 picture: the finished video if there is one, else the preview, else the first frame.
function media(p, o) {
  if (p.final) return result(p, o);
  const src = p.preview ? `/api/video/${p.id}/preview` : null;
  return h("section", { class: "card stack vmedia" }, h("h2", { text: t(src ? "video.preview" : "video.cut") }),
    src ? h("video", { class: "vplayer", controls: true, playsInline: true, preload: "metadata", src }) : poster(p, true));
}

function linkPost(p, o) {
  if (!caps.studio() || !o.posts.length) return null;
  const usable = o.posts.filter((x) => ["idea", "draft"].includes(x.status) || x.id === p.post_id);
  const pick = h("select", {}, h("option", { value: "", text: t("video.post.none") }),
    usable.map((x) => h("option", { value: x.id, text: (x.hook || x.idea || `#${x.id}`).slice(0, 60), selected: x.id === p.post_id })));
  pick.addEventListener("change", async () => {
    pick.disabled = true;
    try { await post(`video/${p.id}/post`, { post_id: pick.value ? Number(pick.value) : null }); toast(t("video.link.ok")); } catch { toast(t("video.link.err")); }
    o.load();
  });
  return h("section", { class: "card" }, field(t("video.link"), pick, t("video.link.hint")));
}

function remove(p, o) {
  confirmSheet(t("video.delete.title"), t("video.delete.text"), t("video.delete"), async () => {
    try { await del(`video/${p.id}`); toast(t("video.deleted")); o.ctx.go("#/video"); } catch { toast(t("video.err.busy")); }
  }, "danger");
}

function working(p, o) {
  const rendering = p.state === "rendering";
  return h("section", { class: "card stack" }, poster(p, true), h("h2", { text: t(rendering ? "video.rendering" : "video.analysing") }),
    h("progress", { max: 100, value: Math.round((p.progress || 0) * 100), "aria-label": t(rendering ? "video.rendering" : "video.analysing") }),
    h("p", { class: "hint", text: t("video.wait") }),
    h("div", { class: "row" }, button(t("common.cancel"), { onclick: () => o.act("cancel") })));
}

function uploading(p, c, o) {
  const missing = p.files.filter((f) => !f.ready && !f.audio);
  if (!missing.length) return h("section", { class: "card stack" }, h("h2", { text: t("video.ready") }), h("p", { text: t("video.ready.text") }),
    h("div", { class: "row" }, button(t("video.analyse"), { kind: "primary", onclick: () => o.act("analyse") })), h("div", { class: "row end" }, button(t("video.delete"), { kind: "danger", onclick: () => remove(p, o) }, "trash")));
  const input = h("input", { type: "file", accept: "video/*", multiple: true, class: "sr", id: "vresume" });
  const slot = h("div", { class: "stack" });
  input.addEventListener("change", () => {
    const pool = [...input.files];
    const jobs = missing.map((f) => { const i = pool.findIndex((x) => x.size === f.size); return i < 0 ? null : { file: pool.splice(i, 1)[0], audio: f.audio, fid: f.id, done: false }; });
    if (jobs.includes(null)) return toast(t("video.resume.mismatch"));
    const box = uploadBox(p.id, jobs, c.chunk_bytes || 8388608, { onDone: async () => { try { await post(`video/${p.id}/analyse`); } catch { /* offered again */ } o.load(); }, onCancel: () => o.load() });
    fill(slot, box); o.add(box.abort); box.start();
  });
  return h("section", { class: "card stack" }, h("h2", { text: t("video.unfinished") }), h("p", { text: t("video.unfinished.text", { n: missing.length }) }),
    h("label", { class: "btn primary", for: "vresume" }, icon("upload", 18), h("span", { text: t("video.choose_again") })), input, slot,
    h("div", { class: "row end" }, button(t("video.delete"), { kind: "danger", onclick: () => remove(p, o) }, "trash")));
}

const ERR = { cancelled: "video.err.cancelled", interrupted: "video.err.interrupted", analyse_failed: "video.err.analyse", model_failed: "video.err.model",
  preview_failed: "video.err.preview", render_failed: "video.err.render", missing_ass: "video.err.text", missing_zscale: "video.err.hdr",
  missing_tonemap: "video.err.hdr", invalid_plan_kept: "video.err.kept" };

function failure(p, o) {
  const retry = p.plan ? null : button(t("err.retry"), { kind: "primary", onclick: () => o.act("analyse") });
  return h("div", { class: "errbox", role: "alert" }, h("div", { class: "errbox-head" }, icon("alert", 20), h("strong", { text: t("video.err.title") })),
    h("p", { text: t(ERR[p.error] || "video.err.generic") }), retry ? h("div", { class: "row" }, retry) : null);
}

function result(p, o) {
  const video = h("video", { class: "vplayer", controls: true, playsInline: true, preload: "metadata", src: `/api/video/${p.id}/final`, poster: p.poster ? `/api/video/${p.id}/poster` : null });
  const attach = p.post_id && caps.studio()
    ? button(t("video.attach"), { onclick: async (e) => { e.currentTarget.disabled = true; try { await post(`video/${p.id}/attach`); toast(t("video.attached")); } catch { toast(t("video.err.attach")); e.currentTarget.disabled = false; } } }, "plus")
    : null;
  return h("section", { class: "card stack vmedia" }, h("h2", { text: t("video.done") }), video,
    h("div", { class: "row" }, h("a", { class: "btn primary", href: `/api/video/${p.id}/download`, download: "video.mp4" }, icon("download", 18), h("span", { text: t("video.download") })), attach),
    p.post_id || !caps.studio() ? null : h("p", { class: "hint", text: t(o.posts.some((x) => ["idea", "draft"].includes(x.status)) ? "video.attach.no_post" : "video.attach.no_posts") }));
}

function editor(p, o) {
  const plan = p.plan;
  const save = async (change) => { try { await patch(`video/${p.id}`, change); o.load(); } catch (e) { toast(t(e.status === 409 ? "video.err.busy" : "video.err.save")); o.load(); } };
  const name = h("input", { type: "text", value: plan.title || "", maxLength: 90, autocomplete: "off" });
  name.addEventListener("change", () => save({ title: name.value.trim() }));
  const subs = h("button", { type: "button", class: "choice", role: "checkbox", "aria-checked": String(Boolean(plan.subtitles)),
    onclick: () => save({ subtitles: !plan.subtitles }) }, h("strong", { text: t("video.subtitles") }), h("span", { text: t("video.subtitles.text") }));
  const style = h("div", { class: "seg", role: "group", "aria-label": t("video.style") }, ["white", "yellow"].map((s) =>
    h("button", { type: "button", "aria-pressed": String(plan.style === s), text: t(`video.style.${s}`), onclick: () => save({ ["style"]: s }) })));
  const clips = h("ol", { class: "clips" }, plan.clips.map((cl, i) => clipRow(p, plan.clips, i, save)));
  const wish = h("textarea", { rows: 3, maxLength: 4000, "data-keep": "1", placeholder: t("video.wish.hint") });
  const ask = button(t("video.wish.send"), { onclick: async () => { if (!wish.value.trim()) return wish.focus(); ask.disabled = true; await o.act("model", { wish: wish.value.trim() }); } }, "spark");
  const undo = button(t("common.undo"), { onclick: () => o.act("undo") }, "undo");
  const hasText = Boolean(plan.title) || Boolean(plan.subtitles);
  return h("div", { class: "stack" },
    h("section", { class: "card stack" }, h("h2", { text: t("video.cut") }), h("p", { class: "hint", text: t("video.cut.hint") }), clips),
    h("section", { class: "card stack" }, field(t("video.name"), name), subs, hasText ? h("div", { class: "field" }, h("label", { text: t("video.style") }), style) : null),
    h("section", { class: "card" }, field(t("video.wish"), wish, t("video.wish.cost")), h("div", { class: "row" }, ask, undo)));
}

function clipRow(p, clips, i, save) {
  const cl = clips[i];
  const num = (v, label, set) => {
    const el = h("input", { type: "number", step: "0.1", min: "0", inputMode: "decimal", value: String(Math.round(v * 10) / 10) });
    el.addEventListener("change", () => { const n = Number(el.value); if (Number.isFinite(n)) save({ clips: clips.map((c, j) => (j === i ? set(c, n) : c)) }); });
    return field(label, el);
  };
  const speed = h("select", {}, [0.5, 1, 1.5, 2].map((s) => h("option", { value: s, text: `${s}×`, selected: s === cl.speed })));
  speed.addEventListener("change", () => save({ clips: clips.map((c, j) => (j === i ? { ...c, speed: Number(speed.value) } : c)) }));
  const move = (d) => { const next = [...clips]; [next[i], next[i + d]] = [next[i + d], next[i]]; save({ clips: next }); };
  const src = p.sources?.[cl.file];
  const apply = (a, b) => save({ clips: clips.map((c, j) => (j === i ? { ...c, in: a, out: b } : c)) });
  return h("li", { class: "clip" }, h("div", { class: "clip-head" }, h("strong", { text: t("video.clip", { n: i + 1 }) }),
    h("span", { class: "hint", text: src ? t("video.clip.of", { s: secs(src.duration) }) : "" })),
    src ? trimmer(p, cl, i, src.duration, apply) : null,
    h("div", { class: "clip-grid", role: "group", "aria-label": t("video.trim.fine") }, num(cl.in, t("video.from"), (c, n) => ({ ...c, in: n })), num(cl.out, t("video.to"), (c, n) => ({ ...c, out: n })), field(t("video.speed"), speed)),
    h("div", { class: "row" },
      button(t("video.up"), { disabled: i === 0, onclick: () => move(-1) }), button(t("video.down"), { disabled: i === clips.length - 1, onclick: () => move(1) }),
      button(t("video.clip.remove"), { kind: "danger", disabled: clips.length < 2, onclick: () => save({ clips: clips.filter((_, j) => j !== i) }) }, "trash")));
}

// ---- the filmstrip: frames of the clip with a start and an end handle (role=slider; finger, mouse or arrow keys) ----

const FRAMES = 16, GAP = 0.2;
const tenth = (n) => Math.round(n * 10) / 10;

function trimmer(p, cl, i, d, apply) {
  let a = tenth(cl.in), b = tenth(cl.out), timer = 0, dragging = null;
  const frameUrl = (sec) => `/api/video/${p.id}/frames/${cl.file}/${Math.min(FRAMES - 1, Math.max(0, Math.floor((sec / d) * FRAMES)))}`;
  const big = h("img", { class: "vframe", alt: "", src: frameUrl(a) });
  const read = h("p", { class: "trim-read" });
  const strip = h("div", { class: "strip" }, Array.from({ length: FRAMES }, (_, n) => h("img", { src: `/api/video/${p.id}/frames/${cl.file}/${n}`, alt: "", loading: "lazy", draggable: false })));
  const dimA = h("span", { class: "dim" }), dimB = h("span", { class: "dim right" }), sel = h("span", { class: "sel" });
  const thumb = (which) => h("button", { type: "button", class: `thumb ${which}`, role: "slider", "data-h": `${i}-${which}`,
    "aria-label": t(`video.trim.${which}`), "aria-orientation": "horizontal" });
  const hi = thumb("in"), ho = thumb("out");
  const paint = (shown) => {
    const pa = (a / d) * 100, pb = (b / d) * 100;
    dimA.style.width = `${pa}%`; dimB.style.width = `${100 - pb}%`;
    sel.style.left = `${pa}%`; sel.style.right = `${100 - pb}%`;
    hi.style.left = `${pa}%`; ho.style.left = `${pb}%`;
    for (const [el, v, lo, top] of [[hi, a, 0, b - GAP], [ho, b, a + GAP, d]]) {
      el.setAttribute("aria-valuemin", String(tenth(lo))); el.setAttribute("aria-valuemax", String(tenth(top)));
      el.setAttribute("aria-valuenow", String(v)); el.setAttribute("aria-valuetext", t("video.trim.value", { s: secs(v) }));
    }
    read.textContent = t("video.trim.read", { a: secs(a), b: secs(b), len: secs(b - a) });
    if (shown) big.src = frameUrl(shown === "in" ? a : Math.max(a, b - 0.05));
  };
  const move = (which, v) => {
    v = tenth(v);
    if (which === "in") a = Math.max(0, Math.min(v, b - GAP)); else b = Math.min(d, Math.max(v, a + GAP));
    paint(which);
  };
  const commit = (which) => { clearTimeout(timer); refocus = `${i}-${which}`; apply(a, b); };
  const at = (e) => { const r = strip.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * d; };
  for (const [el, which] of [[hi, "in"], [ho, "out"]]) {
    el.addEventListener("pointerdown", (e) => { dragging = which; el.setPointerCapture(e.pointerId); el.focus(); e.preventDefault(); });
    el.addEventListener("pointermove", (e) => { if (dragging === which) move(which, at(e)); });
    const stopDrag = () => { if (dragging === which) { dragging = null; commit(which); } };
    el.addEventListener("pointerup", stopDrag); el.addEventListener("pointercancel", stopDrag);
    el.addEventListener("keydown", (e) => {
      const now = which === "in" ? a : b;
      const to = { ArrowLeft: now - 0.1, ArrowDown: now - 0.1, ArrowRight: now + 0.1, ArrowUp: now + 0.1, PageDown: now - 1, PageUp: now + 1,
        Home: which === "in" ? 0 : a + GAP, End: which === "in" ? b - GAP : d }[e.key];
      if (to === undefined) return;
      e.preventDefault(); move(which, to);
      clearTimeout(timer); timer = setTimeout(() => commit(which), 600);
    });
    el.addEventListener("focus", () => paint(which));
  }
  const root = h("div", { class: "trim" }, h("div", { class: "trim-top" }, big, h("div", { class: "stack" }, read, h("p", { class: "hint", text: t("video.trim.hint") }))),
    h("div", { class: "trim-track" }, strip, dimA, dimB, sel, hi, ho));
  paint(null);
  return root;
}
