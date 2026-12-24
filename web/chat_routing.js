/* Opt-in, owner-configured live-chat model selection. */
(() => {
  let revision = 0, configured = [], allowed = new Set();
  const categories = {coding: "autoChatCoding", research: "autoChatResearch", writing: "autoChatWriting"};
  function selected(id) { return value(id); }
  function renderSelectors() {
    const names = [...allowed].filter(name => configured.some(row => row.name === name));
    for (const [id, title] of [["autoChatDefault", "Choose a default"], ...Object.values(categories).map(id => [id, "Use default"])]) {
      const el = $(id), old = el.value;
      el.replaceChildren(new Option(title, ""), ...names.map(name => new Option(name, name)));
      if (names.includes(old)) el.value = old;
    }
  }
  function renderModels() {
    const list = $("autoChatModels"); list.replaceChildren();
    const known = new Set(configured.map(row => row.name));
    const rows = [...configured, ...[...allowed].filter(name => !known.has(name)).map(name => ({name, remote:false, missing:true}))];
    if (!rows.length) { list.append(make("p", "No configured chat models. Install or configure a model first.")); return; }
    for (const row of rows) {
      const label = make("label"), check = make("input");
      check.type = "checkbox"; check.checked = allowed.has(row.name);
      check.disabled = row.remote && !$("autoChatRemote").checked;
      check.onchange = () => {
        if (check.checked) {
          if (allowed.size >= 8) { check.checked = false; $("autoChatStatus").textContent = "Choose at most eight models."; return; }
          allowed.add(row.name);
        } else allowed.delete(row.name);
        renderSelectors();
      };
      label.append(check, document.createTextNode(" " + row.name + (row.missing ? " (not configured; uncheck to remove)" : row.remote ? " (cluster; sends context remotely)" : "")));
      list.append(label);
    }
    renderSelectors();
  }
  async function load() {
    $("loadAutoChat").disabled = true;
    try {
      const data = await requestJSON("/chat-routing", {}, 10000);
      if (data.disabled) { $("autoChatControls").disabled = true; $("autoChatStatus").textContent = data.message; return; }
      if (!data.settings || !Array.isArray(data.models) || !Number.isSafeInteger(data.settings.revision) || data.settings.revision < 0 || !Array.isArray(data.settings.models)) throw Error("Invalid Auto settings response.");
      revision = data.settings.revision; configured = data.models; allowed = new Set(data.settings.models);
      $("autoChatEnabled").checked = data.settings.enabled === true;
      $("autoChatHandoff").checked = data.settings.handoff !== false;
      $("autoChatRemote").checked = data.settings.allow_remote === true;
      renderModels();
      $("autoChatDefault").value = data.settings.default || "";
      for (const [key, id] of Object.entries(categories)) $(id).value = data.settings.routes?.[key] || "";
      $("autoChatControls").disabled = false;
      $("autoChatStatus").textContent = data.available ? "Auto is enabled. Select Auto in Chat option to use it." : "Auto is off. Choose allowed models and a default, then enable it explicitly.";
      if (data.settings.models.some(name => !configured.some(row => row.name === name))) $("autoChatStatus").textContent += " Unavailable models must be unchecked before saving.";
    } catch (error) { $("autoChatStatus").textContent = "Could not load Auto settings: " + error.message; }
    finally { $("loadAutoChat").disabled = false; }
  }
  $("loadAutoChat").onclick = load;
  $("autoChatRemote").onchange = () => {
    if (!$("autoChatRemote").checked) for (const row of configured) if (row.remote) allowed.delete(row.name);
    renderModels();
  };
  $("saveAutoChat").onclick = async () => {
    $("saveAutoChat").disabled = true;
    $("loadAutoChat").disabled = true;
    try {
      const settings = {revision, enabled: $("autoChatEnabled").checked, default: selected("autoChatDefault"), models:[...allowed],
        routes:Object.fromEntries(Object.entries(categories).map(([key,id]) => [key,selected(id)])), handoff:$("autoChatHandoff").checked, allow_remote:$("autoChatRemote").checked};
      const result = await apiRequest("saveChatRouting", {settings});
      if (!Number.isSafeInteger(result.settings?.revision) || result.settings.revision !== revision + 1) throw Error("Save was not confirmed. Reload settings before retrying; keep a copy of your edits.");
      revision = result.settings.revision;
      $("autoChatStatus").textContent = settings.enabled ? "Saved. Select Auto in Chat option to use it; model switches will appear in chat." : "Saved. Auto remains off; explicit model choices are unchanged.";
    } catch (error) {
      $("autoChatStatus").textContent = error.status === 409 ? "Settings changed in another tab. Your edits are still here; copy them, reload settings and merge before saving again." : "Not saved: " + error.message;
    } finally { $("saveAutoChat").disabled = false; $("loadAutoChat").disabled = false; }
  };
  load();
})();
