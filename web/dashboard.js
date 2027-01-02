/* Dashboard behavior. Classic deferred script: existing inline controls use its globals. */
let busy = false;
const presets = {
  Nano: [32, 2, 1, 64, 1],
  Micro: [64, 4, 2, 128, 1],
  Lite: [128, 8, 4, 256, 2],
  Standard: [256, 8, 6, 512, 2],
};
function estimate() {
  const [w, h, l, c, k] = ["width", "heads", "layers", "context", "kv"].map(
    (id) => Number(value(id)),
  );
  const text = value("corpus"),
    vocab =
      (value("encoding") === "char"
        ? new Set(text).size
        : value("encoding") === "byte"
          ? 256
          : 259) + Number(value("merges"));
  const n =
    l * w * w * (5 + (2 * k) / h + ($("modern").checked ? 2 : 0)) +
    ($("rope").checked ? 0 : c * w);
  const info = text
    ? `${[...text].length.toLocaleString()} characters · up to ${(n + 2 * w * vocab).toLocaleString()} parameters · `
    : "Upload text for parameter count · ";
  $("estimate").textContent =
    info +
    `${((8 * l * c * w * k) / h / 1024).toFixed(1)} KiB KV cache · ${((4 * h * l * c * c) / 1048576).toFixed(2)} MiB training attention scores (excludes gradients and other buffers)`;
}
// Build training-only controls on first use, not during chat startup.
let studioControlsInitialized = false;
function initializeStudioControls() {
  if (studioControlsInitialized) return;
  for (const [key, n] of Object.entries({
    steps: 1500,
    width: 32,
    heads: 4,
    layers: 1,
    context: 32,
    merges: 0,
    kv: 4,
  })) {
    let l = document.createElement("label");
    l.textContent = key === "kv" ? "KV heads" : key;
    let i = document.createElement("input");
    i.id = key;
    i.type = "number";
    i.value = n;
    l.append(i);
    $("dims").append(l);
  }
  $("preset").onchange = () => {
    const vals = presets[value("preset")];
    if (!vals) return;
    ["width", "heads", "layers", "context", "kv"].forEach(
      (id, i) => ($(id).value = vals[i]),
    );
    $("modern").checked = $("rope").checked = true;
    estimate();
  };
  for (const id of ["corpus", "dims", "modern", "rope", "encoding"])
    $(id).oninput = () => {
      if (id !== "corpus") $("preset").value = "Custom";
      estimate();
    };
  estimate();
  studioControlsInitialized = true;
  lockDims();
}
function displayName(id, name) {
  const friendly = {
    model: { "Local tools": "Built-in tools" },
    profile: {
      Default: "Everyday",
      Brief: "Short answers",
      "Evidence reader": "Answers from documents",
      "Reference QA": "Short factual answers",
    },
  };
  return friendly[id]?.[name] || name;
}
function options(id, names) {
  const el = $(id),
    old = el.value;
  if (
    JSON.stringify([...el.options].map((o) => o.value)) ===
    JSON.stringify(names)
  )
    return;
  el.replaceChildren(...names.map((n) => new Option(displayName(id, n), n)));
  if (names.includes(old)) el.value = old;
}
function updateChatBadge() {
  $("badge").textContent =
    displayName("model", value("model")) || "Built-in tools";
  if (!busy && value("model") !== "Auto") $("autoProgress").hidden = true;
}
function routingLabel(routing) {
  if (!routing || !Array.isArray(routing.attempts) || !routing.attempts.length) return "";
  const names = routing.attempts.map(row => row?.model).filter(Boolean);
  return "Auto · " + (routing.category || "general") + " · " + names.join(" → ");
}
function routingNote(routing) {
  const label = routingLabel(routing);
  if (!label) return "";
  return label + (typeof routing.selection_reason === "string" && routing.selection_reason ? " · " + routing.selection_reason : "") +
    (routing.switched && typeof routing.handoff_reason === "string" && routing.handoff_reason ? " · Switched; model reported: " + routing.handoff_reason : "");
}
function renderAutoProgress(routing) {
  const label = routingLabel(routing);
  if (!label) return;
  const reason = routing.attempts.find(row => row && ["declined","error","empty"].includes(row.status))?.reason;
  const detail = typeof routing.handoff_reason === "string" && routing.handoff_reason ? "model reported: " + routing.handoff_reason : reason;
  const selection = typeof routing.selection_reason === "string" && routing.selection_reason ? " · " + routing.selection_reason : "";
  $("autoProgress").hidden = false;
  $("autoProgress").textContent = label + selection + (routing.switched && detail ? " · Switched: " + detail : routing.state === "running" ? " · Working…" : "") + (routing.state === "error" ? " · Failed" : "");
}
let routingTimer = null, routingController = null;
function stopRoutingPoll() {
  if (routingTimer) clearTimeout(routingTimer);
  if (routingController) routingController.abort();
  routingTimer = routingController = null;
}
function pollRouting(session, id) {
  stopRoutingPoll();
  const controller = new AbortController(); routingController = controller;
  async function poll() {
    if (controller !== routingController || controller.signal.aborted) return;
    try {
      const data = await apiRequest("chatRoutingProgress", {session, routing_id:id}, {signal:controller.signal, timeoutMs:5000});
      if (controller === routingController && sessionName() === session && data.routing) renderAutoProgress(data.routing);
    } catch (error) { if (controller.signal.aborted) return; }
    if (controller === routingController && !controller.signal.aborted) routingTimer = setTimeout(poll, 1000);
  }
  routingTimer = setTimeout(poll, 400);
}
let records = {},
  trainingPending = false,
  trainingRunning = false;
function lockDims() {
  const inherited = value("baseModel") !== "New model";
  $("rate").disabled = !inherited;
  $("encoding").disabled = inherited;
  for (const id of ["preset", "modern", "rope"])
    $(id).disabled = inherited || !$("demo").hidden;
  for (let i of document.querySelectorAll("#dims input"))
    i.disabled = (inherited || !$("demo").hidden) && i.id !== "steps";
  if (inherited)
    $("estimate").textContent =
      "Architecture inherited. New characters are added to the vocabulary.";
  else if ($("studio").open) estimate();
}
$("baseModel").onchange = lockDims;
function renderStudio(d) {
  $("releaseResident").hidden = !!d.preview;
  $("internetSearch").disabled = !!d.preview;
  trainingRunning = !!d.running;
  $("prepareDocument").disabled = !!d.preview || preparationBusy;
  $("preparationStatus").dataset.preview = d.preview ? "1" : "0";
  $("demo").hidden = !d.preview;
  if (d.details === false) return;
  $("trainingQuality").textContent = d.validation.length
    ? "Lowest validation loss this run: " +
      Math.min(...d.validation.map((p) => p[1])).toFixed(4) +
      ". Prefer its saved -best version; verify factual answers separately."
    : "No validation result yet. Training loss alone cannot establish accuracy.";
  records = d.records;
  options("baseModel", ["New model", ...d.versions]);
  options("other", d.versions);
  $("demo").hidden = !d.preview;
  lockDims();
  $("train").disabled = d.running || trainingPending;
  $("stop").disabled = !d.can_stop;
  $("resume").disabled = d.running || !d.resume;
  $("progress").textContent =
    (d.running
      ? d.can_stop
        ? "Running · "
        : "Running from another dashboard · "
      : "") + (d.last || "No runs yet");
  if (
    !d.running &&
    /^(Training started|Resuming training)/.test(
      $("trainingNotice").textContent,
    )
  )
    $("trainingNotice").textContent =
      "Training is no longer running. Check the progress message and saved versions below.";
  if (d.last) $("log").textContent = $("progress").textContent;
  let m = Math.max(0.01, ...d.losses.concat(d.validation).map((p) => p[1]));
  $("heldout").setAttribute(
    "points",
    d.validation
      .map(
        ([t, v], i) =>
          `${5 + (490 * i) / Math.max(1, d.validation.length - 1)},${85 - (80 * v) / m}`,
      )
      .join(" "),
  );
  $("curve").setAttribute(
    "points",
    d.losses
      .map(
        ([t, v], i) =>
          `${5 + (490 * i) / Math.max(1, d.losses.length - 1)},${85 - (80 * v) / m}`,
      )
      .join(" "),
  );
  options("versions", d.versions);
  $("versions").parentNode.hidden = !d.versions.length;
  $("versions").onchange();
}
$("versions").onchange = () => {
  $("download").href = "/export/" + value("versions");
  $("binary").href = "/native/" + value("versions");
  const r = records[value("versions")];
  $("lineage").textContent = r
    ? `${r.best ? "Best validation snapshot" : "Final export"} · ${r.resumed ? "Resumed · " : ""}Budget: ${r.steps} steps · Base: ${r.parent || "from scratch"} · Rate: ${r.rate} · Validation: ${r.validation_tokens ? "up to " + r.validation_tokens + " sampled tokens" : "full holdout"}`
    : "";
};
$("use").onclick = () => {
  $("model").value = value("versions");
  $("model").onchange();
  $("studio").close();
};
$("openStudio").onclick = () => {
  enableDialogStyles();
  initializeStudioControls();
  $("studio").showModal();
  refresh().finally(scheduleStatus);
};
$("dataset").onchange = async () => {
  const file = $("dataset").files[0];
  if (!file) return;
  if (file.name.toLowerCase().endsWith(".pdf")) {
    await prepareTrainingFile(file);
    return;
  }
  try {
    if (file.size > 1048576)
      throw Error(
        "Choose a training text file no larger than 1 MiB, or split it.",
      );
    $("corpus").value = await file.text();
    $("trainingNotice").textContent =
      "Loaded " + file.name + ". Review the text, then start training.";
    estimate();
  } catch (e) {
    $("trainingNotice").textContent = "Could not read the file: " + e.message;
  }
};
for (const action of ["outline", "digest", "timeline", "conflicts"])
  $(action).onclick = () =>
    run(
      "ask",
      "/" +
        action +
        (["outline", "digest"].includes(action) ? " " + value("volume") : ""),
    );
