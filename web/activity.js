/* Read-only experiment observability. No command execution or model thoughts. */
(() => {
  let timer = null, zeroW = false, pending = null, generation = 0, signature = "", ownerBusy = false, instructionInitialized = false, skillBusy = false, skillsSignature = "", downloadPreview = null, downloadingPackage = false, networkPreview = null;
  const dialog = $("activityDialog"), timeline = $("activityTimeline");
  const text = (value) => typeof value === "string" ? value : "";
  const stopReasons = {waiting_for_idle:"dashboard activity returned", disabled:"idle work disabled", activity_unavailable:"dashboard inactivity could not be confirmed", idle_conditions:"idle conditions (older report)", owner_control_unavailable:"owner controls unavailable"};
  function experimentState(data) {
    const state = text(data.state) || "Unknown";
    if (data.state === "yielded" || data.state === "paused") {
      const reason = text(data.stop_reason);
      if (typeof stopReasons[reason] === "string") return state + " · " + stopReasons[reason];
    }
    return state;
  }
  function notice(data) {
    if (text(data.message)) return data.message;
    if (text(data.error)) return data.error;
    if (data.state === "yielded") return "Idle work yielded at a checkpoint; no additional step was started. Recorded evidence is retained.";
    if (data.state === "interrupted" && text(data.recovered_at)) return "The previous experiment was marked interrupted; its recorded evidence is retained.";
    return "Showing the latest host-wide autonomous experiment. Other chat and tool activity is not included.";
  }
  function schedulerStatus(data) {
    if (!data || typeof data !== "object") return "Idle scheduler status is unavailable here.";
    const states = {not_started:"not started", running:"running", completed:"completed", failed:"failed", timed_out:"timed out", interrupted:"interrupted; process status unknown",
      disabled:"disabled", owner_paused:"paused by owner", owner_control_unavailable:"owner controls unavailable; set Pause or Resume explicitly", waiting_for_idle:"waiting for inactivity", daily_budget_used:"daily launch budget used",
      no_eligible_goals:"no enabled goals", needs_model_setup:"a coding model is not available for the selected work", needs_runner_setup:"isolated test runner is not ready", pending_review:"waiting for owner review; unchanged candidates will not rerun",
      configuration_error:"configuration error; inspect local settings and the improvement plan", launch_failed:"launch failed; retry is limited by the cooldown",
      activity_unavailable:"dashboard inactivity could not be confirmed", unavailable:"status unavailable; inspect local state"};
    const state = ((typeof states[data.state] === "string" ? states[data.state] : text(data.state)) || "unknown") +
      (data.state === data.last_exit_state && ["failed", "timed_out"].includes(data.state) && Number.isInteger(data.last_exit_code) ? ` (exit ${data.last_exit_code})` : "");
    const runs = data.budget_invalid === true ? " · launch budget unavailable; no new launches today" : Number.isInteger(data.runs) && data.runs >= 0 ? ` · ${data.runs} launch${data.runs === 1 ? "" : "es"} today` : "";
    const last = data.last_exit_state && data.last_exit_state !== data.state ? ` · Last idle process: ${typeof states[data.last_exit_state] === "string" ? states[data.last_exit_state] : text(data.last_exit_state)}` +
      (Number.isInteger(data.last_exit_code) ? ` (exit ${data.last_exit_code})` : "") : "";
    const failure = data.state !== "launch_failed" && text(data.last_launch_error) ? ` · Last launch failure: ${text(data.last_launch_error)}` : "";
    const retry = ["launch_failed", "needs_runner_setup"].includes(data.state) && Number.isFinite(data.retry_after) ? ` · ${data.state === "needs_runner_setup" ? "Recheck" : "Retry"} no earlier than ${new Date(data.retry_after * 1000).toLocaleTimeString()}` : "";
    return "Idle scheduler: " + state + runs + last + failure + retry + "." + (text(data.message) ? " " + text(data.message) : "");
  }
  function explanation(summary) {
    const list = make("dl", undefined, "activity-summary-fields");
    for (const [field, label] of [["action", "Doing"], ["why", "Why"], ["evidence", "Evidence"], ["uncertainty", "Uncertainty"], ["next", "Next"]]) {
      if (text(summary?.[field])) list.append(make("dt", label), make("dd", summary[field]));
    }
    return list;
  }
  function renderSkills(data) {
    const disabled = data.state === "disabled";
    $("skillControls").disabled = disabled || skillBusy;
    const current = $("skillModel").value;
    const choices = [...$("model").options].filter(option => option.value && !["Auto", "Local tools"].includes(option.value));
    if (JSON.stringify(choices.map(option => option.value)) !== $("skillModel").dataset.options) {
      $("skillModel").replaceChildren(new Option("Choose a configured model", ""));
      for (const option of choices) $("skillModel").append(new Option(option.textContent, option.value));
      $("skillModel").dataset.options = JSON.stringify(choices.map(option => option.value));
      if (choices.some(option => option.value === current)) $("skillModel").value = current;
    }
    $("suggestSkill").disabled = !$("skillModel").value || disabled || skillBusy;
    const skills = data.skills && typeof data.skills === "object" ? data.skills : null;
    if (disabled) { $("skillStatus").textContent = "Skill growth is local-only in shared preview."; return; }
    if (!skills || skills.unavailable) { $("skillStatus").textContent = "Skill history is unavailable; inspect local storage."; return; }
    const fixed = Number.isInteger(skills.fixed) ? skills.fixed : 0, active = Number.isInteger(skills.active) ? skills.active : 0,
      proposed = Number.isInteger(skills.proposed) ? skills.proposed : 0;
    const fixedParts = [];
    if (Number.isInteger(skills.coding_fixed)) fixedParts.push(skills.coding_fixed + " coding");
    if (Number.isInteger(skills.reasoning_fixed)) fixedParts.push(skills.reasoning_fixed + " reasoning");
    if (Number.isInteger(skills.writing_fixed)) fixedParts.push(skills.writing_fixed + " writing");
    if (Number.isInteger(skills.research_fixed)) fixedParts.push(skills.research_fixed + " research");
    if (Number.isInteger(skills.self_maintenance_fixed)) fixedParts.push(skills.self_maintenance_fixed + " self-maintenance");
    const detail = fixedParts.length ? ` (${fixedParts.join(" \u00b7 ")})` : "";
    $("skillStatus").textContent = `${fixed} fixed skills${detail} · ${active} active learned · ${proposed} proposed.`;
    const key = JSON.stringify(skills.skills || []);
    if (key === skillsSignature || skillBusy) return;
    skillsSignature = key;
    $("skillList").replaceChildren();
    const rows = Array.isArray(skills.skills) ? skills.skills : [];
    if (!rows.length) $("skillList").append(make("p", "No learned skills recorded yet. Grove records recurring evidence automatically; no model call is needed for vetted rules."));
    for (const row of rows) {
      if (!row || typeof row.id !== "string") continue;
      const card = make("article", undefined, "activity-event");
      card.append(make("h4", `${text(row.title) || row.id} · ${text(row.status)}`), make("p", text(row.description)),
        make("p", text(row.guidance)), make("p", `${text(row.stage)} · ${text(row.origin)} · ${Number.isInteger(row.observations) ? row.observations : 0} recorded observation${row.observations === 1 ? "" : "s"}`));
      if (row.origin === "evidence" && Number.isInteger(row.threshold)) card.append(make("p", `Vetted rule: ${Number.isInteger(row.days) ? row.days : 0}/${row.threshold} distinct experiment days.`));
      if (Array.isArray(row.signals) && row.signals.length) card.append(make("p", `Signals: ${row.signals.filter(value => typeof value === "string").join(", ")}`));
      if (row.rationale) card.append(make("p", `Rationale: ${text(row.rationale)}`));
      if (row.status === "proposed") {
        card.append(button("Approve", () => skillAction("skillReview", {skill: row.id, decision: "approve"})),
          button("Reject", () => skillAction("skillReview", {skill: row.id, decision: "reject"})));
      } else if (row.status === "active") card.append(button("Disable", () => skillAction("skillReview", {skill: row.id, decision: "disable"})));
      else card.append(button("Approve", () => skillAction("skillReview", {skill: row.id, decision: "approve"})),
        button("Remove", () => skillAction("skillReview", {skill: row.id, decision: "remove"})));
      $("skillList").append(card);
    }
  }
  async function skillAction(action, params) {
    if (skillBusy) return;
    skillBusy = true;
    $("skillControls").disabled = true;
    $("skillMessage").textContent = action === "skillSuggest" ? "Requesting an advisory skill from recorded evidence…" : "Saving owner review…";
    try {
      const result = await apiRequest(action, params);
      $("skillMessage").textContent = action === "skillSuggest" ? (result.skill ? `Proposed: ${text(result.skill.title)}. Owner approval is required.` : "No generalizable skill was proposed.") :
        `Owner review saved: ${text(result.skill?.status) || "unknown"}.`;
      skillsSignature = ""; signature = "";
    } catch (error) { $("skillMessage").textContent = "Skill action was not confirmed: " + error.message; }
    finally { skillBusy = false; $("skillControls").disabled = false; refresh(); }
  }
  function renderDownload(preview) {
    if (preview === downloadPreview) return;
    downloadPreview = preview;
    const link = $("downloadWorkerPackage"), status = $("workerPackageStatus"), setup = $("workerSetupStatus");
    if (preview) {
      link.removeAttribute("href");
      link.removeAttribute("download");
      link.setAttribute("aria-disabled", "true");
      link.tabIndex = -1;
      status.textContent = "Worker package downloads are unavailable in shared preview. Run Grove locally to set up a worker.";
      setup.textContent = "Worker setup is unavailable in shared preview. Run Grove locally to create a setup file.";
      $("workerRunCard").hidden = true;
    } else {
      link.href = "/cluster/worker.zip";
      link.setAttribute("download", "grove-worker.zip");
      link.removeAttribute("aria-disabled");
      link.removeAttribute("tabindex");
      status.textContent = "";
      setup.textContent = "";
    }
  }
  function renderNetwork(preview) {
    if (preview === networkPreview) return;
    networkPreview = preview;
    if (preview) {
      $("workerNetworkStatus").textContent = "Network checks are unavailable in shared preview. Run Grove locally to check registered workers or scan a range you administer.";
      $("workerScanStatus").textContent = "LAN scanning is unavailable in shared preview.";
      $("workerScanResults").replaceChildren();
    } else {
      $("workerNetworkStatus").textContent = "Checks are manual. No jobs are started.";
      $("workerScanStatus").textContent = "";
    }
  }
  function render(data) {
    if (typeof data.zero_w === "boolean") zeroW = data.zero_w;
    if (ownerBusy) return;
    const preview = data.state === "disabled";
    $("clusterSetupControls").disabled = preview;
    const doctor = data.doctor || {};
    $("doctorSummary").textContent = doctor.payload_complete === false
      ? "This Grove folder is incomplete (missing: " + (doctor.payload_missing || []).join(", ") + ")."
      : "Host checklist:";
    $("doctorList").replaceChildren(...(Array.isArray(doctor.recommendations) ? doctor.recommendations : []).map(item => make("li", text(item.message))));
    const inboxData = data.inbox || {items: [], unread: 0};
    $("inboxSummary").textContent = inboxData.unread ? inboxData.unread + " unread item(s) from scheduled Grove work." : "No unread items.";
    $("inboxList").replaceChildren(...(Array.isArray(inboxData.items) ? inboxData.items : []).map(item => {
      const li = make("li", text(item.title), item.read ? undefined : "unread");
      if (item.detail) li.append(document.createTextNode(" \u2014 " + text(item.detail)));
      if (item.at) li.append(document.createTextNode(" (" + text(item.at) + ")"));
      return li;
    }));
    $("markInboxRead").disabled = preview || !(inboxData.unread > 0);
    $("createBackup").disabled = preview;
    $("restoreBackupFile").disabled = preview;
    const selfState = data.self_state || {};
    $("selfSummary").textContent = selfState.exists
      ? "Persistent self-state carried across sessions." + (selfState.updated_at ? " Updated " + text(selfState.updated_at) + "." : "")
        + " " + (selfState.commitments_open || 0) + " open commitment(s), " + (selfState.goals || []).length + " active goal(s)."
      : "No self-state yet \u2014 consolidation creates it on first idle maintenance (or use Consolidate now).";
    $("selfCommitments").replaceChildren(...(selfState.commitments || []).map(c => make("li", text(c.text))));
    $("selfGoals").replaceChildren(...(selfState.goals || []).map(g => {
      const li = make("li", text(g.text) + " [" + text(g.kind) + (g.attempts ? ", tried " + g.attempts : "") + "]");
      for (const [disposition, label] of [["done", "Done"], ["deferred", "Defer"], ["dismissed", "Dismiss"]]) {
        const btn = make("button", label);
        btn.type = "button";
        btn.dataset.goal = g.id;
        btn.dataset.disposition = disposition;
        li.append(document.createTextNode(" "));
        li.append(btn);
      }
      return li;
    }));
    $("selfRepairs").replaceChildren(...(selfState.repairs || []).map(p => {
      const li = make("li", text(p.title) + (p.fixable ? "" : " (manual fix: " + text(p.detail) + ")"));
      if (p.fixable) {
        const btn = make("button", "Apply fix");
        btn.type = "button";
        btn.dataset.fix = p.id;
        li.append(document.createTextNode(" "));
        li.append(btn);
      }
      return li;
    }));
    const subconscious = selfState.subconscious || {};
    const subconsciousSelect = $("selfSubconsciousModel");
    if (subconsciousSelect) {
      const choices = [{value: "auto", label: "Auto (installed small model)"}, {value: "off", label: "Off"}];
      for (const m of (subconscious.available || [])) choices.push({value: m.tag, label: m.name});
      subconsciousSelect.replaceChildren(...choices.map(choice => {
        const option = document.createElement("option");
        option.value = choice.value; option.textContent = choice.label; return option;
      }));
      subconsciousSelect.value = !subconscious.enabled ? "off" : (subconscious.source === "dashboard" && choices.some(c => c.value === subconscious.tag) ? subconscious.tag : "auto");
      subconsciousSelect.disabled = preview;
    }
    const subconsciousStatus = $("selfSubconsciousStatus");
    if (subconsciousStatus) subconsciousStatus.textContent = !subconscious.enabled ? "Off." : subconscious.configured ? "Using " + subconscious.tag + " (" + subconscious.source + ")." : "Not configured \u2014 install Qwen2.5 1.5B or Llama 3.2 1B abliterated above.";
    const drives = selfState.drives || {};
    const coherence = selfState.coherence || {};
    const driveText = ["care", "completion", "curiosity", "coherence"].filter(name => typeof drives[name] === "number").map(name => name + " " + Math.round(drives[name] * 100) + "%").join(" \u00b7 ");
    const vitality = $("selfVitality");
    if (vitality) vitality.textContent = (driveText ? "Drives: " + driveText + ". " : "") + (coherence.status ? "Coherence: " + coherence.status + (coherence.issues && coherence.issues.length ? " \u2014 " + coherence.issues[0] : "") + "." : "");
    $("consolidateSelf").disabled = preview;
    $("addSelfCommitment").disabled = preview;
    $("selfCommitmentText").disabled = preview;
    $("networkControls").disabled = preview;
    renderDownload(preview);
    renderNetwork(preview);
    renderSkills(data);
    $("activityScheduler").textContent = data.state === "disabled" ? "Idle scheduler is unavailable in shared preview." : schedulerStatus(data.scheduler);
    const monitor = data.monitor;
    $("workerMonitorStatus").textContent = monitor && typeof monitor === "object" ?
      `Worker monitoring: ${text(monitor.state) || "unknown"}. ${text(monitor.message)}${Number.isFinite(monitor.last_attempt) ? " Last check: " + new Date(monitor.last_attempt * 1000).toLocaleString() : ""}` :
      "Worker monitoring status is unavailable here.";
    const control = data.owner_control;
    $("autonomyControls").disabled = !control || data.state === "disabled";
    if (control) {
      $("autonomyControlState").textContent = text(control.error) || (control.paused ?
        "Owner pause is active. No further autonomous step should start after the current operation finishes." :
        "Autonomous experiments are allowed. Deployment still requires approval.");
      if (!instructionInitialized) {
        $("autonomyInstruction").value = text(control.instruction);
        instructionInitialized = true;
      }
    } else $("autonomyControlState").textContent = "Owner controls are unavailable here.";
    const next = JSON.stringify(data);
    if (next === signature) {
      $("activityNotice").textContent = notice(data);
      return;
    }
    signature = next;
    $("activityState").textContent = experimentState(data);
    $("activityStep").textContent = text(data.current_step) || "No recorded step";
    $("activityGoal").textContent = text(data.goal);
    const profile = data.model_profile && typeof data.model_profile === "object" ? data.model_profile : {};
    const profileParts = [];
    if (["limited", "general", "specialized"].includes(profile.coding)) profileParts.push(`coding: ${profile.coding}`);
    if (Number.isSafeInteger(profile.min_memory_bytes) && profile.min_memory_bytes > 0) profileParts.push(`RAM floor: ${profile.min_memory_bytes % 1073741824 === 0 ? profile.min_memory_bytes / 1073741824 + " GiB" : Math.ceil(profile.min_memory_bytes / 1048576) + " MiB"}`);
    if (Number.isSafeInteger(profile.context_tokens) && profile.context_tokens > 0) profileParts.push(`context: ${profile.context_tokens.toLocaleString()} tokens`);
    $("activityModel").textContent = text(data.model) ? `Model: ${text(data.model)}` + (text(data.task_kind) ? ` · Task: ${text(data.task_kind)}` : "") + (profileParts.length ? ` · ${profileParts.join(" · ")}` : "") : "";
    const summary = data.current_summary;
    $("activitySummary").replaceChildren(
      summary && typeof summary === "object" && text(summary.action) ? explanation(summary) :
      make("p", "No progress summary has been recorded for this run. Older reports remain available in the timeline."));
    $("activityFiles").textContent = Array.isArray(data.changed) ? data.changed.filter(x => typeof x === "string").join("\n") : "No file changes recorded yet";
    $("activityEvaluation").textContent = text(data.comparison?.outcome) || "No completed comparison";
    const decision = data.decision && typeof data.decision === "object" ? data.decision : null;
    if (decision && (text(decision.action) || text(decision.guidance))) {
      const action = text(decision.action), reason = text(decision.reason).replace(/_/g, " ");
      const baseline = text(decision.baseline?.kind).replace(/_/g, " "), candidate = text(decision.candidate?.kind).replace(/_/g, " ");
      $("activityDecision").textContent = [action ? `Decision: ${action}${reason ? " · " + reason : ""}` : "Decision recorded",
        text(decision.guidance), baseline ? `Baseline: ${baseline}${candidate ? " · Candidate: " + candidate : ""}` : ""]
        .filter(Boolean).map(value => /[.!?]$/.test(value) ? value : value + ".").join(" ");
    } else $("activityDecision").textContent = "";
    const policy = [];
    if (text(data.task_type)) policy.push(`Workflow: ${data.task_type.replace(/_/g, " ")}${text(data.test_mode) ? " · " + data.test_mode : ""}.`);
    const checkpoint = data.checkpoint;
    if (checkpoint && typeof checkpoint === "object") {
      if (Array.isArray(checkpoint.completed) && checkpoint.completed.length) policy.push(`Checkpoint stages: ${checkpoint.completed.filter(x => typeof x === "string").join(", ")}.`);
      if (Array.isArray(checkpoint.reused) && checkpoint.reused.length) policy.push(`Reused: ${checkpoint.reused.filter(x => typeof x === "string").join(", ")}.`);
      if (checkpoint.inflight && text(checkpoint.inflight.stage)) policy.push(`In flight: ${checkpoint.inflight.stage}; inspect before replay.`);
      else if (checkpoint.resumable === true) policy.push("Safe checkpoint available when source and test environment match and no process is active.");
    }
    for (const phase of ["baseline", "candidate"]) {
      const state = text(data.flakiness?.[phase]?.state);
      if (state) policy.push(`${phase[0].toUpperCase() + phase.slice(1)} stability: ${state.replace(/_/g, " ")}.`);
    }
    if (text(data.heldout?.state)) policy.push(`Held-out: ${data.heldout.state.replace(/_/g, " ")}; model-visible context excludes these tests.`);
    if (Number.isInteger(data.diff_stats?.total)) policy.push(`Diff: ${data.diff_stats.total} changed lines.`);
    if (data.safety?.requires_owner_permission === true) policy.push("New risky Python calls require owner review.");
    if (data.reference_integrity?.checked === true) policy.push(data.reference_integrity.changed?.length ? "Reference integrity: changed; do not trust this candidate." : "Reference integrity: unchanged.");
    if (Array.isArray(data.acceptance_checks) && data.acceptance_checks.length) policy.push(`Acceptance: ${data.acceptance_checks.filter(row => row.state === "met").length}/${data.acceptance_checks.length} met.`);
    if (Array.isArray(data.workflow_checks?.issues) && data.workflow_checks.issues.length) policy.push(`Workflow issues: ${data.workflow_checks.issues.length}.`);
    $("activityPolicy").textContent = policy.length ? policy.join(" ") : "No bounded policy details recorded.";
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
    $("activityNotice").textContent = notice(data);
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
          timer = setTimeout(refresh, zeroW ? 30000 : 2500);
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
  $("skillModel").onchange = () => { $("suggestSkill").disabled = !$("skillModel").value || skillBusy; };
  $("suggestSkill").onclick = () => skillAction("skillSuggest", {model: $("skillModel").value});
  $("downloadWorkerPackage").onclick = async (event) => {
    const link = event.currentTarget, url = link.getAttribute("href");
    if (!url || downloadingPackage) { event.preventDefault(); return; }
    event.preventDefault();
    downloadingPackage = true;
    link.setAttribute("aria-busy", "true");
    const status = $("workerPackageStatus");
    status.textContent = "Preparing worker package…";
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 60000);
    try {
      const response = await fetch(url, {signal: controller.signal});
      if (!response.ok) {
        let message = `Download failed (${response.status}).`;
        try {
          const result = await response.json();
          if (result && typeof result.error === "string") message = result.error;
        } catch (_) {}
        throw new Error(message);
      }
      const objectUrl = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = link.getAttribute("download") || "grove-worker.zip";
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
      status.textContent = "Worker source package downloaded. See Advanced above for manual setup.";
    } catch (error) {
      status.textContent = "Worker package download did not complete. " +
        (error.name === "AbortError" ? "Request timed out. The dashboard may be busy; wait and retry."
          : error.message + " Check that the dashboard is reachable, then retry.");
    } finally {
      clearTimeout(timer);
      downloadingPackage = false;
      link.removeAttribute("aria-busy");
    }
  };
  // Native (.grove) workers run inference only; the server rejects a test
  // image for them, so the guided form disables and omits that field
  // instead of letting every download attempt fail with a 400.
  $("workerSetupBackend").onchange = () => {
    const native = $("workerSetupBackend").value === "native";
    $("workerSetupImage").disabled = native;
    if (native) $("workerSetupImage").value = "";
    $("workerSetupModel").placeholder = native ? "tiny 3b (required for native)" : "qwen3:8b";
  };
  $("prepareWorkerSetup").onclick = async () => {
    if (downloadingPackage) return;
    const button = $("prepareWorkerSetup"), status = $("workerSetupStatus");
    const params = new URLSearchParams();
    params.set("id", value("workerSetupId").trim());
    params.set("host", value("workerSetupHost").trim());
    params.set("port", value("workerSetupPort").trim() || "8091");
    params.set("backend", value("workerSetupBackend"));
    if (value("workerSetupModel").trim()) params.set("model", value("workerSetupModel").trim());
    if (params.get("backend") !== "native" && value("workerSetupImage").trim())
      params.set("test_image", value("workerSetupImage").trim());
    params.set("start", $("workerSetupStart").checked ? "1" : "0");
    downloadingPackage = true;
    button.disabled = true;
    status.textContent = "Creating worker setup file…";
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 60000);
    try {
      const response = await fetch("/cluster/worker-setup.sh?" + params.toString(), {signal: controller.signal});
      if (!response.ok) {
        let message = `Setup file could not be prepared (${response.status}).`;
        try {
          const result = await response.json();
          if (result && typeof result.error === "string") message = result.error;
        } catch (_) {}
        throw new Error(message);
      }
      const filename = "grove-worker-" + params.get("id") + ".sh";
      const objectUrl = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
      $("workerPackageName").textContent = filename;
      $("workerRunCommand").textContent = "cd ~ && sh " + filename;
      $("workerRunHint").innerHTML = "That is the only command. It copies the worker files into <code>grove-worker-" +
        params.get("id") + "</code> in the Pi's Home folder, writes the worker's identity files, and starts the service. Nothing is downloaded and no Python is installed.";
      $("workerRunCard").hidden = false;
      status.textContent = "Setup file downloaded. Follow the three steps under “Run it on the Pi”.";
    } catch (error) {
      status.textContent = "Worker setup file was not created. " +
        (error.name === "AbortError" ? "Request timed out. The dashboard may be busy; wait and retry."
          : error.message + " Check that the dashboard is reachable, then retry.");
    } finally {
      clearTimeout(timer);
      downloadingPackage = false;
      button.disabled = false;
    }
  };
  $("copyWorkerCommand").onclick = async () => {
    const status = $("workerSetupStatus"), command = $("workerRunCommand").textContent;
    try {
      await navigator.clipboard.writeText(command);
      status.textContent = "Command copied. Paste it into the Pi's Terminal and press Enter.";
    } catch (_) {
      const range = document.createRange();
      range.selectNodeContents($("workerRunCommand"));
      const selection = window.getSelection();
      selection.removeAllRanges(); selection.addRange(range);
      status.textContent = "Select the command above and copy it, then paste into the Pi's Terminal.";
    }
  };
  let enrollment = null;
  function applyEnrollment(raw, quiet) {
    enrollment = null;
    $("enrollWorkerButton").disabled = true;
    $("workerJoinModel").replaceChildren(new Option("Keep current inference settings", ""));
    $("workerJoinTests").checked = false;
    $("workerJoinTests").disabled = true;
    if (!raw) { $("workerJoinPreview").textContent = "No enrollment selected. Credentials are never displayed or sent to a model."; return; }
    try {
      if (new TextEncoder().encode(raw).length > 16384) throw new Error("Enrollment files must be at most 16 KiB.");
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
      $("workerJoinPreview").textContent = quiet
        ? "Checking enrollment…"
        : "Unable to read enrollment. " + (error instanceof SyntaxError ? "Invalid JSON." : error.message);
    }
  }
  $("workerJoinFile").onchange = async () => {
    const file = $("workerJoinFile").files[0];
    if (file) $("workerJoinText").value = "";
    if (!file) { applyEnrollment(""); return; }
    try { applyEnrollment(await file.text()); }
    catch (error) { $("workerJoinPreview").textContent = "Unable to read enrollment file. " + error.message; }
  };
  $("workerJoinText").oninput = () => {
    const raw = $("workerJoinText").value.trim();
    if (raw) $("workerJoinFile").value = "";
    applyEnrollment(raw, raw.length > 0);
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
      $("workerJoinText").value = "";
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
          if (worker.grove_version) card.append(make("p", "Grove " + text(worker.grove_version)));
          for (const warning of Array.isArray(worker.warnings) ? worker.warnings : []) card.append(make("p", "Warning: " + text(warning)));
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
  $("selfCard").addEventListener("click", async (event) => {
    const goalBtn = event.target.closest("[data-goal]");
    const fixBtn = event.target.closest("[data-fix]");
    try {
      if (goalBtn) await apiRequest("goalDisposition", {id: goalBtn.dataset.goal, disposition: goalBtn.dataset.disposition});
      else if (fixBtn) await apiRequest("applySelfRepair", {id: fixBtn.dataset.fix});
      else return;
    } catch (error) { /* refresh below shows current state */ }
    refresh();
  });
  $("consolidateSelf").onclick = async () => {
    try { await apiRequest("consolidateSelf", {}); } catch (error) { /* refresh shows current state */ }
    refresh();
  };
  $("addSelfCommitment").onclick = async () => {
    const input = $("selfCommitmentText");
    const text = input.value.trim();
    if (!text) return;
    try { await apiRequest("addSelfCommitment", {text}); input.value = ""; } catch (error) { /* keep the text for retry */ }
    refresh();
  };
  $("selfSubconsciousModel")?.addEventListener("change", async (event) => {
    try { await apiRequest("setSubconsciousModel", {model: event.target.value}); } catch (error) { /* refresh shows current state */ }
    refresh();
  });
  $("markInboxRead").onclick = async () => { try { await ownerAction("markInboxRead", {}); } catch (error) { /* refresh shows current state */ } refresh(); };
  $("createBackup").onclick = async () => {
    const status = $("backupStatus");
    status.textContent = "Creating backup\u2026";
    try {
      const result = await apiRequest("createBackup", {});
      $("downloadBackup").dataset.file = result.file || "";
      $("downloadBackup").disabled = !result.file;
      status.textContent = "Backup " + text(result.file) + " ready: " + result.files + " data files, "
        + result.excluded_weights + " weights excluded"
        + (result.redacted_environment && result.redacted_environment.length ? "; re-enter redacted secrets after a restore: " + result.redacted_environment.join(", ") : "") + ".";
    } catch (error) {
      status.textContent = "Backup failed. " + text(error.message || error);
    }
    refresh();
  };
  $("downloadBackup").onclick = async () => {
    const name = $("downloadBackup").dataset.file;
    if (!name) return;
    const status = $("backupStatus");
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 120000);
    try {
      const response = await fetch("/backup/download?file=" + encodeURIComponent(name), {signal: controller.signal});
      if (!response.ok) {
        let message = "Download failed (" + response.status + ").";
        try { const result = await response.json(); if (result && typeof result.error === "string") message = result.error; } catch (_) {}
        throw new Error(message);
      }
      const objectUrl = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = name;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
      status.textContent = "Backup " + text(name) + " downloaded.";
    } catch (error) {
      status.textContent = "Backup download did not complete. "
        + (error.name === "AbortError" ? "Request timed out; the bundle may be large." : text(error.message || error));
    } finally { clearTimeout(timer); }
  };
  $("restoreBackupFile").onchange = async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    const status = $("backupStatus");
    try {
      if (!confirm("Restore this backup? Current state is backed up first, then replaced. Restart the dashboard afterwards.")) return;
      status.textContent = "Uploading and verifying backup\u2026";
      const response = await fetch("/backup/upload", {method: "POST", headers: {"X-Pi": "1", "X-Session": encodeURIComponent(sessionName())}, body: file});
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.error || ("Upload failed (" + response.status + ")"));
      status.textContent = "Backup verified (" + result.files + " data files). Restoring\u2026";
      const restored = await apiRequest("restoreBackup", {staging: result.staging, confirm: true});
      status.textContent = "Restored " + restored.restored_data_files + " files. " + text(restored.warning || "Restart the dashboard now.");
    } catch (error) {
      status.textContent = "Restore failed. " + text(error.message || error);
    } finally {
      event.target.value = "";
      refresh();
    }
  };
  $("followActivity").onchange = () => {
    clearTimeout(timer);
    if ($("followActivity").checked) refresh();
  };
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden && dialog.open && $("followActivity").checked) refresh();
  });
})();
