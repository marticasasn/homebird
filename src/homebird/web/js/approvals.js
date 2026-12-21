// Pending approvals as plain cards. The server sends a technical preview; for the export (the only action
// the Studio asks for today) we show a sentence instead, and keep the raw text for everything else.
import { post } from "./api.js";
import { h, button, toast } from "./dom.js";
import { t } from "./texts.js";
import { plain } from "./format.js";

function summary(item) {
  if (item.skill === "studio" && item.action === "export") {
    try {
      const data = JSON.parse(item.preview.slice(item.preview.indexOf("\n") + 1));
      const text = plain(data.post.hook) || plain(data.post.idea) || t("approval.untitled");
      const n = (data.post.media || []).length;
      return n === 0 ? t("approval.export.none", { title: text.slice(0, 80) }) : n === 1 ? t("approval.export.one", { title: text.slice(0, 80) })
        : t("approval.export", { title: text.slice(0, 80), n });
    } catch { /* fall through */ }
  }
  const ex = /Exportar (\d{4}) T(\d): .* de (\d+) ingresos y (\d+) gastos/.exec(item.preview || "");
  if (item.skill === "invoices" && ex) return t("approval.export.invoices", { y: ex[1], q: ex[2], sales: ex[3], costs: ex[4] });
  return scrub(item.preview);
}

// Whatever else arrives: never show a folder path, only the file or folder name.
const scrub = (s) => String(s || "").replace(/(?:[A-Za-z]:)?[\\/](?:[^\s\\/]+[\\/])+([^\s\\/]+)/g, "$1");

export function approvalCard(item, done) {
  const approve = button(t("approval.approve"), { kind: "primary" });
  const reject = button(t("approval.reject"), { kind: "quiet" });
  const card = h("div", { class: "approval" }, h("p", { text: summary(item) }), h("div", { class: "row" }, approve, reject));
  const act = async (path, body, ok) => {
    approve.disabled = reject.disabled = true;
    try {
      const r = await post(`approvals/${item.id}/${path}`, body);
      toast(r.ok === false ? t("approval.failed") : ok);
      done();
    } catch { approve.disabled = reject.disabled = false; toast(t("err.other.title")); }
  };
  approve.addEventListener("click", () => act("approve", { hash: item.payload_hash.slice(0, 12) }, t("approval.done")));
  reject.addEventListener("click", () => act("reject", {}, t("approval.rejected")));
  return card;
}