$("tableAsk").onclick = () =>
  run("ask", "/table " + value("volume") + " " + value("tableQuery"));
$("indexBooks").onclick = () => run("ask", "/indexbooks");
$("embedLibrary").onclick = async () => {
  const status = $("bookResult"),
    session = sessionName();
  status.textContent = "Starting library search training…";
  try {
    const data = await apiRequest("embedLibrary", { session });
    await runAnalysis({ id: data.job, session, type: "embed" });
  } catch (e) {
    status.textContent = e.message;
  }
};
$("listBooks").onclick = () => run("ask", "/books");
function rememberJob(key, job) {
  try {
    sessionStorage.setItem(key, JSON.stringify(job));
  } catch (e) {}
}
function forgetJob(key) {
  try {
    sessionStorage.removeItem(key);
  } catch (e) {}
}
function savedJob(key) {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "null");
  } catch (e) {
    return null;
  }
}
const pollActions = new Set([
  "bookJob",
  "analysisJob",
  "evaluationJob",
  "chatModelJob",
]);
async function pollJob(action, job, key, onProgress = null) {
  if (!pollActions.has(action))
    throw Error("Only job-status checks can be retried.");
  let failures = 0;
  let firstPoll = true;
  while (true) {
    // Poll immediately once so a fast job reports without a dead wait;
    // the push-paced wait only applies between polls.
    if (!firstPoll) {
      await waitForPush(
        Math.max(
          document.hidden ? 15000 : 2000,
          failures ? Math.min(30000, 2000 * 2 ** failures) : 0,
        ),
      );
    }
    firstPoll = false;
    let result;
    try {
      result = await apiRequest(
        action,
        { session: job.session, job: job.id },
        { timeoutMs: 15000, allowJobError: true },
      );
      failures = 0;
    } catch (error) {
      if (error.message === "Unknown job") forgetJob(key);
      if (error.retryable && ++failures <= 3) continue;
      throw error;
    }
    if (!result || !["running", "done"].includes(result.state))
      throw Error(
        "Invalid job status response. Reconnect to check the same job.",
      );
    if (result.state === "done") {
      forgetJob(key);
      return result;
    }
    if (onProgress) onProgress(result);
  }
}
let currentBookJob = null;
$("cancelBook").onclick = async () => {
  if (!currentBookJob) return;
  try {
    await requestJSON("/api", {
      method: "POST",
      headers: { "X-Pi": "1" },
      body: JSON.stringify({
        action: "cancelBookJob",
        session: currentBookJob.session,
        job: currentBookJob.id,
      }),
    });
  } catch (e) {
    $("bookResult").textContent += "Cancellation failed: " + e.message;
  }
};
$("importBooks").onclick = async () => {
  const files = Array.from($("bookFiles").files),
    status = $("bookResult"),
    session = value("session") || "default";
  if (!files.length) {
    status.textContent = "Choose one or more files first.";
    return;
  }
  $("importBooks").disabled = true;
  status.textContent = "";
  try {
    for (const file of files) {
      status.textContent += `Adding ${file.name}… `;
      let d = await requestJSON(
        "/book",
        {
          method: "POST",
          headers: {
            "X-Pi": "1",
            "X-Session": encodeURIComponent(session),
            "X-Book": encodeURIComponent(file.name),
          },
          body: file,
        },
        150000,
      );
      currentBookJob = { id: d.job, session };
      rememberJob("groveBookJob", currentBookJob);
      $("cancelBook").disabled = false;
      d = await pollJob("bookJob", currentBookJob, "groveBookJob");
      status.textContent += (d.error || d.message) + "\n";
      currentBookJob = null;
      $("cancelBook").disabled = true;
      if (d.error) break;
      if (file === files[files.length - 1])
        status.textContent +=
          "Ready. Enter a question below to find passages, and check the source.\n";
    }
  } catch (e) {
    status.textContent += e.message;
  } finally {
    currentBookJob = null;
    $("cancelBook").disabled = true;
    $("importBooks").disabled = false;
  }
};
let packList = [];
function showPack() {
  const p = packList.find((p) => p.slug === value("packName"));
  if (!p) return;
  $("packInfo").textContent =
    `${p.title} · ${p.rows.toLocaleString()} records · ${p.version} · ${p.license} · ${p.source}`;
  $("packChange").disabled = !p.bundled;
  $("packChange").textContent = p.update
    ? "Update"
    : p.installed
      ? "Remove"
      : "Install";
  $("packSearch").disabled = !p.installed;
}
async function loadPacks(change = false) {
  const name = value("packName"),
    p = packList.find((p) => p.slug === name);
  $("packMsg").textContent = change
    ? "Updating the local index… Large packs can take a minute."
    : "Loading…";
  $("packChange").disabled = true;
  try {
    const data = change
      ? await apiRequest(
          p.installed && !p.update ? "removePack" : "installPack",
          { slug: name },
          { timeoutMs: 300000 },
        )
      : await requestJSON("/packs");
    packList = data;
    $("packName").replaceChildren(
      ...data.map(
        (p) => new Option((p.installed ? "✓ " : "+ ") + p.slug, p.slug),
      ),
    );
    if (data.some((p) => p.slug === name)) $("packName").value = name;
    const installed = data.filter((p) => p.installed);
    $("packTotal").textContent =
      `${installed.length} of ${data.length} installed · ${installed.reduce((n, p) => n + p.rows, 0).toLocaleString()} records`;
    $("packMsg").textContent = change ? "Index updated." : "";
  } catch (e) {
    $("packMsg").textContent = e.message;
  } finally {
    showPack();
  }
}
$("packPanel").ontoggle = () => {
  if ($("packPanel").open) loadPacks();
};
$("packName").onchange = showPack;
$("packChange").onclick = () => loadPacks(true);
$("packInstallAll").onclick = async () => {
  const btn = $("packInstallAll");
  btn.disabled = true;
  $("packMsg").textContent =
    "Downloading all collections into the local index… this can take a few minutes.";
  try {
    const data = await apiRequest("installAllPacks", {}, { timeoutMs: 900000 });
    packList = data.packs;
    $("packName").replaceChildren(
      ...data.packs.map(
        (p) => new Option((p.installed ? "✓ " : "+ ") + p.slug, p.slug),
      ),
    );
    const installed = data.packs.filter((p) => p.installed);
    $("packTotal").textContent =
      `${installed.length} of ${data.packs.length} installed · ${installed.reduce((n, p) => n + p.rows, 0).toLocaleString()} records`;
    const failed = Object.keys(data.errors || {});
    $("packMsg").textContent =
      `Done: ${data.installed.length} installed or updated, ${data.unchanged.length} already current.` +
      (failed.length ? ` Failed: ${failed.join(", ")}.` : "");
  } catch (e) {
    $("packMsg").textContent = e.message;
  } finally {
    btn.disabled = false;
    showPack();
  }
};
$("packAsk").onclick = () => run("ask", "/know " + value("packQ"));
$("packSearch").onclick = () =>
  run("ask", "/know @" + value("packName") + " " + value("packQ"));
