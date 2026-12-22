// Which modules are on comes from the server (GET /api/modules, changed with PATCH). The engine the person says they use
// only shapes the page and is shared by all their devices (GET/PATCH /api/engine), with a copy in this browser; the providers
// the server really has are set up on the computer.
import { get, patch } from "./api.js";

const ENGINES = ["chatgpt", "claude_cli", "ollama", "openai"];
let modules = {};

const read = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* ignore */ } };

export async function load() {
  try { modules = await get("modules"); } catch { /* an older server: assistant only */ }
  try {
    const { engine: saved } = await get("engine");
    if (saved) write("hb-engine", saved);
    else if (read("hb-engine")) await patch("engine", { engine: read("hb-engine") });
  } catch { /* keep this browser's copy */ }
}
export const names = () => Object.keys(modules);
export const has = (name) => modules[name] === true;
export const studio = () => has("studio");
export const canStudio = () => "studio" in modules;
export async function setModule(name, on) {
  modules = await patch("modules", { [name]: on });
}
export const engines = () => ENGINES;
export const engine = () => read("hb-engine");
export const hasEngine = () => engine() && engine() !== "none";
export const chosen = () => Boolean(read("hb-engine"));
export const setEngine = async (v) => {
  write("hb-engine", v);
  try { await patch("engine", { engine: v }); } catch { /* this browser keeps it */ }
};
// One screen is on when it needs no module, or the module it needs is switched on.
export const on = (screen) => !screen.needs || has(screen.needs);
