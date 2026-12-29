/* Owner JSON config (settings.json, improvement.json, commands.json).
   Structured switches mirror the headline keys; the raw JSON editors cover
   every other key. The server is authoritative: it re-validates each file
   (the improvement plan with the canonical planner validator) and refuses
   to save over a file that changed since it was loaded. */
(() => {
  let revisions = {};
  let machinesCache = [];
  const isObject = (value) => typeof value === "object" && value !== null && !Array.isArray(value);
  function parseRaw(id, label) {
    let parsed;
    try { parsed = JSON.parse($(id).value); }
    catch (error) { throw new Error(label + " is not valid JSON: " + error.message); }
    if (!isObject(parsed)) throw new Error(label + " must contain a JSON object.");
    return parsed;
  }
  function populate(files, machines) {
    if (!isObject(files?.settings?.data) || !isObject(files?.improvement?.data) || !isObject(files?.commands?.data)) {
      throw new Error("Invalid JSON settings response.");
    }
    revisions = {
      settings: files.settings.revision,
      improvement: files.improvement.revision,
      commands: files.commands.revision,
    };
    const settings = files.settings.data, improvement = files.improvement.data;
    if (Array.isArray(machines)) machinesCache = machines;
    const designated = typeof settings.coordinator_machine === "string" && settings.coordinator_machine ? settings.coordinator_machine : "__this__";
    const machineSelect = $("mainMachineSelect");
    machineSelect.replaceChildren();
    const machineLabel = (machine) => {
      const role = machine.id === designated ? "main" : "worker";
      return machine.this ? `This machine (${role})` : `${machine.label}${machine.host ? " — " + machine.host : ""} (${role})`;
    };
    let sawDesignated = false;
    for (const machine of machinesCache) {
      if (machine.id === designated) sawDesignated = true;
      machineSelect.append(new Option(machineLabel(machine), machine.id));
    }
    if (!sawDesignated && designated !== "__this__") {
      machineSelect.append(new Option(`${designated} (main, not enrolled here)`, designated));
    }
    machineSelect.value = designated;
    $("mainMachineStatus").textContent = designated === "__this__"
      ? "This machine is the main Grove machine (coordinator). Enrolled machines run as workers: inference and tests run where the models and test image are installed."
      : `Main Grove machine designated: ${designated}. This dashboard keeps running here until Grove is started on ${designated} and this machine is enrolled as its worker there (Activity → Add worker, or cluster_setup.py join) — then stop this dashboard.`;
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
    $("userDataRoot").value = typeof settings.data_root === "string" ? settings.data_root : "";
    $("userOllamaContext").value = settings.ollama_context ?? "";
    const appEnv = isObject(settings.environment) ? settings.environment : {};
    const envField = (id, key) => { const value = appEnv[key]; $(id).value = (typeof value === "string" || typeof value === "number") ? String(value) : ""; };
    envField("envProfile", "GROVE_PROFILE");
    envField("envProjectRoot", "GROVE_PROJECT_ROOT");
    envField("envBrowserExecutable", "GROVE_BROWSER_EXECUTABLE");
    envField("envCodeTestImage", "GROVE_CODE_TEST_IMAGE");
    envField("envOllamaHost", "GROVE_OLLAMA_HOST");
    envField("envOllamaPort", "GROVE_OLLAMA_PORT");
    envField("envOllamaRoot", "GROVE_OLLAMA_ROOT");
    envField("envOllamaTimeout", "GROVE_OLLAMA_TIMEOUT");
    envField("envOllamaKeepAlive", "GROVE_OLLAMA_KEEP_ALIVE");
    envField("envModelIdleSeconds", "GROVE_MODEL_IDLE_SECONDS");
    envField("envWorkerTimeout", "GROVE_WORKER_TIMEOUT");
    envField("envInferenceThreads", "GROVE_INFERENCE_THREADS");
    envField("envBackgroundNice", "GROVE_BACKGROUND_NICE");
    envField("envAllowedHosts", "GROVE_ALLOWED_HOSTS");
    envField("envBindHost", "GROVE_BIND_HOST");
    envField("envHttpSlots", "GROVE_HTTP_SLOTS");
    envField("envEventsPort", "GROVE_EVENTS_PORT");
    envField("envPdfPageLimit", "GROVE_PDF_PAGE_LIMIT");
    envField("envFetchMinInterval", "GROVE_FETCH_MIN_INTERVAL");
    envField("envZimPath", "GROVE_ZIM");
    envField("envBraveKey", "GROVE_BRAVE_SEARCH_KEY");
    envField("envPreviewToken", "GROVE_PREVIEW_TOKEN");
    $("envBrowserNoSandbox").checked = appEnv.GROVE_BROWSER_NO_SANDBOX === "1" || appEnv.GROVE_BROWSER_NO_SANDBOX === 1;
    $("envSpeechCache").checked = !(appEnv.GROVE_SPEECH_CACHE === "0" || appEnv.GROVE_SPEECH_CACHE === 0);
    $("envIdleAutonomy").checked = !(appEnv.GROVE_IDLE_AUTONOMY === "0" || appEnv.GROVE_IDLE_AUTONOMY === 0);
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
    if ($("userDataRoot").value.trim()) settings.data_root = $("userDataRoot").value.trim();
    else delete settings.data_root;
    if ($("userOllamaContext").value === "") delete settings.ollama_context;
    else settings.ollama_context = Number($("userOllamaContext").value);
    const appEnv = {};
    const envText = (id, key) => { const value = $(id).value.trim(); if (value) appEnv[key] = value; };
    const envNumber = (id, key) => { const value = $(id).value.trim(); if (value !== "") appEnv[key] = Number(value); };
    envText("envProfile", "GROVE_PROFILE");
    envText("envProjectRoot", "GROVE_PROJECT_ROOT");
    envText("envBrowserExecutable", "GROVE_BROWSER_EXECUTABLE");
    envText("envCodeTestImage", "GROVE_CODE_TEST_IMAGE");
    envText("envOllamaHost", "GROVE_OLLAMA_HOST");
    envNumber("envOllamaPort", "GROVE_OLLAMA_PORT");
    envText("envOllamaRoot", "GROVE_OLLAMA_ROOT");
    envNumber("envOllamaTimeout", "GROVE_OLLAMA_TIMEOUT");
    envNumber("envOllamaKeepAlive", "GROVE_OLLAMA_KEEP_ALIVE");
    envNumber("envModelIdleSeconds", "GROVE_MODEL_IDLE_SECONDS");
    envNumber("envWorkerTimeout", "GROVE_WORKER_TIMEOUT");
    envNumber("envInferenceThreads", "GROVE_INFERENCE_THREADS");
    envNumber("envBackgroundNice", "GROVE_BACKGROUND_NICE");
    envText("envAllowedHosts", "GROVE_ALLOWED_HOSTS");
    envText("envBindHost", "GROVE_BIND_HOST");
    envNumber("envHttpSlots", "GROVE_HTTP_SLOTS");
    envNumber("envEventsPort", "GROVE_EVENTS_PORT");
    envNumber("envPdfPageLimit", "GROVE_PDF_PAGE_LIMIT");
    envNumber("envFetchMinInterval", "GROVE_FETCH_MIN_INTERVAL");
    envText("envZimPath", "GROVE_ZIM");
    envText("envBraveKey", "GROVE_BRAVE_SEARCH_KEY");
    envText("envPreviewToken", "GROVE_PREVIEW_TOKEN");
    appEnv.GROVE_BROWSER_NO_SANDBOX = $("envBrowserNoSandbox").checked ? "1" : "0";
    appEnv.GROVE_SPEECH_CACHE = $("envSpeechCache").checked ? "1" : "0";
    appEnv.GROVE_IDLE_AUTONOMY = $("envIdleAutonomy").checked ? "1" : "0";
    if (Object.keys(appEnv).length) settings.environment = appEnv; else delete settings.environment;
    const mainMachine = $("mainMachineSelect").value;
    if (mainMachine && mainMachine !== "__this__") settings.coordinator_machine = mainMachine;
    else delete settings.coordinator_machine;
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
      populate(data.files, data.machines);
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
      $("userJsonStatus").textContent = "Saved. Chat, research and App settings apply immediately; entries marked restart take effect on the next Grove start. The voice service picks up settings.json on its next start.";
    } catch (error) {
      $("userJsonStatus").textContent = error.status === 409 ?
        "A JSON file changed in another tab or on disk. Your edits are still here. Copy them, reload settings and merge before saving again." :
        "Not saved: " + error.message;
    }
    finally { $("saveUserJson").disabled = false; $("loadUserJson").disabled = false; }
  };
})();