const mathExamples = {
  "": "1/3 + 0.25",
  solve: "x^2-5x+6=0",
  verify: "(x+1)^2=x^2+2*x+1",
  simplify: "sin(x)^2+cos(x)^2",
  factor: "x^2-9",
  expand: "(x+2)^3",
  derivative: "x^3",
  integrate: "x^2,0,3",
  limit: "sin(x)/x,0",
  root: "cos(x)-x,1",
  decimal: "sqrt(2)",
  ratio: "12,18",
  distance: "0,0,3,4",
  slope: "0,0,3,4",
  midpoint: "0,0,3,4",
  circle: "3",
  sphere: "3",
  triangle: "3,4",
  hypotenuse: "3,4",
  det: "1,2;3,4",
  inverse: "1,2;3,4",
  transpose: "1,2;3,4",
  rank: "1,2;3,4",
  system: "2,1;1,-1|5,1",
  matmul: "1,2|3;4",
  dot: "1,2|3,4",
  cross: "1,0,0|0,1,0",
  stats: "1,2,3,4",
  choose: "5,2",
  binomial: "5,2,1/2",
};
const chemExamples = {
  mass: "H2O",
  moles: "H2O,36.03 g",
  element: "Fe",
  balance: "Fe + O2 -> Fe2O3",
  molarity: "",
  solute: "",
  solution_volume: "",
  dilution: "",
};
let scienceData;
const stemCatalogModes = new Set([
  "electronics",
  "mechanical",
  "chemistry",
  "biology",
  "programming",
]);
function stemCatalog(mode) {
  return mode === "electronics"
    ? scienceData.electronics || {}
    : scienceData.subjects?.[mode] || {};
}
function stemOptions() {
  if (!scienceData) return;
  const mode = value("stemMode");
  if (stemCatalogModes.has(mode)) {
    $("stemOp").replaceChildren(
      ...Object.entries(stemCatalog(mode)).map(
        ([name, spec]) => new Option(spec.title, name),
      ),
    );
    stemFields();
    return;
  }
  const names =
    mode === "bio"
      ? scienceData.biology
      : Object.keys(
          mode === "math"
            ? mathExamples
            : mode === "chem"
              ? chemExamples
              : ["convert", "word"].includes(mode)
                ? { "": "" }
                : scienceData.formulas,
        );
  $("stemOp").replaceChildren(
    ...names.map((n) => new Option(n || "Expression", n)),
  );
  stemFields();
}
function stemFields() {
  if (!scienceData) return;
  const mode = value("stemMode"),
    op = value("stemOp"),
    spec = scienceData.formulas[op];
  $("stemFields").replaceChildren();
  $("stemFeedback").textContent = "";
  if (stemCatalogModes.has(mode)) {
    const tool = stemCatalog(mode)[op];
    $("stemRun").disabled = !tool;
    $("stemRun").textContent =
      mode === "programming" ? "Inspect (no execution)" : "Calculate";
    $("stemHint").textContent = tool
      ? tool.hint +
        (mode === "electronics"
          ? " Low-voltage estimates only, not circuit safety certification. GPIO is not 5 V tolerant."
          : " Educational tools only; assumptions and limitations apply.")
      : "Subject tools unavailable. Restart Grove and reload to update the catalog.";
    for (const field of tool?.fields || []) {
      const label = document.createElement("label");
      label.append(document.createTextNode(field.label));
      const input = document.createElement(
        ["programming", "biology"].includes(mode) ? "textarea" : "input",
      );
      if (input.tagName === "INPUT") input.type = "text";
      input.maxLength =
        mode === "programming" ? 6000 : mode === "biology" ? 4000 : 200;
      input.value = field.example;
      input.required = true;
      input.oninput = () => input.setCustomValidity("");
      label.append(input);
      $("stemFields").append(label);
    }
    return;
  }
  $("stemRun").disabled = false;
  $("stemHint").textContent = spec
    ? spec.rule + " → " + spec.unit
    : mode === "math"
      ? "Use x, ^ for powers, sin for radians or sind for degrees."
      : mode === "word"
        ? "Experimental: check the inferred expression. One to eight quantities; check the result against /math."
        : mode === "bio"
          ? "Local reference notes."
          : "Edit the example below.";
  $("stemRun").textContent = mode === "bio" ? "Look up" : "Calculate";
  if (mode === "bio") return;
  const fields = spec ? spec.inputs.split(" ") : ["Input:"];
  for (const field of fields) {
    const [key, unit] = field.split(":");
    const label = document.createElement("label");
    label.textContent = key + (unit ? " (" + unit + ")" : "");
    const input = document.createElement("input");
    input.value = spec
      ? "1 " + unit
      : mode === "math"
        ? mathExamples[op]
        : mode === "chem"
          ? chemExamples[op]
          : mode === "word"
            ? "A shop has 8 boxes with 6 pens each. How many pens are there?"
            : "72 km/h to m/s";
    input.required = true;
    input.oninput = () => input.setCustomValidity("");
    label.append(input);
    $("stemFields").append(label);
  }
}
let stemCatalogLoading = null;
function validateStemData(data) {
  const object = (value) =>
    value && typeof value === "object" && !Array.isArray(value);
  if (
    !object(data) ||
    !object(data.formulas) ||
    !Array.isArray(data.biology) ||
    !data.biology.every((name) => typeof name === "string") ||
    !Object.values(data.formulas).every(
      (spec) =>
        object(spec) &&
        [spec.inputs, spec.unit, spec.rule].every(
          (value) => typeof value === "string",
        ),
    )
  )
    throw Error(
      "Invalid tool catalog. Restart Grove and reload, or close and reopen this panel to retry.",
    );
  const catalogs = [data.electronics, ...Object.values(data.subjects || {})];
  for (const catalog of catalogs) {
    if (catalog === undefined) continue;
    if (
      !object(catalog) ||
      Object.keys(catalog).length > 100 ||
      !Object.values(catalog).every(
        (spec) =>
          object(spec) &&
          typeof spec.title === "string" &&
          typeof spec.hint === "string" &&
          Array.isArray(spec.fields) &&
          spec.fields.length <= 16 &&
          spec.fields.every(
            (field) =>
              object(field) &&
              typeof field.label === "string" &&
              typeof field.example === "string",
          ),
      )
    )
      throw Error(
        "Invalid subject catalog. Restart Grove and reload, or close and reopen this panel to retry.",
      );
  }
  return data;
}
$("stemPanel").ontoggle = async () => {
  if (!$("stemPanel").open || scienceData) return;
  $("stemRun").disabled = true;
  try {
    if (!stemCatalogLoading) {
      stemCatalogLoading = requestJSON("/stem")
        .then(validateStemData)
        .finally(() => {
          stemCatalogLoading = null;
        });
    }
    scienceData = await stemCatalogLoading;
    stemOptions();
    $("stemFeedback").textContent = "";
  } catch (e) {
    scienceData = null;
    $("stemRun").disabled = true;
    $("stemFeedback").textContent =
      e.message + " Close and reopen this panel to retry.";
  }
};
$("stemMode").onchange = stemOptions;
$("stemOp").onchange = stemFields;
$("stemRun").onclick = () => {
  if (!scienceData || $("stemRun").disabled) return;
  for (const input of $("stemFields").querySelectorAll("input, textarea")) {
    input.setCustomValidity(
      input.value.trim()
        ? ""
        : "Enter a value, including units where required.",
    );
    if (!input.reportValidity()) {
      $("stemFeedback").textContent =
        "Complete the required fields. Your entered values have not been changed.";
      return;
    }
  }
  $("stemFeedback").textContent = "";
  const mode = value("stemMode"),
    op = value("stemOp"),
    args = [...$("stemFields").querySelectorAll("input, textarea")]
      .map((i) => i.value.trim())
      .join(", ");
  run(
    "ask",
    [
      "/" +
        (["chem", "bio"].includes(mode) || stemCatalogModes.has(mode)
          ? "science"
          : mode),
      mode === "bio" ? "bio" : stemCatalogModes.has(mode) ? mode : "",
      op,
      args,
    ]
      .filter(Boolean)
      .join(" "),
  );
};
$("stemHelp").onclick = () =>
  run(
    "ask",
    stemCatalogModes.has(value("stemMode"))
      ? "/science " + value("stemMode") + " help"
      : "/math help",
  );
