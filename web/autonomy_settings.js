/* Persistent owner goals, scoped to existing development tasks. */
(() => {
  let tasks = [], goals = [], progress = {}, lastActivity = 0, revision = 0;
  function renderGoals() {
    $("idleGoalRows").replaceChildren();
    goals.forEach((goal, index) => {
      const row = make("fieldset", undefined, "idle-goal-row");
      row.append(make("legend", "Background goal " + (index + 1)));
      const text = make("input"); text.type = "text"; text.maxLength = 1200; text.value = goal.text;
      text.setAttribute("aria-label", "Goal " + (index + 1)); text.oninput = () => { goal.text = text.value; };
      const task = make("select"); task.setAttribute("aria-label", "Task scope " + (index + 1));
      for (const option of tasks) task.add(new Option(option.label, option.id));
      task.value = goal.task_id; task.onchange = () => { goal.task_id = task.value; };
      const priority = make("select"); priority.setAttribute("aria-label", "Priority " + (index + 1));
      for (let i = 1; i <= 5; i++) priority.add(new Option(String(i) + (i === 5 ? " · highest" : ""), String(i)));
      priority.value = String(goal.priority); priority.onchange = () => { goal.priority = Number(priority.value); };
      const enabled = make("input"); enabled.type = "checkbox"; enabled.checked = goal.enabled;
      enabled.setAttribute("aria-label", "Enable goal " + (index + 1)); enabled.onchange = () => { goal.enabled = enabled.checked; };
      const label = make("label"); label.append(enabled, document.createTextNode(" Active"));
      const criteria = make("input"); criteria.type = "text"; criteria.maxLength = 1200;
      criteria.value = goal.criteria || ""; criteria.setAttribute("aria-label", "Acceptance criteria " + (index + 1));
      criteria.placeholder = "Acceptance criteria (owner verifies completion)";
      criteria.oninput = () => { goal.criteria = criteria.value; };
      const dependencies = make("select"); dependencies.multiple = true;
      dependencies.setAttribute("aria-label", "Dependencies " + (index + 1));
      for (const other of goals) if (other.id !== goal.id) {
        const option = new Option(other.text || other.id, other.id);
        option.selected = (goal.depends_on || []).includes(other.id); dependencies.add(option);
      }
      dependencies.onchange = () => { goal.depends_on = Array.from(dependencies.selectedOptions, option => option.value); };
      const completed = make("input"); completed.type = "checkbox"; completed.checked = !!goal.completed;
      completed.setAttribute("aria-label", "Owner verified completion " + (index + 1));
      completed.onchange = () => { goal.completed = completed.checked; };
      const completionLabel = make("label"); completionLabel.append(completed, document.createTextNode(" Owner verified complete (unblocks dependents)"));
      const remove = button("Remove goal", () => {
        const removed = goals.splice(index, 1)[0].id;
        goals.forEach(item => { item.depends_on = (item.depends_on || []).filter(id => id !== removed); });
        renderGoals();
      }); remove.type = "button";
      const evidence = progress[goal.id];
      const status = make("p", evidence ? `${evidence.attempts} recorded attempts · latest: ${evidence.latest_state} · ${evidence.candidates} candidates awaiting review. Completion is not established.` : "No recorded experiments yet.");
      row.append(text, criteria, task, priority, label, dependencies, completionLabel, remove, status); $("idleGoalRows").append(row);
    });
  }
  $("loadIdleGoals").onclick = async () => {
    $("idleGoalControls").disabled = true;
    $("loadIdleGoals").disabled = true;
    try {
      const data = await requestJSON("/autonomy/settings");
      if (data.disabled) throw new Error(data.message);
      if (!Array.isArray(data.tasks) || !Array.isArray(data.settings?.goals)) throw new Error("Invalid settings response.");
      if (data.settings.revision !== undefined && (!Number.isSafeInteger(data.settings.revision) || data.settings.revision < 0)) throw new Error("Invalid settings revision.");
      revision = data.settings.revision ?? 0;
      tasks = data.tasks; progress = data.briefing?.goals || {}; goals = data.settings.goals.map(goal => ({...goal}));
      $("idleWorkEnabled").checked = data.settings.enabled;
      $("idleWorkSeconds").value = data.settings.idle_seconds;
      $("idleDailyRuns").value = data.settings.daily_runs;
      const budgets = data.settings.budgets || {runtime_seconds:3600, model_calls:24, storage_bytes:268435456};
      $("idleRuntimeBudget").value = budgets.runtime_seconds;
      $("idleCallBudget").value = budgets.model_calls;
      $("idleStorageBudget").value = Math.floor(budgets.storage_bytes / 1048576);
      renderGoals(); $("idleGoalControls").disabled = false;
      $("idleGoalStatus").textContent = "Settings loaded. Goals persist in the background; only enabled goals are considered during idle time.";
      if (data.scheduler) {
        const scheduler = data.scheduler;
        const states = {pending_review:"waiting for owner review; unchanged candidates will not rerun", needs_model_setup:"a coding model is not available for the selected work", needs_runner_setup:"isolated test runner is not ready", waiting_for_idle:"waiting for inactivity", daily_budget_used:"daily launch budget used", owner_paused:"paused by owner", owner_control_unavailable:"owner controls unavailable; set Pause or Resume explicitly", disabled:"idle work disabled", no_eligible_goals:"no enabled goals", configuration_error:"configuration error; inspect local settings and the improvement plan", launch_failed:"launch failed; retry is limited by the cooldown", activity_unavailable:"dashboard inactivity could not be confirmed", interrupted:"interrupted; process status unknown", unavailable:"status unavailable; inspect local state"};
        const runs = scheduler.budget_invalid === true ? "launch budget unavailable; no new launches today" : `${scheduler.runs || 0} launch${scheduler.runs === 1 ? "" : "es"} today`;
        const currentExit = scheduler.state === scheduler.last_exit_state && ["failed", "timed_out"].includes(scheduler.state) && Number.isInteger(scheduler.last_exit_code) ? ` (exit ${scheduler.last_exit_code})` : "";
        $("idleGoalStatus").textContent += ` Scheduler: ${typeof states[scheduler.state] === "string" ? states[scheduler.state] : scheduler.state}${currentExit}; ${runs}.`;
        if (scheduler.last_exit_state && scheduler.last_exit_state !== scheduler.state) $("idleGoalStatus").textContent += ` Last idle process: ${typeof states[scheduler.last_exit_state] === "string" ? states[scheduler.last_exit_state] : scheduler.last_exit_state}` + (Number.isInteger(scheduler.last_exit_code) ? ` (exit ${scheduler.last_exit_code})` : "") + ".";
        if (scheduler.state !== "launch_failed" && typeof scheduler.last_launch_error === "string") $("idleGoalStatus").textContent += ` Last launch failure: ${scheduler.last_launch_error}`;
        if (["launch_failed", "needs_runner_setup"].includes(scheduler.state) && Number.isFinite(scheduler.retry_after)) $("idleGoalStatus").textContent += ` ${scheduler.state === "needs_runner_setup" ? "Recheck" : "Retry"} no earlier than ${new Date(scheduler.retry_after * 1000).toLocaleTimeString()}.`;
        if (typeof scheduler.message === "string" && scheduler.message) $("idleGoalStatus").textContent += ` ${scheduler.message}`;
      }
    } catch (error) { $("idleGoalStatus").textContent = error.message; }
    finally { $("loadIdleGoals").disabled = false; }
  };
  $("addIdleGoal").onclick = () => {
    if (!tasks.length || goals.length >= 30) return;
    goals.push({id: crypto.randomUUID(), text: "", task_id: tasks[0].id, priority: 3, enabled: true}); renderGoals();
  };
  $("saveIdleGoals").onclick = async () => {
    $("saveIdleGoals").disabled = true;
    $("loadIdleGoals").disabled = true;
    try {
      const result = await apiRequest("saveAutonomySettings", {settings: {revision, enabled: $("idleWorkEnabled").checked,
        idle_seconds: Number($("idleWorkSeconds").value), daily_runs: Number($("idleDailyRuns").value),
        budgets: {runtime_seconds:Number($("idleRuntimeBudget").value), model_calls:Number($("idleCallBudget").value),
          storage_bytes:Number($("idleStorageBudget").value)*1048576, workers:1}, goals}});
      if (!Number.isSafeInteger(result.settings?.revision) || result.settings.revision !== revision + 1) throw new Error("Save was not confirmed. Reload settings before retrying; keep a copy of your edits.");
      revision = result.settings.revision;
      $("idleGoalStatus").textContent = "Saved. User activity takes priority; an in-flight operation may finish before yielding.";
    } catch (error) { $("idleGoalStatus").textContent = error.status === 409 ?
      "Settings changed in another tab. Your edits are still here. Copy them, then reload settings and merge before saving again." : "Not saved: " + error.message; }
    finally { $("saveIdleGoals").disabled = false; $("loadIdleGoals").disabled = false; }
  };
  function presence() {
    const now = Date.now();
    if (document.hidden || now - lastActivity < 15000) return;
    lastActivity = now;
    // No typed text, key identity, mouse coordinates or conversation content.
    apiRequest("userActivity", {}, {timeoutMs: 5000}).catch(() => {});
  }
  document.addEventListener("pointerdown", presence, {passive: true});
  document.addEventListener("keydown", presence, {passive: true});
  document.addEventListener("visibilitychange", () => { if (!document.hidden) presence(); });
})();
