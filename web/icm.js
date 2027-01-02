/* Context memory panel: plain markdown leaves, stage workspaces, walk tests. */
function openIcmEditor() {
  const dialog = $("icmDialog");
  if (!dialog.open) dialog.showModal();

  const message = (text) => { $("icmMessage").textContent = text; };
  const showStatus = (data) => {
    const walk = data.walk || {ok: true, problems: []};
    $("icmStatus").textContent = [
      `Enabled: ${data.enabled ? "yes" : "no"} · context budget: ${data.budget_chars} characters`,
      `Turns filed: ${data.turns_filed || 0} · files: ${data.files || 0} · ${data.bytes || 0} bytes`,
      `Walk test: ${walk.ok ? "pass" : "fail"}${walk.problems && walk.problems.length ? " - " + walk.problems[0] : ""}`,
      `Leaves: ${(data.leaves || []).slice(0, 20).join(", ") || "none yet"}`,
    ].join("\n");
    const select = $("icmFiles");
    const previous = select.value;
    select.replaceChildren(new Option("Choose a file", ""));
    for (const leaf of ["AGENTS.md", "CONTEXT.md", "_index.md", ...(data.leaves || [])])
      select.append(new Option(leaf, leaf));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  };
  const refresh = async () => {
    try {
      showStatus(await apiRequest("icmStatus"));
      message("");
    } catch (error) { message(error.message); }
  };
  const selectedWorkspace = () => $("icmWorkspaceSelect").value.trim();

  if (!$("icmRefresh").onclick) {
    $("closeIcm").onclick = () => dialog.close();
    $("icmRefresh").onclick = refresh;
    $("icmLoad").onclick = async () => {
      const path = $("icmFiles").value;
      if (!path) return message("Choose a memory file first.");
      try {
        const data = await apiRequest("icmRead", {path});
        $("icmContent").value = data.text;
        message(`Opened ${path}. Only leaves can be saved.`);
      } catch (error) { message(error.message); }
    };
    $("icmSave").onclick = async () => {
      const path = $("icmFiles").value;
      if (!path) return message("Choose a memory file first.");
      try {
        await apiRequest("icmEdit", {path, content: $("icmContent").value});
        message(`Saved ${path}.`);
        await refresh();
      } catch (error) { message(error.message); }
    };
    $("icmWorkspaceCreate").onclick = async () => {
      const name = $("icmWorkspaceName").value.trim();
      if (!name) return message("Give the workspace a name.");
      const stages = $("icmWorkspaceStages").value.split(",").map((s) => s.trim().toLowerCase().replace(/\s+/g, "-")).filter(Boolean);
      try {
        const data = await apiRequest("icmWorkspaceBuild", {name, ...(stages.length ? {stages} : {})});
        $("icmWorkspaceInfo").textContent = `Created ${data.shape} workspace with stages: ${(data.stages || []).join(", ")}. Walk test: ${data.walk && data.walk.ok ? "pass" : "fail"}.`;
        message("");
        await listWorkspaces();
      } catch (error) { message(error.message); }
    };
    const listWorkspaces = async () => {
      try {
        const data = await apiRequest("icmWorkspaceList");
        const select = $("icmWorkspaceSelect");
        select.replaceChildren(new Option("Choose a workspace", ""));
        for (const item of data.workspaces || []) select.append(new Option(item.name, item.name));
      } catch (error) { message(error.message); }
    };
    $("icmWorkspaceList").onclick = listWorkspaces;
    $("icmTidy").onclick = async () => {
      try {
        const data = await apiRequest("icmTidy");
        message(`Collapsed ${data.deduped} duplicate note(s); archived ${data.archived.length} old digest(s).`);
        await refresh();
      } catch (error) { message(error.message); }
    };
    $("icmWorkspaceBrief").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmWorkspaceBrief", {name: selectedWorkspace()});
        $("icmWorkspaceInfo").textContent = data.text;
        $("icmContent").value = data.text;
        message(`Stage brief for ${data.stage}: ${data.chars} characters, about ${data.est_tokens} tokens.`);
      } catch (error) { message(error.message); }
    };
    $("icmWorkspaceSave").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      const content = $("icmContent").value.trim();
      if (!content) return message("Write or load the stage result in the editor first.");
      try {
        const data = await apiRequest("icmWorkspaceSave", {name: selectedWorkspace(), content});
        $("icmWorkspaceInfo").textContent = `Saved ${data.chars} characters to ${data.path}.`;
      } catch (error) { message(error.message); }
    };
    $("icmWorkspaceInspect").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmWorkspaceStatus", {name: selectedWorkspace()});
        $("icmWorkspaceInfo").textContent = JSON.stringify({
          status: data.status, walk: {ok: data.walk.ok, problems: data.walk.problems},
        }, null, 2);
        message("");
      } catch (error) { message(error.message); }
    };
    for (const [id, verdict] of [["icmWorkspaceCheckPass", "pass"], ["icmWorkspaceCheckFail", "fail: needs revision"]]) {
      $(id).onclick = async () => {
        if (!selectedWorkspace()) return message("Choose a saved workspace.");
        try {
          const data = await apiRequest("icmWorkspaceCheck", {name: selectedWorkspace(), verdict});
          $("icmWorkspaceInfo").textContent = `Recorded ${data.verdict} in ${data.stage}.`;
          message("");
        } catch (error) { message(error.message); }
      };
    }
    $("icmWorkspaceArchive").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmWorkspaceArchive", {name: selectedWorkspace()});
        $("icmWorkspaceInfo").textContent = `Archived ${data.moved.length} file(s) to ${data.archive}.`;
        message("");
      } catch (error) { message(error.message); }
    };
    $("icmMapRun").onclick = async () => {
      try {
        const data = await apiRequest("icmSystemMap", {path: $("icmPlanPath").value.trim() || "."});
        $("icmPlanResult").textContent = data.text;
        message("");
      } catch (error) { message(error.message); }
    };
    $("icmPlanRun").onclick = async () => {
      try {
        const data = await apiRequest("icmRestructurePlan", {path: $("icmPlanPath").value.trim() || "."});
        $("icmPlanResult").textContent = JSON.stringify({
          files: data.files, roles: data.roles, collisions: data.collisions,
          moved: data.moved, sample: (data.proposal || []).slice(0, 25),
        }, null, 2);
        message("");
      } catch (error) { message(error.message); }
    };
  }
  refresh();
}