$("quiz").onclick = () => run("ask", "/quiz " + value("volume"));
function askEvidence(pasted) {
  const q = value(pasted ? "extractQuery" : "choiceQuestion").trim();
  const body = pasted ? value("passage").trim() : "";
  if (!q || (pasted && !body)) {
    $("err").textContent = pasted
      ? "Enter the passage and a question."
      : "Enter a book question.";
    return;
  }
  if (q.length > 400 || body.length > 32768) {
    $("err").textContent =
      "Use up to 400 question and 32,768 passage characters.";
    return;
  }
  $("profile").value = "Evidence reader";
  run(
    "ask",
    pasted
      ? "Passage: " + body + "\nQuestion: " + q
      : q.endsWith("?")
        ? q
        : q + "?",
  );
}
$("adaptPassage").onclick = () => askEvidence(true);
$("adaptBooks").onclick = () => askEvidence(false);
$("learnAsk").onclick = () => {
  const q = value("learnQuestion").trim();
  if (!q) {
    $("bookResult").textContent = "Enter a question about your material first.";
    $("learnQuestion").focus();
    return;
  }
  if (q.length > 400) {
    $("bookResult").textContent = "Keep your question under 400 characters.";
    return;
  }
  if (busy) {
    $("bookResult").textContent =
      "Please wait for the current answer to finish.";
    return;
  }
  $("bookResult").textContent = "See the conversation above for results.";
  run("ask", "/book " + q);
};
$("openTraining").onclick = () => {
  enableDialogStyles();
  initializeStudioControls();
  $("studio").showModal();
  $("trainingSection").scrollIntoView({ block: "start" });
  $("corpus").focus();
  refresh().finally(scheduleStatus);
};
$("readBooks").onclick = () => {
  const q = value("choiceQuestion").trim();
  if (!q) {
    $("bookResult").textContent = "Enter a question first.";
    return;
  }
  $("bookResult").textContent = "";
  run("ask", "/readbooks " + q);
};
$("bookChoice").onclick = () => {
  const question = value("choiceQuestion").trim();
  const options = value("bookOptions")
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (
    !question ||
    options.length < 2 ||
    options.length > 8 ||
    [question, ...options].some((s) => s.includes("|"))
  ) {
    $("bookResult").textContent =
      "Enter a question and 2–8 choices without the | character.";
    return;
  }
  $("bookResult").textContent = "";
  run("ask", "/bookchoice " + [question, ...options].join(" | "));
};
$("mobileAnswer").onclick = () =>
  run("ask", "/extract20 " + value("passage") + " | " + value("extractQuery"));
$("extractAnswer").onclick = () =>
  run("ask", "/extract " + value("passage") + " | " + value("extractQuery"));
$("studyPassage").onclick = () => {
  if (value("passage").trim()) run("ask", "/study " + value("passage"));
};
$("fromReading").onclick = () => submitStudio("readingExamples");
function showReport(d) {
  const card = $("reportCard");
  card.replaceChildren(
    make(
      "p",
      `${d.passed}/${d.total} exact · ${Math.round(1000 * d.median_seconds)} ms median · ${d.rss_mib} MiB worker RSS`,
    ),
  );
  for (const row of d.results) {
    const item = make(
      "p",
      `${row.passed ? "✓" : "×"} ${row.prompt} → ${row.response || "(empty)"}`,
    );
    card.append(item);
  }
}
function showScores(scores) {
  $("scores").replaceChildren();
  for (const row of scores) {
    const p = document.createElement("p"),
      bar = document.createElement("meter");
    p.textContent =
      row.model + " · " + row.bits_per_byte.toFixed(3) + " bits/byte";
    bar.max = Math.max(0.01, ...scores.map((r) => r.bits_per_byte));
    bar.value = row.bits_per_byte;
    $("scores").append(p, bar);
  }
  $("notice").textContent = "Comparison complete.";
}
let currentAnalysis = null;
for (const id of ["cancelLibraryTraining", "cancelComparison", "cancelIndex"])
  $(id).onclick = async () => {
    if (!currentAnalysis) return;
    try {
      await requestJSON("/api", {
        method: "POST",
        headers: { "X-Pi": "1" },
        body: JSON.stringify({
          action: "cancelAnalysisJob",
          session: currentAnalysis.session,
          job: currentAnalysis.id,
        }),
      });
    } catch (e) {
      $("notice").textContent = e.message;
    }
  };
