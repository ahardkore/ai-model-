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
      const form = $("icmWorkspaceForm").value;
      try {
        const data = await apiRequest("icmWorkspaceBuild", {name, form, ...(stages.length ? {stages} : {})});
        $("icmWorkspaceInfo").textContent =
          `Created ${data.form || data.shape} workspace (${(data.files || []).length} files). ` +
          `Walk test: ${data.walk && data.walk.ok ? "pass" : "fail"}.` +
          (data.stages && data.stages.length ? ` Stages: ${data.stages.join(", ")}.` : "");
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
    $("icmWorkspaceAudit").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmWorkspaceAudit", {name: selectedWorkspace()});
        const problems = [...(data.walk.problems || []), ...(data.checks.problems || [])];
        $("icmWorkspaceInfo").textContent =
          `Form: ${data.form}. Walk test: ${data.walk.ok ? "pass" : "fail"}. ` +
          `Structure: ${data.checks.ok ? "pass" : "fail"}. ` +
          (problems.length ? "\n" + problems.join("\n") : "No problems found.");
        message("");
      } catch (error) { message(error.message); }
    };
    $("icmQuotes").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmQuotes", {name: selectedWorkspace()});
        const lines = [`${data.notes} notes, ${data.quotes} quotes checked, ${data.cuts.length} with cuts.`];
        if (data.warnings.length) lines.push(`Warnings:\n` + data.warnings.join("\n"));
        if (data.problems.length) lines.push(`Problems:\n` + data.problems.join("\n"));
        else lines.push("Every quote matches its source.");
        $("icmWorkspaceInfo").textContent = lines.join("\n\n");
        message("");
      } catch (error) { message(error.message); }
    };
    $("icmViz").onclick = async () => {
      if (!selectedWorkspace()) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmViz", {name: selectedWorkspace()});
        const url = URL.createObjectURL(new Blob([data.html], {type: "text/html"}));
        window.open(url, "_blank", "noopener");
        setTimeout(() => URL.revokeObjectURL(url), 60000);
        $("icmWorkspaceInfo").textContent = `Wrote ${data.path} (${data.chars} characters, no network). Opened in a new tab.`;
        message("");
      } catch (error) { message(error.message); }
    };
    $("icmIngest").onclick = async () => {
      const source = $("icmIngestSource").value;
      const payload = {dry_run: $("icmIngestPlan").checked};
      if (source && source !== "all") payload.sources = [source];
      if (selectedWorkspace()) payload.name = selectedWorkspace();
      try {
        const data = await apiRequest("icmIngest", payload);
        const lines = [data.summary];
        if (data.plan && data.plan.length) lines.push("Would write:\n" + data.plan.map((row) => row.path).join("\n"));
        $("icmIngestInfo").textContent = lines.join("\n\n");
        message("");
      } catch (error) { message(error.message); }
    };
    $("icmNoteWrite").onclick = async () => {
      const path = $("icmNotePath").value.trim();
      if (!path) return message("Give the note a path, for example topics/acme.md.");
      const content = $("icmContent").value;
      const payload = {path, content};
      if (selectedWorkspace()) payload.name = selectedWorkspace();
      try {
        const data = await apiRequest("icmWrite", payload);
        $("icmIngestInfo").textContent = data.message + (data.problems && data.problems.length ? "\n" + data.problems.join("\n") : "");
        message(`Note stored as ${data.status}.`);
        await refresh();
      } catch (error) { message(error.message); }
    };
    $("icmVerify").onclick = () => verifyNotes(selectedWorkspace());
    $("icmWorkspaceVerify").onclick = () => verifyNotes(selectedWorkspace());

    async function verifyNotes(name) {
      if (name === undefined) return message("Choose a saved workspace.");
      try {
        const data = await apiRequest("icmVerify", name ? {name} : {});
        const lines = [
          `${data.notes} note(s): ${data.verified} verified, ${data.stub} stub, ${data.active} in use, ${data.stale} stale.`,
        ];
        for (const row of data.demoted || []) lines.push(`stale ${row.path}: ${row.reason}`);
        if ((data.problems || []).length) lines.push("Problems:\n" + data.problems.join("\n"));
        else lines.push("Every citation resolves and every quote is where it says it is.");
        $("icmIngestInfo").textContent = lines.join("\n");
        message("");
      } catch (error) { message(error.message); }
    }
    $("icmMeasure").onclick = async () => {
      try {
        const data = await apiRequest("icmMeasure");
        $("icmStatus").textContent =
          `Memory: ${data.files} files, ${data.workspace_chars} characters in total.\n` +
          `A typical request reads ${data.read_chars} characters (~${data.read_tokens} tokens): ` +
          `${data.saved_pct}% below the whole memory.\n` +
          `Read: ${(data.files_read || []).join(", ") || "nothing yet"}`;
        message("");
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
