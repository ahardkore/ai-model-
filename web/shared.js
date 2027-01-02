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
  "icmStatus",
  "icmRead",
  "icmWorkspaceList",
  "icmWorkspaceStatus",
  "icmWorkspaceBrief",
  "icmSystemMap",
  "icmWorkspaceAudit",
  "icmQuotes",
  "icmViz",
  "icmMeasure",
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
// Push wake-ups (push_events.py): the server streams revision events on a
// side port (8081); job polling waits on these instead of pure timers.
// When push is unreachable (single-port deployments, previews), the
// existing timeouts remain the fallback and behavior is unchanged.
const pushWaiters = new Set();
function wakePushWaiters() {
  for (const wake of [...pushWaiters]) {
    pushWaiters.delete(wake);
    wake();
  }
}
function waitForPush(ms) {
  return new Promise((resolve) => {
    if (!(ms > 0)) {
      resolve();
      return;
    }
    const wake = () => {
      clearTimeout(timer);
      resolve();
    };
    const timer = setTimeout(() => {
      pushWaiters.delete(wake);
      resolve();
    }, ms);
    pushWaiters.add(wake);
  });
}
function startPush() {
  if (typeof EventSource === "undefined") return;
  let source;
  try {
    source = new EventSource(
      `${location.protocol}//${location.hostname}:8081/events`,
    );
  } catch {
    return;
  }
  source.onmessage = () => wakePushWaiters();
  // onerror needs no handling: EventSource retries by itself, and the
  // polling timeouts remain correct without push.
}
startPush();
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