async function runAnalysis(job, startupReady = null) {
  currentAnalysis = job;
  rememberJob("groveAnalysisJob", job);
  $("embedLibrary").disabled = true;
  $("compare").disabled = true;
  $("index").disabled = true;
  $(
    job.type === "embed"
      ? "cancelLibraryTraining"
      : job.type === "index"
        ? "cancelIndex"
        : "cancelComparison",
  ).disabled = false;
  if (job.type === "embed")
    $("bookResult").textContent = "Training library search…";
  else
    $("notice").textContent =
      job.type === "index" ? "Indexing document…" : "Comparing models…";
  try {
    if (startupReady) await startupReady;
    const d = await pollJob("analysisJob", job, "groveAnalysisJob");
    if (d.error) throw Error(d.error);
    if (job.type === "embed") $("bookResult").textContent = d.message;
    else if (job.type === "index") $("notice").textContent = d.message;
    else showScores(d.scores);
  } finally {
    currentAnalysis = null;
    $("embedLibrary").disabled = false;
    $("compare").disabled = false;
    $("index").disabled = false;
    $("cancelLibraryTraining").disabled = true;
    $("cancelComparison").disabled = true;
    $("cancelIndex").disabled = true;
  }
}
let currentEvaluation = null;
$("cancelEvaluation").onclick = async () => {
  if (!currentEvaluation) return;
  try {
    await requestJSON("/api", {
      method: "POST",
      headers: { "X-Pi": "1" },
      body: JSON.stringify({
        action: "cancelEvaluationJob",
        session: currentEvaluation.session,
        job: currentEvaluation.id,
      }),
    });
  } catch (e) {
    $("notice").textContent = e.message;
  }
};
async function submitStudio(action) {
  if (action === "train") {
    if (trainingPending) return;
    trainingPending = true;
    $("train").disabled = true;
  }
  try {
    let req = {
      action,
      encoding: value("encoding"),
      session: value("session") || "default",
      modern: $("modern").checked,
      rope: $("rope").checked,
    };
    for (let i of document.querySelectorAll("#dims input"))
      req[i.id] = Number(i.value);
    if (action === "evaluate") {
      req.version = value("versions");
      $("reportCard").textContent = "Evaluating…";
      $("evaluate").disabled = true;
    }
    if (action === "compare") {
      if (!$("validation").files.length && !value("validationText").trim())
        throw Error(
          "Choose a validation file or prepare validation text first",
        );
      req.names = [value("versions"), value("other")];
      if (req.names[0] === req.names[1])
        throw Error("Select two different versions");
      req.reference = $("validation").files.length
        ? await $("validation").files[0].text()
        : value("validationText");
    }
    if (action === "train") {
      if (!value("corpus").trim())
        throw Error("Paste training text or choose a file first.");
      if (
        !confirm(
          "Start a new training run? This replaces the checkpoint used to resume the previous run. Saved model versions remain.",
        )
      )
        return;
      req.encoding = value("encoding");
      req.parent = value("baseModel") === "New model" ? "" : value("baseModel");
      req.rate = Number(value("rate"));
      req.content = value("corpus");
      req.validation = $("validation").files.length
        ? await $("validation").files[0].text()
        : value("validationText");
      req.eval_every = Number(value("evalEvery"));
      req.validation_tokens = Number(value("evalTokens"));
      req.checkpoint_every = Number(value("checkpointEvery"));
      req.patience = Number(value("earlyPatience"));
      if (req.patience && !req.validation.trim())
        throw Error(
          "Early stopping needs separate validation text. Prepare a larger document or set patience to 0.",
        );
    }
    if (action === "index") {
      req.semantic = $("semantic").checked;
      let f = $("doc").files[0];
      if (!f) throw Error("Choose a file");
      req.name = f.name;
      req.content = await f.text();
    }
    if (action === "profile") {
      req.name = value("pname").trim();
      req.content = value("instructions");
      if (!req.name) throw Error("Enter a profile name");
    }
    let d = await apiRequest(action, req);
    if (action === "evaluate") {
      currentEvaluation = { id: d.job, session: req.session };
      rememberJob("groveEvaluationJob", currentEvaluation);
      $("cancelEvaluation").disabled = false;
      d = await pollJob(
        "evaluationJob",
        currentEvaluation,
        "groveEvaluationJob",
      );
      if (d.error) throw Error(d.error);
      showReport(d.report);
      return;
    }
    if (action === "readingExamples") {
      if (!d.content)
        throw Error("Study a passage with extractable facts first.");
      $("baseModel").value = "New model";
      $("encoding").value = "chat";
      $("corpus").value = d.content;
      lockDims();
      $("notice").textContent =
        "Learned examples loaded. Train to create a separate neural model.";
      return;
    }
    if (action === "feedback") {
      if (!d.content)
        throw Error("Teach a correction first: /teach question = answer");
      $("corpus").value = [value("corpus"), d.content]
        .filter(Boolean)
        .join("\n\n");
      lockDims();
      $("notice").textContent = "Corrections added to the editor.";
      return;
    }
    if (action === "compare") {
      await runAnalysis({ id: d.job, session: req.session, type: "compare" });
      return;
    }
    if (action === "index") {
      await runAnalysis({ id: d.job, session: req.session, type: "index" });
      return;
    }
    $("notice").textContent =
      action === "index"
        ? "Document indexed."
        : action === "profile"
          ? "Profile saved."
          : "Request received.";
    if (["train", "resume", "stop"].includes(action))
      $("trainingNotice").textContent =
        action === "train"
          ? "Training started. Progress will appear above."
          : action === "resume"
            ? "Resuming training."
            : "Stop requested.";
    await refresh();
    scheduleStatus();
  } catch (e) {
    $("notice").textContent = e.message;
    if (["train", "resume", "stop"].includes(action))
      $("trainingNotice").textContent = e.message;
    if (action === "evaluate") $("reportCard").textContent = e.message;
  } finally {
    if (action === "train") {
      trainingPending = false;
      await refresh();
    }
    if (action === "evaluate") {
      currentEvaluation = null;
      $("evaluate").disabled = false;
      $("cancelEvaluation").disabled = true;
    }
  }
}
const chatModelNames = {
  compact: "Grove Chat · compact", standard: "Grove Chat · standard",
  capable: "Grove Chat · capable", advanced: "Grove Chat · advanced", large: "Grove Chat · large",
  dolphin3: "Grove Chat · Dolphin 3.0 8B",
  qwen25_abliterate_1_5b: "Grove Chat · Qwen2.5 1.5B abliterated",
  llama32_abliterate_1b: "Grove Chat · Llama 3.2 1B abliterated",
  qwen25_coder_05b: "Grove Chat · Qwen2.5-Coder 0.5B abliterated",
  qwen25_coder_1_5b: "Grove Chat · Qwen2.5-Coder 1.5B abliterated",
  qwen25_coder_3b: "Grove Chat · Qwen2.5-Coder 3B abliterated",
  qwen25_coder_7b: "Grove Chat · Qwen2.5-Coder 7B abliterated",
  qwen25_coder_14b: "Grove Chat · Qwen2.5-Coder 14B abliterated",
  qwen3_coder_30b: "Grove Chat · Qwen3-Coder 30B abliterated",
};
const chatModelAdvice = {
  compact: "A starting point for low-memory devices, including Raspberry Pi. Limited reasoning and writing quality.",
  standard: "A step up from compact; needs more RAM and may be slow on Raspberry Pi.",
  capable: "A stronger starting point for general reasoning and coding; allow roughly 4–6 GiB available RAM, depending on context and runtime.",
  advanced: "A stronger option for complex requests; allow roughly 8–12 GiB available RAM. Likely unsuitable for a typical Raspberry Pi.",
  large: "A larger stock Qwen2.5 option; allow roughly 16–24 GiB available RAM. It may be very slow without a suitable GPU or CPU; unsuitable for a typical Raspberry Pi.",
  dolphin3: "Owner-steerable general chat and coding; allow roughly 8–12 GiB available RAM. Likely unsuitable for a typical Raspberry Pi.",
  qwen25_abliterate_1_5b: "Third-party abliterated 1.5B chat option that fits the tight 2 GiB Pi tier — a fast always-on conversation/background model; too weak for unattended autonomy coding. On an ordinary machine allow roughly 2.5–3 GiB available RAM.",
  llama32_abliterate_1b: "Third-party abliterated 1B chat option that fits the tight 2 GiB Pi tier — the fastest always-on chat/background choice here, with a 128K context; too weak for unattended autonomy coding. On an ordinary machine allow roughly 2–3 GiB available RAM.",
  qwen25_coder_05b: "Third-party abliterated coding option small enough for the tight 2 GiB Pi tier. A chat and completion helper only; too weak for unattended autonomy.",
  qwen25_coder_1_5b: "Third-party abliterated coding option that fits the tight 2 GiB Pi tier. Can draft small patches for owner review; not used for unattended autonomy.",
  qwen25_coder_3b: "Third-party abliterated coding option that fits the tight 2 GiB Pi tier and can draft autonomy coding tasks. On an ordinary machine allow roughly 4–6 GiB available RAM.",
  qwen25_coder_7b: "Third-party abliterated coding option; allow roughly 8–12 GiB available RAM. Likely unsuitable for a typical Raspberry Pi.",
  qwen25_coder_14b: "Larger third-party abliterated coding option; allow roughly 16–24 GiB available RAM. It may be slow without a suitable GPU or CPU; unsuitable for a typical Raspberry Pi.",
  qwen3_coder_30b: "Newer third-party abliterated coding option; allow roughly 24–32 GiB available RAM. The 30.5B total / 3.3B active architecture still needs to store model weights; unsuitable for a typical Raspberry Pi.",
};
const stockChatModelSafety = $("chatModelSafety").textContent.trim().replace(/\s+/g, " ");
const abliteratedChatModelSafety = "This third-party abliterated variant is advertised as abliterated to reduce refusals, not as a guarantee of zero refusals or safe output. Grove’s own controls still apply; a model cannot approve risky actions or deployment.";
const chatModelSafety = {
  dolphin3: "Dolphin 3.0 is owner-steerable; the official model is not described as weight-level abliterated and may still refuse requests. Grove’s own controls still apply; a model cannot approve risky actions or deployment.",
  qwen25_abliterate_1_5b: abliteratedChatModelSafety,
  llama32_abliterate_1b: abliteratedChatModelSafety,
  qwen25_coder_05b: abliteratedChatModelSafety,
  qwen25_coder_1_5b: abliteratedChatModelSafety,
  qwen25_coder_3b: abliteratedChatModelSafety,
  qwen25_coder_7b: abliteratedChatModelSafety,
  qwen25_coder_14b: abliteratedChatModelSafety,
  qwen3_coder_30b: abliteratedChatModelSafety,
};
function showChatModelAdvice() {
  const key = value("chatSetupSize"), option = $("chatSetupSize").selectedOptions[0];
  $("chatSetupAdvice").textContent = (chatModelAdvice[key] || "") + " Disk space is not RAM. Model sizes may change; none is guaranteed correct. " +
    (option?.dataset.disk ? "If Grove installs its runtime too, allow at least " + option.dataset.disk + " GiB free in managed storage." : "");
  $("chatModelSafety").textContent = chatModelSafety[key] || stockChatModelSafety;
}
$("chatSetupSize").onchange = showChatModelAdvice;
showChatModelAdvice();
function updateLamqAdvice() {
  const option = $("lamqSetupSize").selectedOptions[0];
  if (option)
    $("lamqSetupAdvice").textContent =
      "Serve it on this machine with: lamq serve " + (option.dataset.repo || "") +
      " --device cuda --port 8080 (install once with pip install 'lookatmyquant[cuda]'). " +
      "Grove only registers the model; the weights run in the lamq process on the GPU, not in Grove's RAM.";
}
function updateLamqSetup(lamq) {
  const section = $("lamqSetupSection");
  if (!section) return;
  const models = lamq && lamq.eligible ? lamq.models || [] : [];
  section.hidden = !(lamq && lamq.eligible && models.length);
  if (section.hidden) return;
  const gpu = (lamq.gpus || []).find((row) => row.capability) || (lamq.gpus || [])[0];
  $("lamqGpuInfo").textContent = gpu
    ? gpu.name + " · compute capability " + gpu.compute_capability + " · " + gpu.vram_gib + " GiB VRAM detected."
    : "";
  const select = $("lamqSetupSize"), previous = select.value;
  select.replaceChildren(
    ...models.map((m) => {
      const option = document.createElement("option");
      option.value = m.served;
      option.textContent =
        m.name.replace("Grove Chat · ", "") + " · needs " + m.min_vram_gib + " GiB+ VRAM";
      option.dataset.repo = m.repo;
      return option;
    }),
  );
  if (previous && [...select.options].some((o) => o.value === previous)) select.value = previous;
  updateLamqAdvice();
}
$("lamqSetupSize").onchange = updateLamqAdvice;
$("lamqSetup").onclick = async () => {
  const lamq_model = value("lamqSetupSize");
  if (!lamq_model || $("lamqSetup").disabled) return;
  if (
    !confirm(
      "Register this LAMQ model in Grove? Grove will not download it; " +
        "run the lamq serve command shown here to serve the weights on the GPU.",
    )
  )
    return;
  $("lamqSetup").disabled = true;
  $("lamqSetupStatus").textContent = "Registering LAMQ model…";
  try {
    const result = await apiRequest("setupLamqModel", {
      lamq_model,
      session: value("session") || "default",
    });
    $("lamqSetupStatus").textContent = result.message;
    await refresh();
    const name = typeof result.model_name === "string" ? result.model_name : null;
    if (name && [...$("model").options].some((o) => o.value === name)) {
      $("model").value = name;
      updateChatBadge();
    }
  } catch (e) {
    $("lamqSetupStatus").textContent = e.message;
  } finally {
    $("lamqSetup").disabled = false;
  }
};
let currentChatSetup = null,
  reconnectChatSetup = null;
