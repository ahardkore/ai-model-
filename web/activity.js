/* Read-only experiment observability. No command execution or model thoughts. */
(() => {
  let timer = null, pending = null, generation = 0, signature = "", ownerBusy = false, instructionInitialized = false;
  const dialog = $("activityDialog"), timeline = $("activityTimeline");
  const text = (value) => typeof value === "string" ? value : "";
  function explanation(summary) {
    const list = make("dl", undefined, "activity-summary-fields");
    for (const [field, label] of [["action", "Doing"], ["why", "Why"], ["evidence", "Evidence"], ["uncertainty", "Uncertainty"], ["next", "Next"]]) {
      if (text(summary?.[field])) list.append(make("dt", label), make("dd", summary[field]));
    }
    return list;
  }
  function render(data) {
    if (ownerBusy) return;
    $("clusterSetupControls").disabled = data.state === "disabled";
    $("networkControls").disabled = data.state === "disabled";
    const monitor = data.monitor;
    $("workerMonitorStatus").textContent = monitor && typeof monitor === "object" ?
      `Worker monitoring: ${text(monitor.state) || "unknown"}. ${text(monitor.message)}${Number.isFinite(monitor.last_attempt) ? " Last check: " + new Date(monitor.last_attempt * 1000).toLocaleString() : ""}` :
      "Worker monitoring status is unavailable here.";
    const control = data.owner_control;
    $("autonomyControls").disabled = !control || data.state === "disabled";
    if (control) {
      $("autonomyControlState").textContent = control.paused ?
        "Owner pause is active. No further autonomous step should start after the current operation finishes." :
        "Autonomous experiments are allowed. Deployment still requires approval.";
      if (!instructionInitialized) {
        $("autonomyInstruction").value = text(control.instruction);
        instructionInitialized = true;
      }
    } else $("autonomyControlState").textContent = "Owner controls are unavailable here.";
    const next = JSON.stringify(data);
    if (next === signature) {
      $("activityNotice").textContent = text(data.message) || text(data.error) ||
        "Showing the latest host-wide autonomous experiment. Other chat and tool activity is not included.";
      return;
    }
    signature = next;
    $("activityState").textContent = text(data.state) || "Unknown";
    $("activityStep").textContent = text(data.current_step) || "No recorded step";
    $("activityGoal").textContent = text(data.goal);
    const summary = data.current_summary;
    $("activitySummary").replaceChildren(
      summary && typeof summary === "object" && text(summary.action) ? explanation(summary) :
      make("p", "No progress summary has been recorded for this run. Older reports remain available in the timeline."));
    $("activityFiles").textContent = Array.isArray(data.changed) ? data.changed.filter(x => typeof x === "string").join("\n") : "No file changes recorded yet";
    $("activityEvaluation").textContent = text(data.comparison?.outcome) || "No completed comparison";
    const proposal = data.proposal && typeof data.proposal === "object" ? data.proposal : null;
    $("activityProposal").replaceChildren();
    if (proposal) {
      $("activityProposal").append(make("p", `State: ${text(proposal.state) || "unknown"}. ${text(proposal.error)}`));
      if (typeof proposal.url === "string" && /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/pull\/[1-9]\d*\/?$/.test(proposal.url)) {
        const link = make("a", proposal.draft === false ? "Open pull request" : "Open draft PR"); link.href = proposal.url; link.target = "_blank"; link.rel = "noreferrer";
        $("activityProposal").append(link);
      }
    } else $("activityProposal").append(make("p", data.state === "disabled" ? "Local proposals are unavailable in shared preview." :
      "No draft proposal recorded. Use the owner CLI to prepare one; publishing is opt-in."));
    const growth = data.growth && typeof data.growth === "object" ? data.growth : null;
    const benchmark = growth?.deterministic;
    if (benchmark && Number.isInteger(benchmark.passed) && Number.isInteger(benchmark.total)) {
      const comparison = benchmark.comparison;
      const baseline = !comparison ? "no baseline set" : comparison.comparable === false ? "baseline incompatible" :
        `${Array.isArray(comparison.regressions) ? comparison.regressions.length : 0} baseline regressions`;
      const models = Array.isArray(growth.models) ? growth.models : [];
      const model = models.find(row => Number.isInteger(row?.passed) && Number.isInteger(row?.total));
      $("activityBenchmark").textContent = `Deterministic: ${benchmark.passed}/${benchmark.total}; ${baseline}.` +
        (model ? ` Latest model (${text(model.model)}): ${model.passed}/${model.total}.` : " No model benchmark recorded.");
    } else $("activityBenchmark").textContent = data.state === "disabled" ? "Growth benchmarks are unavailable in shared preview." :
      growth?.unavailable ? "Benchmark history unavailable; inspect local storage." :
      "No benchmark recorded. Run python growth_benchmark.py to measure fixed capabilities.";
    $("activityNotice").textContent = text(data.message) || text(data.error) ||
      "Showing the latest host-wide autonomous experiment. Other chat and tool activity is not included.";
    const open = new Set([...timeline.querySelectorAll("details[open]")].map(el => el.dataset.event));
    const nearEnd = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 60;
    const scroll = timeline.scrollTop;
    timeline.replaceChildren();
    const events = Array.isArray(data.events) ? data.events.slice(-80) : [];
    if (!events.length) timeline.append(make("p", "No recorded events. Activity appears when an experiment starts."));
    events.forEach((event, index) => {
      if (!event || typeof event !== "object") return;
      const card = make("article", undefined, "activity-event");
      const header = make("div", undefined, "activity-event-head");
      header.append(make("span", text(event.stage) || "event", "badge"), make("strong", text(event.title)));
      if (text(event.worker)) header.append(make("span", "Worker: " + event.worker, "badge"));
      if (text(event.time)) {
        const date = new Date(event.time);
        const time = make("time", Number.isNaN(date.getTime()) ? event.time : date.toLocaleTimeString());
        time.dateTime = event.time;
        header.append(time);
      }
      card.append(header);
      if (text(event.detail)) card.append(make("pre", event.detail));
      if (event.summary && typeof event.summary === "object" && text(event.summary.action)) {
        const summaryDetails = make("details");
        summaryDetails.dataset.event = "summary-" + index;
        summaryDetails.open = open.has("summary-" + index);
        summaryDetails.append(make("summary", "Why this step · progress summary"), explanation(event.summary));
        card.append(summaryDetails);
      }
      const command = Array.isArray(event.command) && event.command.every(x => typeof x === "string") ? event.command : [];
      if (command.length || text(event.output)) {
        const details = make("details");
        details.dataset.event = String(index);
        details.open = open.has(String(index));
        details.append(make("summary", "Command & output" + (Number.isInteger(event.status) ? ` · exit ${event.status}` : "")));
        if (command.length) {
          details.append(make("p", "Recorded process arguments — not an interactive shell"));
          details.append(make("pre", command.map(arg => JSON.stringify(arg)).join(" "), "activity-terminal"));
        }
        if (text(event.output)) details.append(make("pre", event.output, "activity-terminal"));
        card.append(details);
      }
      timeline.append(card);
    });
    timeline.scrollTop = nearEnd && $("followActivity").checked ? timeline.scrollHeight : scroll;
  }
  async function refresh() {
    clearTimeout(timer);
    if (!dialog.open || document.hidden || pending) return;
    const version = generation, controller = new AbortController();
    pending = controller;
    $("refreshActivity").disabled = true;
    try {
      const data = await requestJSON("/activity", {signal: controller.signal}, 5000);
      if (version === generation && dialog.open) render(data);
    } catch (error) {
      if (version === generation && dialog.open)
        $("activityNotice").textContent = "Live update unavailable; displayed events may be stale. " + error.message;
    } finally {
      if (pending === controller) pending = null;
      if (version === generation) {
        $("refreshActivity").disabled = false;
        if (dialog.open && !document.hidden && $("followActivity").checked)
          timer = setTimeout(refresh, 2500);
      }
    }
  }
  $("openActivity").onclick = () => {
    enableDialogStyles();
    dialog.showModal();
    instructionInitialized = false;
    generation++;
    signature = "";
    refresh();
  };
  $("closeActivity").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    generation++;
    clearTimeout(timer);
    pending?.abort();
    pending = null;
    $("refreshActivity").disabled = false;
  });
  async function ownerAction(action, params = {}) {
    if (ownerBusy) return;
    ownerBusy = true;
    for (const id of ["pauseAutonomy", "resumeAutonomy", "saveAutonomyInstruction"]) $(id).disabled = true;
    try {
      await apiRequest(action, {session: sessionName(), ...params});
      if (action === "directAutonomy") delete $("autonomyInstruction").dataset.edited;
      $("autonomyControlState").textContent = "Owner control saved. Refreshing status…";
      signature = "";
    } catch (error) {
      $("autonomyControlState").textContent = "Control was not confirmed: " + error.message;
    } finally {
      ownerBusy = false;
      for (const id of ["pauseAutonomy", "resumeAutonomy", "saveAutonomyInstruction"]) $(id).disabled = false;
      refresh();
    }
  }
  $("pauseAutonomy").onclick = () => ownerAction("pauseAutonomy");
  $("resumeAutonomy").onclick = () => ownerAction("resumeAutonomy");
  $("saveAutonomyInstruction").onclick = () => ownerAction("directAutonomy", {instruction: $("autonomyInstruction").value});
  $("autonomyInstruction").oninput = () => { $("autonomyInstruction").dataset.edited = "1"; };
  let enrollment = null;
  $("workerJoinFile").onchange = async () => {
    const file = $("workerJoinFile").files[0];
    enrollment = null;
    $("enrollWorkerButton").disabled = true;
    $("workerJoinModel").replaceChildren(new Option("Keep current inference settings", ""));
    $("workerJoinTests").checked = false;
    $("workerJoinTests").disabled = true;
    if (!file) return;
    try {
      if (file.size > 16384) throw new Error("Enrollment files must be at most 16 KiB.");
      const raw = await file.text();
      if ($("workerJoinFile").files[0] !== file) return;
      const data = JSON.parse(raw);
      if (!data || data.version !== 1 || typeof data.id !== "string" || typeof data.url !== "string")
        throw new Error("Choose the join.json produced on your worker.");
      // Display only public enrollment metadata. Never display the token/certificate.
      $("workerJoinPreview").textContent = `Register ${data.id} at ${data.url}. Verify this is your machine.`;
      if (Array.isArray(data.models)) for (const model of data.models.slice(0, 20))
        if (typeof model === "string") $("workerJoinModel").add(new Option(model, model));
      $("workerJoinTests").disabled = data.test_image_configured !== true;
      enrollment = raw;
      $("enrollWorkerButton").disabled = false;
    } catch (error) {
      $("workerJoinPreview").textContent = "Unable to read enrollment file. " + (error instanceof SyntaxError ? "Invalid JSON." : error.message);
    }
  };
  $("enrollWorkerButton").onclick = async () => {
    if (!enrollment) return;
    const raw = enrollment;
    $("enrollWorkerButton").disabled = true;
    try {
      const result = await apiRequest("enrollWorker", {enrollment: raw, worker_model: $("workerJoinModel").value, use_tests: $("workerJoinTests").checked});
      $("workerJoinStatus").textContent = result.message || "Worker registered. No job was started.";
      enrollment = null;
      $("workerJoinFile").value = "";
      $("workerJoinPreview").textContent = "Private enrollment cleared from this form.";
    } catch (error) {
      $("workerJoinStatus").textContent = "Registration was not confirmed. Inspect local setup before retrying. " + error.message;
      $("enrollWorkerButton").disabled = false;
    }
  };
  $("openNetwork").onclick = () => {
    $("openActivity").click();
    $("networkPanel").open = true;
    $("networkPanel").scrollIntoView({block: "start"});
  };
  $("checkWorkers").onclick = async () => {
    $("checkWorkers").disabled = true;
    $("workerNetworkStatus").textContent = "Checking only registered workers…";
    try {
      const data = await apiRequest("checkWorkers", {}, {timeoutMs: 45000});
      $("registeredWorkers").replaceChildren();
      const mib = value => typeof value === "number" && Number.isFinite(value) ? Math.round(value / 1048576) + " MiB" : "Unknown";
      for (const worker of Array.isArray(data.workers) ? data.workers : []) {
        const card = make("article", undefined, "activity-event");
        card.append(make("h4", `${text(worker.id)} · ${text(worker.state)}`), make("p", text(worker.url)));
        if (worker.problem) card.append(make("p", `${text(worker.problem)}: ${text(worker.message)}`));
        else {
          if (worker.queue_blocked) card.append(make("p", "Queue held: an earlier execution is unknown. Worker-local owner reconciliation is required."));
          if (worker.queue_degraded) card.append(make("p", "Queue state is degraded. Inspect worker storage and local service status."));
          card.append(make("p", `Tests: ${worker.tests ? "available" : "not configured/ready"} · CPUs: ${Number.isInteger(worker.host?.cpus) ? worker.host.cpus : "Unknown"}`));
          card.append(make("p", `RAM available: ${mib(worker.host?.memory_available_bytes)} / total: ${mib(worker.host?.memory_total_bytes)}`));
          card.append(make("p", "Models: " + (Array.isArray(worker.models) && worker.models.length ? worker.models.filter(x => typeof x === "string").join(", ") : "None advertised")));
        }
        $("registeredWorkers").append(card);
      }
      $("workerNetworkStatus").textContent = text(data.message) + (data.checked_at ? " Checked: " + data.checked_at : "");
    } catch (error) {
      $("workerNetworkStatus").textContent = "Check failed; previous results may be stale. " + error.message;
    } finally { $("checkWorkers").disabled = false; }
  };
  $("scanWorkers").onclick = async () => {
    if (!$("workerScanConsent").checked) {
      $("workerScanStatus").textContent = "Confirm that you administer and authorize scanning this range first.";
      return;
    }
    $("scanWorkers").disabled = true;
    $("workerScanStatus").textContent = "Checking the selected range and port…";
    $("workerScanResults").replaceChildren();
    try {
      const data = await apiRequest("scanWorkers", {cidr: $("workerScanRange").value.trim(), port: Number($("workerScanPort").value)}, {timeoutMs: 15000});
      $("workerScanStatus").textContent = `${data.checked ?? 0} addresses checked. ` + text(data.message);
      for (const candidate of Array.isArray(data.candidates) ? data.candidates : [])
        $("workerScanResults").append(make("p", `${text(candidate.address)}:${candidate.port} — open port, identity unverified. Enroll this machine separately if it is yours.`));
      if (!data.candidates?.length) $("workerScanResults").append(make("p", "No open ports found. This does not prove a machine is offline; its firewall or port may differ."));
    } catch (error) { $("workerScanStatus").textContent = "Scan could not complete. " + error.message; }
    finally { $("scanWorkers").disabled = false; }
  };
  $("refreshActivity").onclick = refresh;
  $("followActivity").onchange = () => {
    clearTimeout(timer);
    if ($("followActivity").checked) refresh();
  };
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden && dialog.open && $("followActivity").checked) refresh();
  });
})();
