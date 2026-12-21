// Same-origin JSON client for the documented web API (docs/web-api.md).
export class ApiError extends Error {
  constructor(status) {
    super(`HTTP ${status}`);
    this.status = status;
  }
}

export const bus = new EventTarget();
const HEADERS = { "X-Homebird": "1" };

async function send(method, path, body) {
  const init = { method, credentials: "same-origin", headers: { ...HEADERS } };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch("/api/" + path, init);
  } catch {
    bus.dispatchEvent(new Event("offline"));
    throw new ApiError(0);
  }
  bus.dispatchEvent(new Event("online"));
  if (response.status === 401) bus.dispatchEvent(new Event("unauthorized"));
  if (!response.ok) throw new ApiError(response.status);
  return response;
}

const json = async (method, path, body) => (await send(method, path, body)).json();
export const get = (path) => json("GET", path);
export const post = (path, body = {}) => json("POST", path, body);
export const patch = (path, body) => json("PATCH", path, body);
export const del = (path) => json("DELETE", path);

// One binary block (video upload). Aborting through `signal` throws an AbortError the caller can tell apart.
export async function postBlock(path, blob, signal) {
  let response;
  try {
    response = await fetch("/api/" + path, { method: "POST", credentials: "same-origin", signal, body: blob,
      headers: { ...HEADERS, "Content-Type": "application/octet-stream" } });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    bus.dispatchEvent(new Event("offline"));
    throw new ApiError(0);
  }
  bus.dispatchEvent(new Event("online"));
  if (response.status === 401) bus.dispatchEvent(new Event("unauthorized"));
  if (!response.ok) throw new ApiError(response.status);
  return response.json();
}

// Server-sent events over fetch: start, delta {text}, done {interrupted?}, error {code}.
export async function stream(path, body, on) {
  const response = await send("POST", path, body);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  const frame = (raw) => {
    let name = "message", data = "";
    for (const line of raw.split("\n")) {
      if (line.startsWith("event: ")) name = line.slice(7);
      else if (line.startsWith("data: ")) data += line.slice(6);
    }
    let value = {};
    try { value = JSON.parse(data || "{}"); } catch { /* ignore a broken frame */ }
    on[name]?.(value);
    return name;
  };
  let last = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += value;
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        last = frame(buffer.slice(0, cut));
        buffer = buffer.slice(cut + 2);
      }
    }
  } catch {
    bus.dispatchEvent(new Event("offline"));
  }
  if (last !== "done" && last !== "error") on.error?.({ code: "offline" });
}