function showChatSetupProgress(result) {
  if (result.cancelling) {
    $("chatSetupStatus").textContent =
      "Cancellation requested. Partial data may remain or the download may finish.";
    return;
  }
  const progress = result.progress || {},
    labels = {
      runtime_ready: "Runtime already installed.",
      downloading_runtime: "Downloading Grove runtime",
      verifying_runtime: "Verifying runtime download…",
      extracting_runtime: "Installing runtime files…",
      starting_runtime: "Starting local runtime…",
      downloading_model: "Downloading model",
      registering_model: "Registering model…",
    };
  let text = labels[progress.phase];
  if (!text) return;
  if (["downloading_runtime", "downloading_model"].includes(progress.phase)) {
    if (
      Number.isSafeInteger(progress.completed) &&
      Number.isSafeInteger(progress.total) &&
      progress.total > 0 &&
      progress.completed >= 0 &&
      progress.completed <= progress.total
    ) {
      const mib = (n) => (n / 1048576).toFixed(0);
      text +=
        ": " +
        mib(progress.completed) +
        " / " +
        mib(progress.total) +
        " MiB" +
        (progress.phase === "downloading_model" ? " (current layer)" : "");
    } else text += "…";
  }
  $("chatSetupStatus").textContent = text;
}
async function watchChatSetup(job, startupReady = null) {
  currentChatSetup = job;
  reconnectChatSetup = job;
  $("chatSetupRetry").hidden = true;
  rememberJob("groveChatModelJob", job);
  $("chatSetup").disabled = true;
  $("chatSetupCancel").disabled = false;
  $("chatSetupStatus").textContent =
    "Installing the runtime and downloading the model; this can take a while…";
  try {
    if (startupReady) await startupReady;
    const result = await pollJob(
      "chatModelJob",
      job,
      "groveChatModelJob",
      showChatSetupProgress,
    );
    reconnectChatSetup = null;
    if (result.error) throw Error(result.error);
    $("chatSetupStatus").textContent = result.message;
    await refresh();
    const name = typeof result.model_name === "string" ? result.model_name : chatModelNames[result.model];
    if (name && [...$("model").options].some((o) => o.value === name)) {
      $("model").value = name;
      updateChatBadge();
    }
  } catch (e) {
    if (e.message === "Unknown job") reconnectChatSetup = null;
    $("chatSetupRetry").hidden = !reconnectChatSetup;
    $("chatSetupStatus").textContent =
      e.message +
      (reconnectChatSetup
        ? " Reconnect to check the same download."
        : " A retry cleans up interrupted Grove runtime downloads; Ollama may retain partial model data.");
  } finally {
    currentChatSetup = null;
    $("chatSetup").disabled = !!reconnectChatSetup;
    $("chatSetupCancel").disabled = true;
  }
}
$("chatSetup").onclick = async () => {
  if (currentChatSetup || $("chatSetup").disabled) return;
  const model_size = value("chatSetupSize"),
    session = value("session") || "default",
    option = $("chatSetupSize").selectedOptions[0];
  if (
    !confirm(
      "Download " + (option ? option.textContent.trim() : model_size) +
        " and, if needed, the Grove Ollama runtime (about 2 GB)? If Grove installs the runtime too, allow at least " +
        (option?.dataset.disk || "13") + " GiB free in managed storage. An already running local Ollama service manages its own files and may update the same tag. Disk space does not increase RAM.",
    )
  )
    return;
  $("chatSetup").disabled = true;
  $("chatSetupStatus").textContent = "Starting model setup…";
  try {
    const result = await apiRequest("setupChatModel", { model_size, session });
    await watchChatSetup({ id: result.job, session });
  } catch (e) {
    $("chatSetupStatus").textContent = e.message;
    $("chatSetup").disabled = false;
  }
};
$("chatSetupRetry").onclick = () => {
  if (!currentChatSetup && reconnectChatSetup)
    watchChatSetup(reconnectChatSetup);
};
$("chatSetupCancel").onclick = async () => {
  if (!currentChatSetup) return;
  try {
    await apiRequest("cancelChatModelJob", {
      job: currentChatSetup.id,
      session: currentChatSetup.session,
    });
    $("chatSetupStatus").textContent =
      "Cancellation requested. Partial data may remain or the download may finish.";
  } catch (e) {
    $("chatSetupStatus").textContent = e.message;
  }
};
let preparedTraining = null,
  preparationJob = null,
  preparationBusy = false,
  trainingSourceFile = null;
