let currentProject;
let hubRevision = 0,
  projectRevision = 0;
let dueRequest = null;
async function showDue() {
  const session = value("session") || "default";
  if (dueRequest) dueRequest.abort();
  const controller = new AbortController();
  dueRequest = controller;
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Pi": "1" },
      signal: controller.signal,
      body: JSON.stringify({ session, action: "due" }),
    });
    const d = await response.json();
    if (
      !response.ok ||
      d.error ||
      dueRequest !== controller ||
      session !== (value("session") || "default")
    )
      return;
    $("due").hidden = !d.due.length;
    $("due").textContent =
      "Reminders due\n" +
      d.due.join("\n") +
      "\nOpen Tasks & notes to mark them complete.";
  } catch (e) {
    /* Reminder availability must not delay or replace a chat answer. */
  } finally {
    clearTimeout(timeout);
    if (dueRequest === controller) dueRequest = null;
  }
}
function projectView(d) {
  currentProject = d;
  $("overview").textContent = d.summary;
  $("taskList").replaceChildren();
  if (!d.tasks.length)
    $("taskList").append(
      make("p", "No tasks yet. Add a date to schedule a reminder."),
    );
  for (const [id, body, due, done] of d.tasks) {
    const line = make("article", undefined, "row"),
      box = make("input");
    box.type = "checkbox";
    box.checked = !!done;
    box.onchange = () => {
      box.disabled = true;
      projectRequest("toggleTask", { id, done: box.checked }).finally(() => { box.disabled = false; });
    };
    const label = make("span", body);
    if (done) label.style.textDecoration = "line-through";
    line.append(box, label, make("small", due || "#" + id));
    $("taskList").append(line);
  }
  $("entryList").replaceChildren();
  const table = value("entryType");
  for (const [title, body] of d.entries[table]) {
    const item = make("article");
    item.append(
      make("b", title),
      make("pre", body),
      button("Edit", () => {
        $("entryTitle").value = title;
        $("entryBody").value = body;
        $("entryBody").focus();
      }),
      button("Remove", () => projectRequest("removeEntry", { table, title })),
    );
    $("entryList").append(item);
  }
  $("turnList").replaceChildren();
  if (!d.results.length)
    $("turnList").append(make("p", "No matching conversations."));
  for (const [id, q, a] of d.results) {
    const item = make("article");
    item.append(
      make("b", q),
      make("pre", a),
      button("Remove turn", () => projectRequest("removeTurn", { id })),
    );
    $("turnList").append(item);
  }
}
async function projectRequest(action = "project", params = {}) {
  const session = sessionName(),
    revision = ++projectRevision,
    section = hubRevision;
  const current = () =>
    revision === projectRevision &&
    section === hubRevision &&
    session === sessionName() &&
    $("hub").open;
  $("hubMessage").textContent = "";
  try {
    const d = await apiRequest(action, {
      session,
      query: value("query"),
      ...params,
    });
    if (!current()) return;
    if (action === "backup") {
      const link = make("a");
      link.download = "grove-project.json";
      link.href = URL.createObjectURL(
        new Blob([JSON.stringify(d)], { type: "application/json" }),
      );
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 2000);
      return;
    }
    if (action === "restore") {
      $("session").value = params.session;
      $("projectTitle").textContent = params.session;
      $("hubMessage").textContent =
        "Restored. You are now using " + params.session;
    }
    projectView(d);
    if (
      action === "addTask" &&
      value("taskText") === params.body &&
      value("taskDate") === params.due
    )
      $("taskText").value = $("taskDate").value = "";
    if (
      action === "saveEntry" &&
      value("entryType") === params.table &&
      value("entryTitle") === params.title &&
      value("entryBody") === params.body
    )
      $("entryTitle").value = $("entryBody").value = "";
    if (["restore", "removeTurn"].includes(action)) await run("history");
    if (["toggleTask", "addTask"].includes(action)) void showDue();
  } catch (e) {
    if (current()) $("hubMessage").textContent = e.message;
  }
}
$("createTask").onclick = () =>
  projectRequest("addTask", {
    body: value("taskText"),
    due: value("taskDate"),
  });
$("findTurn").onclick = () => projectRequest();
$("query").onkeydown = (e) => {
  if (e.key === "Enter") projectRequest();
};
$("entryType").onchange = () => {
  $("entryTitle").value = $("entryBody").value = "";
  if (currentProject) projectView(currentProject);
};
$("saveEntry").onclick = () =>
  projectRequest("saveEntry", {
    table: value("entryType"),
    title: value("entryTitle"),
    body: value("entryBody"),
  });
