// ChatGPT link state, shared by Today (guide) and Settings. Starting a login is only possible on the computer running Homebird:
// the browser sign-in has to open there.
import { get, post } from "./api.js";

export const onHost = () => location.hostname === "127.0.0.1" || location.hostname === "localhost";
export const status = () => get("chatgpt/status");
export const login = () => post("chatgpt/login");
export const logout = () => post("chatgpt/logout");

// Poll until the server leaves login/logout. Resolves with the final status.
export async function until(tick, ms = 1500, max = 200) {
  for (let i = 0; i < max; i++) {
    const s = await status();
    tick?.(s);
    if (s.state !== "login" && s.state !== "logout") return s;
    await new Promise((r) => setTimeout(r, ms));
  }
  return status();
}