function preparationControls() {
  for (const id of [
    "prepareDocument",
    "trainingDocument",
    "prepareHeaders",
    "prepareLayout",
    "prepareRejoin",
    "prepareOCR",
  ])
    $(id).disabled =
      preparationBusy || $("preparationStatus").dataset.preview === "1";
  $("cancelPreparation").disabled = !preparationJob || !preparationBusy;
  $("retryPreparation").hidden = !preparationJob || preparationBusy;
  $("usePreparedTraining").disabled = preparationBusy || !preparedTraining;
  $("downloadPreparedTraining").disabled = preparationBusy || !preparedTraining;
}
function showPreparedTraining(data) {
  if (data.error) throw Error(data.error);
  if (
    typeof data.content !== "string" ||
    typeof data.validation !== "string" ||
    !data.report
  )
    throw Error("Invalid preparation result");
  preparedTraining = data;
  const r = data.report;
  $("preparationReview").hidden = false;
  $("preparationSummary").textContent =
    `${r.readable_pages} unique readable / ${r.pages} sections · ${r.train_bytes.toLocaleString()} training bytes · ${r.validation_bytes.toLocaleString()} validation bytes · split by ${r.split} · ${r.duplicate_pages} duplicate pages and ${r.duplicate_paragraphs} duplicate paragraphs removed · ${r.removed_edge_lines} edge lines removed.`;
  $("preparationWarnings").replaceChildren(
    ...r.warnings.map((text) => make("li", text)),
  );
  $("preparationSample").textContent = r.samples
    .map((p) => p.source + "\n" + p.text)
    .join("\n\n");
  $("preparationStatus").textContent =
    "Preparation complete. Review the sample and full dataset before using them. No training has started.";
}
async function watchPreparation(job, startupReady = null) {
  preparationJob = job;
  preparationBusy = true;
  preparationControls();
  rememberJob("grovePreparationJob", job);
  try {
    if (startupReady) await startupReady;
    const result = await pollJob("analysisJob", job, "grovePreparationJob");
    preparationJob = null;
    showPreparedTraining(result);
  } catch (e) {
    if (e.message === "Unknown job") preparationJob = null;
    $("preparationStatus").textContent =
      e.message + (preparationJob ? " Reconnect to check the same job." : "");
  } finally {
    preparationBusy = false;
    preparationControls();
  }
}
async function prepareTrainingFile(file) {
  if (preparationBusy) return;
  if (preparationJob) {
    $("preparationStatus").textContent =
      "Reconnect to the existing preparation before starting another.";
    return;
  }
  if (!file) {
    $("preparationStatus").textContent = "Choose a PDF or document first.";
    return;
  }
  if (file.size > 268435456) {
    $("preparationStatus").textContent =
      "Upload limit is 256 MiB; split the document.";
    return;
  }
  const session = sessionName();
  trainingSourceFile = file;
  preparedTraining = null;
  $("preparationReview").hidden = true;
  preparationBusy = true;
  preparationControls();
  $("preparationStatus").textContent =
    "Uploading and preparing " + file.name + "…";
  try {
    const data = await requestJSON(
      "/prepare-training",
      {
        method: "POST",
        headers: {
          "X-Pi": "1",
          "X-Session": encodeURIComponent(session),
          "X-Book": encodeURIComponent(file.name),
          "X-Layout": $("prepareLayout").checked ? "1" : "0",
          "X-OCR": $("prepareOCR").checked ? "1" : "0",
          "X-Rejoin": $("prepareRejoin").checked ? "1" : "0",
          "X-Keep-Headers": $("prepareHeaders").checked ? "0" : "1",
        },
        body: file,
      },
      150000,
    );
    await watchPreparation({ id: data.job, session });
  } catch (e) {
    $("preparationStatus").textContent = e.message;
  } finally {
    preparationBusy = false;
    preparationControls();
  }
}
$("prepareDocument").onclick = () =>
  prepareTrainingFile($("trainingDocument").files[0]);
$("retryPreparation").onclick = () => {
  if (preparationJob) watchPreparation(preparationJob);
};
$("cancelPreparation").onclick = async () => {
  if (!preparationJob) return;
  try {
    await apiRequest("cancelAnalysisJob", {
      job: preparationJob.id,
      session: preparationJob.session,
    });
    $("preparationStatus").textContent = "Cancellation requested…";
  } catch (e) {
    $("preparationStatus").textContent = e.message;
  }
};
$("usePreparedTraining").onclick = () => {
  if (!preparedTraining) return;
  if (
    (value("corpus").trim() || value("validationText").trim()) &&
    !confirm(
      "Replace the training and validation editors with the reviewed dataset?",
    )
  )
    return;
  $("baseModel").value = "New model";
  $("encoding").value = "byte";
  $("preset").value = value("trainingPlan");
  $("preset").onchange();
  $("corpus").value = preparedTraining.content;
  $("validationText").value = preparedTraining.validation;
  $("validation").value = "";
  $("steps").value = 1000;
  $("merges").value = 0;
  $("evalEvery").value = 100;
  $("evalTokens").value = 4096;
  $("checkpointEvery").value = 500;
  $("earlyPatience").value = preparedTraining.validation ? 3 : 0;
  lockDims();
  $("trainingNotice").textContent =
    "Reviewed text loaded with UTF-8 byte encoding. Edit training/validation if needed, then explicitly start training. Suggested settings are a starting point, not an accuracy guarantee.";
};
$("downloadPreparedTraining").onclick = () => {
  if (preparedTraining)
    downloadFile(
      "grove-prepared-training.json",
      JSON.stringify(
        { format: "grove-training-1", ...preparedTraining },
        null,
        2,
      ),
      "application/json;charset=utf-8",
    );
};
$("trainingCitations").onclick = () => {
  const file = $("trainingDocument").files[0] || trainingSourceFile;
  if (!file) {
    $("preparationStatus").textContent =
      "Choose the original file again to add it for cited answers.";
    return;
  }
  const dt = new DataTransfer();
  dt.items.add(file);
  $("bookFiles").files = dt.files;
  $("studio").close();
  openTool("bookPanel");
  $("bookResult").textContent =
    "File selected. Choose Add material to import it for cited answers; no model weights will be changed.";
};
async function resumeJobs(startupReady = Promise.resolve()) {
  const prep = savedJob("grovePreparationJob");
  if (prep) {
    $("preparationStatus").textContent =
      "Reconnecting to training preparation…";
    watchPreparation(prep, startupReady);
  }
  const chat = savedJob("groveChatModelJob");
  if (chat) watchChatSetup(chat, startupReady);
  const book = savedJob("groveBookJob");
  if (book) {
    currentBookJob = book;
    $("importBooks").disabled = true;
    $("cancelBook").disabled = false;
    $("bookResult").textContent = "Reconnecting to import…";
    startupReady
      .then(() => pollJob("bookJob", book, "groveBookJob"))
      .then((d) => {
        $("bookResult").textContent =
          d.error || d.message || "Import finished.";
      })
      .catch((e) => {
        $("bookResult").textContent = "Could not reconnect: " + e.message;
      })
      .finally(() => {
        currentBookJob = null;
        $("cancelBook").disabled = true;
        $("importBooks").disabled = false;
      });
  }
  const analysis = savedJob("groveAnalysisJob");
  if (analysis) {
    runAnalysis(analysis, startupReady).catch((e) => {
      if (analysis.type === "embed")
        $("bookResult").textContent = "Could not reconnect: " + e.message;
      else $("notice").textContent = "Could not reconnect: " + e.message;
    });
  }
  const evaluation = savedJob("groveEvaluationJob");
  if (evaluation) {
    currentEvaluation = evaluation;
    $("evaluate").disabled = true;
    $("cancelEvaluation").disabled = false;
    $("reportCard").textContent = "Reconnecting to evaluation…";
    startupReady
      .then(() => pollJob("evaluationJob", evaluation, "groveEvaluationJob"))
      .then((d) => {
        if (d.error) throw Error(d.error);
        showReport(d.report);
      })
      .catch((e) => {
        $("reportCard").textContent = "Could not reconnect: " + e.message;
      })
      .finally(() => {
        currentEvaluation = null;
        $("cancelEvaluation").disabled = true;
        $("evaluate").disabled = false;
      });
  }
}
for (let key of [
  "train",
  "resume",
  "stop",
  "index",
  "profileSave",
  "compare",
  "feedback",
  "evaluate",
])
  $(key).onclick = () => submitStudio(key === "profileSave" ? "profile" : key);
let statusTimer;
function scheduleStatus() {
  clearTimeout(statusTimer);
  if (document.hidden) return;
  statusTimer = setTimeout(
    async () => {
      if (!document.hidden) await refresh();
      scheduleStatus();
    },
    $("studio").open && trainingRunning ? 2500 : 15000,
  );
}
document.addEventListener("visibilitychange", () => {
  clearTimeout(statusTimer);
  if (!document.hidden) refresh().finally(scheduleStatus);
});
$("studio").addEventListener("close", scheduleStatus);
let refreshInFlight = null,
  refreshHasDetails = false;
