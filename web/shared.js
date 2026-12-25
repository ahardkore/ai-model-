/* Shared DOM, JSON API and file-download primitives. No feature startup. */
const $ = (id) => document.getElementById(id),
  value = (id) => $(id).value;
const sessionName = () => value("session") || "default";
function make(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function button(title, callback) {
  const el = make("button", title);
  el.onclick = callback;
  return el;
}
// Deadlines cover response-body parsing too. Never retry mutations here.
async function requestJSON(
  url,
  options = {},
  timeoutMs = 15000,
  allowJobError = false,
) {
  const controller = new AbortController(),
    external = options.signal;
  let timedOut = false;
  const cancel = () => controller.abort();
  if (external?.aborted) cancel();
  else external?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    const response = await fetch(url, {
      ...options,
      signal: controller.signal,
    });
    const result = await response.json();
    if (
      !response.ok ||
      (result?.error && !(allowJobError && result.state === "done"))
    ) {
      const error = new Error(
        result?.error || `Request failed (${response.status}).`,
      );
      error.status = response.status;
      if (result?.routing) error.routing = result.routing;
      error.retryable = [408, 429, 500, 502, 503, 504].includes(
        response.status,
      );
      throw error;
    }
    return result;
  } catch (error) {
    if (timedOut) {
      const timeout = new Error(
        "Request timed out. The operation may still be running; check its status before retrying.",
      );
      timeout.retryable = true;
      throw timeout;
    }
    if (error instanceof TypeError) error.retryable = true;
    throw error;
  } finally {
    clearTimeout(timer);
    external?.removeEventListener("abort", cancel);
  }
}
const readActions = new Set([
  "history",
  "historyPage",
  "chatRoutingProgress",
  "due",
  "project",
  "codeInfo",
  "codeRead",
  "codeFiles",
  "codeRecover",
  "codeInspect",
  "skillInfo",
  "readingExamples",
  "feedback",
]);
async function apiRequest(action, extra = {}, options = {}) {
  return requestJSON(
    "/api",
    {
      method: "POST",
      headers: { "X-Pi": "1" },
      signal: options.signal,
      body: JSON.stringify({ action, session: sessionName(), ...extra }),
    },
    options.timeoutMs ?? (readActions.has(action) ? 15000 : 180000),
    options.allowJobError ?? false,
  );
}
function downloadFile(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// Dialog CSS downloads without blocking the chat shell's first render.
function enableDialogStyles() {
  $("dialogStyles").media = "all";
}
document.addEventListener("click", enableDialogStyles, {
  capture: true,
  once: true,
});