$("backup").onclick = () => projectRequest("backup");
$("restore").onclick = async () => {
  try {
    const file = $("restoreFile").files[0],
      session = value("restoreName").trim();
    if (!file || !session) throw Error("Choose a backup and enter a new name");
    await projectRequest("restore", {
      session,
      data: JSON.parse(await file.text()),
    });
  } catch (e) {
    $("hubMessage").textContent = e.message;
  }
};
const samples = [];
let lastDeviceStatus = null;
function plotDevice(s) {
  const mem = s.memory_mib;
  samples.push([
    s.load,
    mem.MemTotal > 0 ? 100 * (1 - mem.MemAvailable / mem.MemTotal) : null,
    s.temperature,
  ]);
  if (samples.length > 120) samples.shift();
  lastDeviceStatus = s;
  if ($("hub").open && !$("healthTab").hidden) renderDevice(s);
}
function renderDevice(s) {
  $("charts").replaceChildren();
  const curves = [
    ["CPU load · 1 min", "", samples.map((r) => r[0])],
    ["RAM used", "%", samples.map((r) => r[1])],
    ["Temperature", " °C", samples.map((r) => r[2])],
    ["Request time", " ms", s.requests],
  ];
  for (const [label, unit, values] of curves) {
    const card = make("article");
    card.append(make("p", label));
    const vals = values.filter(Number.isFinite);
    card.append(
      make("b", vals.length ? Number(vals.at(-1).toFixed(2)) + unit : "—"),
    );
    if (vals.length) {
      const ns = "http://www.w3.org/2000/svg",
        svg = document.createElementNS(ns, "svg"),
        path = document.createElementNS(ns, "polyline");
      svg.setAttribute("viewBox", "0 0 200 44");
      const max = Math.max(1, ...vals);
      path.setAttribute(
        "points",
        vals
          .map(
            (n, i) =>
              `${(i * 200) / Math.max(vals.length - 1, 1)},${42 - (40 * n) / max}`,
          )
          .join(" "),
      );
      path.setAttribute("stroke", "#31835d");
      path.setAttribute("stroke-width", 2);
      path.setAttribute("fill", "none");
      svg.append(path);
      card.append(svg);
    }
    $("charts").append(card);
  }
  $("processInfo").textContent =
    `Model: ${s.resident || "None loaded"} · Server: ${s.server_mib ?? "—"} MiB · Native worker: ${s.worker_mib ?? "—"} MiB\nLast ${samples.length} dashboard samples and ${s.requests.length} requests.`;
}
async function tab(id) {
  const revision = ++hubRevision;
  $("hubMessage").textContent = "";
  const device = id === "healthTab";
  $("hubTitle").textContent = device
    ? "System · device health"
    : "Workspace · tasks, notes & history";
  $("workspaceScope").hidden = device;
  $("systemScope").hidden = !device;

  for (const b of document.querySelectorAll("#hub nav button")) {
    const active = b.dataset.tab === id;
    b.setAttribute("aria-pressed", active);
    $(b.dataset.tab).hidden = !active;
  }
  if (id === "healthTab") {
    if (lastDeviceStatus) renderDevice(lastDeviceStatus);
    try {
      const checks = await requestJSON("/diagnostics");
      if (revision !== hubRevision || !$("hub").open) return;
      $("checks").replaceChildren();
      for (const [name, result] of Object.entries(checks)) {
        const line = make("div", undefined, "row");
        line.append(make("span", name), make("strong", result));
        $("checks").append(line);
      }
    } catch (e) {
      if (revision === hubRevision && $("hub").open)
        $("hubMessage").textContent = e.message;
    }
  } else if (["boardTab", "memoryTab", "historyTab"].includes(id)) {
    await projectRequest();
  }
}
for (const b of document.querySelectorAll("#hub nav button"))
  b.onclick = () => tab(b.dataset.tab);
$("hub").addEventListener("close", () => {
  // A queued close event can arrive after the dialog has already reopened.
  if (!$("hub").open) {
    hubRevision++;
    projectRevision++;
  }
});
function openHub(id) {
  enableDialogStyles();
  currentProject = null;
  // Do not show the previous workspace's records while fresh data is loading.
  for (const target of ["overview", "taskList", "entryList", "turnList"])
    $(target).replaceChildren();
  $("projectTitle").textContent = sessionName();
  for (const key of [
    "entryTitle",
    "entryBody",
    "query",
    "taskText",
    "taskDate",
    "restoreName",
    "restoreFile",
  ])
    $(key).value = "";
  $("hub").showModal();
  tab(id);
}
$("openProject").onclick = () => openHub("boardTab");
$("openDevice").onclick = () => openHub("healthTab");