function refresh() {
  if (refreshInFlight && $("studio").open && !refreshHasDetails)
    return refreshInFlight.then(() => refresh());
  if (refreshInFlight) return refreshInFlight;
  refreshHasDetails = $("studio").open;
  refreshInFlight = (async () => {
    const controller = new AbortController(),
      timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const s = await (
        await fetch(refreshHasDetails ? "/status" : "/status?details=0", {
          signal: controller.signal,
        })
      ).json();
      $("online").textContent = "●  Connected";
      for (const key of ["model", "profile"]) {
        const names = s[key + "s"];
        options(key, key === "model" && !names.includes("Auto") ? ["Local tools", "Auto", ...names.filter(name => name !== "Local tools")] : names);
      }
      updateChatBadge();
      updateLamqSetup(s.lamq_cuda);
      document.body.classList.toggle("zero-w", !!s.zero_w);
      const restartNotice = $("restartNotice");
      if (restartNotice) restartNotice.hidden = !s.restart_needed;
      const inboxBadge = $("inboxBadge");
      if (inboxBadge) { const unread = s.inbox_unread || 0; inboxBadge.hidden = !(unread > 0); inboxBadge.textContent = unread; }
      $("board").textContent =
        `${s.board} · ${s.architecture} · ${s.available_cores ?? s.cores} available cores`;
      const { MemTotal: t, MemAvailable: a } = s.memory_mib;
      $("ram").textContent = `${t - a} / ${t} MiB`;
      $("bar").value = t > 0 ? (t - a) / t : 0;
      $("load").textContent = s.load;
      $("temp").textContent =
        s.temperature == null ? "Unavailable" : s.temperature + " °C";
      $("log").textContent = s.training;
      renderStudio(s.studio);
      plotDevice(s);
      $("mic").hidden = !s.mic;
      renderWake(s.wake);
      $("cam").hidden = !s.camera;
      $("voice").hidden = !s.speaker;
    } catch {
      $("online").textContent = "Can’t connect";
    } finally {
      clearTimeout(timeout);
    }
  })().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}
let historyCursor = null,
  historySession = null,
  historyGeneration = 0;
function historyBubbles(turns, routing = []) {
  const fragment = document.createDocumentFragment();
  turns.forEach((pair, turn) => {
    pair.forEach((text, index) => {
      const bubble = document.createElement("div");
      bubble.className = "bubble " + (index ? "" : "user");
      bubble.textContent = text;
      fragment.append(bubble);
      if (index && routing?.[turn] && routingLabel(routing[turn])) fragment.append(make("div", routingNote(routing[turn]), "routing-note"));
    });
  });
  return fragment;
}
$("earlierHistory").onclick = async () => {
  const generation = historyGeneration;
  const session = sessionName(),
    cursor = historyCursor,
    button = $("earlierHistory");
  if (!cursor || historySession !== session || busy) return;
  button.disabled = true;
  try {
    const page = await apiRequest("historyPage", { session, before: cursor });
    if (
      generation !== historyGeneration ||
      sessionName() !== session ||
      historyCursor !== cursor ||
      busy
    )
      return;
    const feed = $("feed"),
      height = feed.scrollHeight,
      top = feed.scrollTop;
    feed.prepend(historyBubbles(page.turns, page.turn_routes));
    feed.scrollTop = top + feed.scrollHeight - height;
    historyCursor = page.before;
    button.hidden = !page.has_more;
  } catch (error) {
    if (generation === historyGeneration && sessionName() === session)
      $("err").textContent = error.message;
  } finally {
    button.disabled = false;
  }
};
// Opt-in wake word. The indicator shows whether the microphone is open, what was
// last heard, and the off switch. "Turn off" releases the microphone at once.
function renderWake(w) {
  const el = $("wake");
  if (!w || !w.enabled) {
    el.hidden = true;
    return;
  }
  el.hidden = false;
  el.dataset.state = w.state;
  const sentence = (t) => (/[.!?]$/.test(t) ? t : t + ".");
  const heard = w.last && w.last.text ? " Last heard: “" + w.last.text + "”" : "";
  const failed = w.last && w.last.error ? " Last question failed: " + sentence(w.last.error) : "";
  const labels = {
    listening: "Listening for the wake word (" + w.model + ").",
    command: "Wake word heard. Listening for your question…",
    paused: "Wake word is off.",
    error: "Wake word stopped: " + sentence(w.reason || "unknown error") + " Turn on to retry.",
    unavailable: "Wake word unavailable: " + sentence(w.reason || "unknown reason"),
    off: "Wake word is off.",
  };
  $("wakeText").textContent = (labels[w.state] || w.state) + heard + failed;
  const listening = w.state === "listening" || w.state === "command";
  const toggle = $("wakeToggle");
  toggle.hidden = w.state === "unavailable";
  toggle.textContent = listening ? "Turn off" : "Turn on";
  toggle.dataset.on = listening ? "false" : "true";
}

async function toggleWake() {
  const toggle = $("wakeToggle");
  toggle.disabled = true;
  try {
    await apiRequest("wakeWord", { on: toggle.dataset.on === "true" });
  } catch (error) {
    $("wakeText").textContent = "Wake word was not changed: " + error.message;
  } finally {
    toggle.disabled = false;
    if (typeof refresh === "function") refresh();
  }
}

async function run(action, text = "") {
  if (busy) return;
  stopRoutingPoll();
  const auto = (action === "ask" || action === "listen") && value("model") === "Auto";
  const routingId = auto ? (globalThis.crypto?.randomUUID?.() || Date.now().toString(36) + "-" + Math.random().toString(36).slice(2)) : null;
  const selectedSession = sessionName();
  if (auto) {
    $("autoProgress").hidden = false;
    $("autoProgress").textContent = "Auto is choosing from your allowed models…";
  } else $("autoProgress").hidden = true;
  historyGeneration++;
  historyCursor = null;
  $("earlierHistory").hidden = true;
  if (action === "history" || action === "clear") {
    $("due").hidden = true;
    if (dueRequest) dueRequest.abort();
  }
  busy = true;
  $("send").disabled = true;
  $("feed").setAttribute("aria-busy", "true");
  $("err").textContent = "";
  $("info").textContent =
    action === "listen" ? "Listening for 5 seconds…" : "Working on it…";
  $("session").disabled = true;
  if (auto) pollRouting(selectedSession, routingId);
  try {
    const d = await apiRequest(action, {
      text,
      session: selectedSession,
      model: value("model"),
      profile: value("profile"),
      speak: $("speak").checked,
      ...(auto ? {routing_id:routingId} : {}),
    });
    const f = $("feed");
    f.replaceChildren();
    if (!d.turns.length) f.append($("welcome").content.cloneNode(true));
    f.append(historyBubbles(d.turns, d.turn_routes));
    historyCursor = d.before ?? null;
    historySession = sessionName();
    $("earlierHistory").hidden = !d.has_more;
    f.scrollTop = f.scrollHeight;
    $("info").textContent =
      action === "ask" ? "Answer ready" : "Ready when you are";
    const latest = d.turn_routes?.[d.turn_routes.length - 1];
    if (d.routing) renderAutoProgress(d.routing);
    else if (action === "history" && latest) renderAutoProgress(latest);
    else if (auto) $("autoProgress").hidden = true;
    const route = d.route || (action === "history" && latest ? routingLabel(latest) : "");
    const selection = (d.routing || (action === "history" ? latest : null))?.selection_reason;
    $("routeDetail").textContent = route
      ? "How Grove answered: " +
        route +
        (typeof selection === "string" && selection ? " · " + selection : "") +
        (d.token_probability == null
          ? ""
          : `. Word-prediction score: ${(100 * d.token_probability).toFixed(1)}%. This does not measure whether an answer is correct.`)
      : "Details will appear after you ask a question.";
    if (action === "ask" && value("text") === text) $("text").value = "";
    void showDue();
  } catch (e) {
    if (auto && e.routing) renderAutoProgress(e.routing);
    else if (auto) $("autoProgress").hidden = true;
    $("err").textContent = e.message;
    $("info").textContent = "Ready when you are";
  } finally {
    stopRoutingPoll();
    busy = false;
    $("send").disabled = false;
    $("feed").setAttribute("aria-busy", "false");
    $("session").disabled = false;
    updateChatBadge();
  }
}
$("releaseResident").onclick = async () => {
  if (
    !confirm(
      "Release loaded local inference and cached speech models? Files and conversations will be kept; the next request may take longer to reload. Ollama is not unloaded by this button.",
    )
  )
    return;
  $("releaseResident").disabled = true;
  $("err").textContent = "";
  try {
    const data = await apiRequest("releaseModel");
    $("info").textContent = data.message;
    await refresh();
  } catch (e) {
    $("err").textContent = e.message;
  } finally {
    $("releaseResident").disabled = false;
  }
};
function openTool(id) {
  const panel = $(id);
  panel.open = true;
  panel.scrollIntoView({ block: "start" });
  panel.querySelector("summary").focus();
}
