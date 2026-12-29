/* Owner JSON config (settings.json, improvement.json, commands.json).
   Structured switches mirror the headline keys; the raw JSON editors cover
   every other key. The server is authoritative: it re-validates each file
   (the improvement plan with the canonical planner validator) and refuses
   to save over a file that changed since it was loaded. */
(() => {
  let revisions = {};
  const isObject = (value) => typeof value === "object" && value !== null && !Array.isArray(value);
  function parseRaw(id, label) {
    let parsed;
    try { parsed = JSON.parse($(id).value); }
    catch (error) { throw new Error(label + " is not valid JSON: " + error.message); }
    if (!isObject(parsed)) throw new Error(label + " must contain a JSON object.");
    return parsed;
  }
  function populate(files) {
    if (!isObject(files?.settings?.data) || !isObject(files?.improvement?.data) || !isObject(files?.commands?.data)) {
      throw new Error("Invalid JSON settings response.");
    }
    revisions = {
      settings: files.settings.revision,
      improvement: files.improvement.revision,
      commands: files.commands.revision,
    };
    const settings = files.settings.data, improvement = files.improvement.data;
    const internet = settings.internet;
    // Web access is on by default: unchecked only on an explicit false.
    $("userInternetEnabled").checked = !(internet === false || (isObject(internet) && internet.enabled === false));
    const search = isObject(internet) && isObject(internet.search) ? internet.search : {};
    $("userSearchProvider").value = search.provider || "";
    $("userSearchKeyEnv").value = search.key_env || "";
    $("userSearchUrl").value = search.url || "";
    $("userAutonomyPlanner").checked = improvement.autonomous_planner !== false;
    $("userImprovementModel").value = typeof improvement.model === "string" ? improvement.model : "";
    $("userModelOptions").replaceChildren(...Object.keys(settings.models || {}).map((name) => new Option(name, name)));
    $("userEvidenceWorkflow").checked = improvement.evidence_workflow === true;
    $("userResumeCheckpoints").checked = improvement.resume_checkpoints !== false;
    $("userRetryTransient").checked = improvement.retry_transient !== false;
    $("userPreflightBudgets").checked = improvement.preflight_budgets === true;
    $("userSkillGrowth").checked = improvement.skill_growth === true;
    $("userSkillSuggestions").checked = improvement.skill_suggestions === true;
    $("userProposalPr").checked = isObject(improvement.proposal_pr) && improvement.proposal_pr.enabled === true;
    $("userMaxAttempts").value = improvement.max_attempts ?? "";
    $("userBenchmarkRepetitions").value = improvement.benchmark_repetitions ?? "";
    $("userSpeaker").checked = settings.speaker === true;
    $("userVosk").value = typeof settings.vosk === "string" ? settings.vosk : "";
    $("userLabels").value = typeof settings.labels === "string" ? settings.labels : "";
    $("userOllamaContext").value = settings.ollama_context ?? "";
    $("userSettingsRaw").value = JSON.stringify(settings, null, 2);
    $("userImprovementRaw").value = JSON.stringify(improvement, null, 2);
    $("userCommandsRaw").value = JSON.stringify(files.commands.data, null, 2);
  }
  function applyStructured(settings, improvement) {
    const priorInternet = isObject(settings.internet) ? settings.internet : {};
    const search = { ...(isObject(priorInternet.search) ? priorInternet.search : {}) };
    const provider = $("userSearchProvider").value, keyEnv = $("userSearchKeyEnv").value.trim(), url = $("userSearchUrl").value.trim();
    if (provider) search.provider = provider; else delete search.provider;
    if (keyEnv) search.key_env = keyEnv; else delete search.key_env;
    if (url) search.url = url; else delete search.url;
    settings.internet = { ...priorInternet, enabled: $("userInternetEnabled").checked };
    if (Object.keys(search).length) settings.internet.search = search; else delete settings.internet.search;
    settings.speaker = $("userSpeaker").checked;
    settings.vosk = $("userVosk").value.trim() || null;
    settings.labels = $("userLabels").value.trim() || null;
    if ($("userOllamaContext").value === "") delete settings.ollama_context;
    else settings.ollama_context = Number($("userOllamaContext").value);
    improvement.autonomous_planner = $("userAutonomyPlanner").checked;
    const model = $("userImprovementModel").value.trim();
    improvement.model = model || null;
    improvement.evidence_workflow = $("userEvidenceWorkflow").checked;
    improvement.resume_checkpoints = $("userResumeCheckpoints").checked;
    improvement.retry_transient = $("userRetryTransient").checked;
    improvement.preflight_budgets = $("userPreflightBudgets").checked;
    improvement.skill_growth = $("userSkillGrowth").checked;
    improvement.skill_suggestions = $("userSkillSuggestions").checked;
    improvement.proposal_pr = { ...(isObject(improvement.proposal_pr) ? improvement.proposal_pr : {}), enabled: $("userProposalPr").checked };
    if ($("userMaxAttempts").value === "") delete improvement.max_attempts;
    else improvement.max_attempts = Number($("userMaxAttempts").value);
    if ($("userBenchmarkRepetitions").value === "") delete improvement.benchmark_repetitions;
    else improvement.benchmark_repetitions = Number($("userBenchmarkRepetitions").value);
  }
  $("loadUserJson").onclick = async () => {
    $("userJsonControls").disabled = true;
    $("loadUserJson").disabled = true;
    try {
      const data = await requestJSON("/user-settings");
      if (data.disabled) throw new Error(data.message);
      populate(data.files);
      $("userJsonControls").disabled = false;
      $("userJsonStatus").textContent = "JSON settings loaded. Switches above mirror the highlighted keys; raw editors cover everything else.";
    } catch (error) { $("userJsonStatus").textContent = error.message; }
    finally { $("loadUserJson").disabled = false; }
  };
  $("saveUserJson").onclick = async () => {
    $("saveUserJson").disabled = true;
    $("loadUserJson").disabled = true;
    try {
      const settings = parseRaw("userSettingsRaw", "settings.json");
      const improvement = parseRaw("userImprovementRaw", "improvement.json");
      const commands = parseRaw("userCommandsRaw", "commands.json");
      applyStructured(settings, improvement);
      const result = await apiRequest("saveUserSettings", { settings: { files: {
        settings: { data: settings, revision: revisions.settings },
        improvement: { data: improvement, revision: revisions.improvement },
        commands: { data: commands, revision: revisions.commands },
      } } });
      if (!isObject(result.files)) throw new Error("Save was not confirmed. Reload settings before retrying; keep a copy of your edits.");
      populate(result.files);
      $("userJsonStatus").textContent = "Saved. Chat and research settings apply immediately; the voice service picks up settings.json on its next start.";
    } catch (error) {
      $("userJsonStatus").textContent = error.status === 409 ?
        "A JSON file changed in another tab or on disk. Your edits are still here. Copy them, reload settings and merge before saving again." :
        "Not saved: " + error.message;
    }
    finally { $("saveUserJson").disabled = false; $("loadUserJson").disabled = false; }
  };
})();
