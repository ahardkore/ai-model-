let codeProposals = [],
  codeBusy = false,
  codeEnabled = false,
  codeTestReady = false,
  lastCodeInspection = null,
  codeRecoveryPending = false,
  codeStorageAvailable = true;
function codeControls() {
  const proposal = codeProposals[0],
    dirty = !!proposal && value("codeEdit") !== proposal.content;
  for (const id of ["codeRead", "codeFiles", "codeInspect"])
    $(id).disabled = codeBusy || !codeEnabled;
  $("codeDraft").disabled = codeBusy || !codeEnabled || codeRecoveryPending;
  $("codeRetry").hidden = !codeRecoveryPending;
  $("codeForget").hidden = !codeRecoveryPending;
  $("codeRetry").disabled = codeBusy || !codeEnabled;
  $("codeForget").disabled = codeBusy;
  $("codeExplain").disabled = codeBusy || !codeEnabled || !lastCodeInspection;
  for (const id of [
    "inspectPath",
    "inspectStrings",
    "inspectSource",
    "inspectQuestion",
  ])
    $(id).disabled = codeBusy || !codeEnabled;
  $("codeApply").disabled = codeBusy || !proposal || dirty;
  $("codeDiscard").disabled = codeBusy || !proposal;
  $("codeRevise").disabled = codeBusy || !proposal || !dirty;
  $("codeUndo").disabled = codeBusy || !proposal || !dirty;
  $("codeImprove").disabled = codeBusy || !proposal || dirty;
  $("codeEdit").disabled = codeBusy || !proposal;
  $("codeFeedback").disabled = codeBusy || !proposal;
  $("codeEditStatus").textContent = dirty
    ? "Your edits are not in the reviewed diff. Update the review before saving or asking Grove to revise."
    : "";
  $("codeRun").disabled =
    codeBusy ||
    !codeEnabled ||
    !codeTestReady ||
    codeRecoveryPending ||
    !!codeProposals.length;
  $("codeRunDraft").disabled =
    codeBusy ||
    !codeEnabled ||
    !codeTestReady ||
    !codeProposals.length ||
    dirty;
}
function codePaths(id) {
  return value(id)
    .split(/\r?\n/)
    .map((x) => x.trim())
    .filter(Boolean);
}
function showCodeReview() {
  const p = codeProposals[0];
  $("codeReview").hidden = !p;
  if (!p) return;
  $("codeReviewPath").textContent =
    (p.new ? "New file: " : "Existing file: ") +
    p.path +
    " · Workspace: " +
    p.session +
    " · " +
    codeProposals.length +
    " file(s) left to review" +
    (p.stale ? " · File may have changed; inspect it before saving." : "");
  $("codeCheck").textContent = p.check || "Syntax not checked.";
  $("codeDiff").textContent = p.diff;
  $("codeEdit").value = p.content;
  $("codeFeedback").value = "";
}
function persistCodeDrafts() {
  try {
    if (!codeProposals.length) sessionStorage.removeItem("groveCodeDrafts");
    else
      sessionStorage.setItem(
        "groveCodeDrafts",
        JSON.stringify({
          session: codeProposals[0].session,
          proposals: codeProposals.map((p) => p.proposal),
        }),
      );
    codeStorageAvailable = true;
    $("codeRecoveryNotice").textContent = "";
    return true;
  } catch (e) {
    codeStorageAvailable = false;
    $("codeRecoveryNotice").textContent =
      "Browser storage is unavailable. These drafts cannot be reconnected after a reload.";
    return false;
  }
}
async function recoverCodeDrafts() {
  let saved, raw;
  try {
    raw = sessionStorage.getItem("groveCodeDrafts");
  } catch (e) {
    codeStorageAvailable = false;
    codeRecoveryPending = false;
    $("codeRecoveryNotice").textContent =
      "Browser storage is unavailable. Drafts cannot be reconnected after a reload.";
    return;
  }
  try {
    if (!raw) {
      codeRecoveryPending = false;
      return;
    }
    saved = JSON.parse(raw);
    if (
      !saved ||
      typeof saved.session !== "string" ||
      !Array.isArray(saved.proposals) ||
      !saved.proposals.length ||
      saved.proposals.length > 8 ||
      !saved.proposals.every((x) => typeof x === "string")
    )
      throw Error("Saved draft references are invalid.");
    codeRecoveryPending = true;
    $("codeRecoveryNotice").textContent = "Reconnecting reviewed drafts…";
    const result = await apiRequest("codeRecover", {
      session: saved.session,
      proposals: saved.proposals,
    });
    codeProposals = result.proposals.map((p) => ({
      ...p,
      session: saved.session,
    }));
    codeRecoveryPending = false;
    showCodeReview();
    const persisted = persistCodeDrafts();
    if (persisted)
      $("codeRecoveryNotice").textContent = result.unavailable
        ? `${result.unavailable} draft(s) could not be reconnected. They may have expired, been saved or discarded, or been lost on restart. Check the project before continuing.`
        : codeProposals.length
          ? "Reviewed drafts reconnected. Review them again before saving."
          : "";
  } catch (e) {
    codeRecoveryPending = true;
    $("codeRecoveryNotice").textContent =
      "Could not reconnect saved drafts: " +
      e.message +
      ". Retry, or forget the saved references after checking the project.";
  }
}
async function codeAction(action) {
  if (codeBusy) return;
  codeBusy = true;
  codeControls();
  $("codeMessage").textContent = [
    "codeDraft",
    "codeImprove",
    "codeExplain",
  ].includes(action)
    ? "Working with the model… this may take a while."
    : ["codeRun", "codeRunDraft"].includes(action)
      ? "Running tests in the configured container…"
      : "Working…";
  try {
    if (action === "codeInspect") {
      const path = value("inspectPath").trim();
      if (!path) throw Error("Enter a file path to inspect.");
      lastCodeInspection = null;
      $("inspectReport").hidden = true;
      $("inspectAnswer").hidden = true;
      $("inspectMessage").textContent = "Inspecting without running the file…";
      const result = await apiRequest(action, {
        path,
        strings: $("inspectStrings").checked,
        source: $("inspectSource").checked,
      });
      lastCodeInspection = result;
      $("inspectReport").hidden = false;
      $("inspectReport").textContent = JSON.stringify(result, null, 2);
      $("inspectMessage").textContent =
        "Inspection complete. The file was not run.";
      $("codeMessage").textContent = "Inspection complete.";
    } else if (action === "codeExplain") {
      if (
        !lastCodeInspection ||
        lastCodeInspection.path !== value("inspectPath").trim()
      )
        throw Error("Inspect this file first.");
      if (
        !confirm(
          "Send the displayed inspection report to the selected chat model? It may contain source text, filenames, or sensitive strings.",
        )
      )
        return;
      $("inspectMessage").textContent = "Asking the selected model…";
      $("inspectAnswer").hidden = true;
      const result = await apiRequest(action, {
        report: lastCodeInspection,
        question: value("inspectQuestion"),
        model: value("model"),
      });
      $("inspectAnswer").hidden = false;
      $("inspectAnswer").textContent = result.answer;
      $("inspectMessage").textContent =
        "Explanation ready. It may be incomplete or wrong.";
      $("codeMessage").textContent = "Explanation ready.";
    } else if (action === "codeFiles") {
      const result = await apiRequest(action);
      $("codeList").hidden = false;
      $("codeList").textContent =
        (result.files.join("\n") || "No visible files found.") +
        (result.limited
          ? "\nList is incomplete; not all files are shown."
          : "") +
        (result.errors?.length
          ? "\nCould not scan: " + result.errors.join(", ")
          : "");
      $("codeMessage").textContent = "Project files listed.";
    } else if (action === "codeRead") {
      const paths = codePaths("codePath");
      if (paths.length !== 1)
        throw Error("Enter exactly one file path to view.");
      const result = await apiRequest(action, { path: paths[0] });
      $("codeCurrent").hidden = false;
      $("codeCurrent").textContent = result.exists
        ? result.content
        : "This file does not exist yet.";
      $("codeMessage").textContent = "File checked.";
    } else if (action === "codeDraft") {
      if (codeRecoveryPending)
        throw Error("Reconnect or forget saved draft references first.");
      if (codeProposals.length)
        throw Error(
          "Apply or discard every current proposal before drafting another.",
        );
      const paths = codePaths("codePath"),
        references = codePaths("codeReferences"),
        request = value("codeRequest").trim(),
        session = value("session") || "default";
      if (!paths.length) throw Error("Enter at least one file path.");
      const result =
        paths.length === 1 && !references.length
          ? await apiRequest("codeDraft", {
              path: paths[0],
              request,
              model: value("model"),
              session,
            })
          : await apiRequest("codeDraftBatch", {
              paths,
              references,
              request,
              model: value("model"),
              session,
            });
      codeProposals = (result.proposals || [result]).map((p) => ({
        ...p,
        session,
      }));
      persistCodeDrafts();
      $("codeTestOutput").hidden = true;
      showCodeReview();
      $("codeMessage").textContent = "Review each proposed file before saving.";
    } else if (action === "codeRevise" || action === "codeImprove") {
      const proposal = codeProposals[0];
      if (!proposal) throw Error("Create a proposal first.");
      if (action === "codeImprove" && value("codeEdit") !== proposal.content)
        throw Error("Update the review from your edits first.");
      const fields =
        action === "codeRevise"
          ? { content: value("codeEdit") }
          : { feedback: value("codeFeedback").trim(), model: value("model") };
      const result = await apiRequest(action, {
        ...fields,
        proposal: proposal.proposal,
        session: proposal.session,
      });
      codeProposals[0] = { ...result, session: proposal.session };
      persistCodeDrafts();
      $("codeTestOutput").hidden = true;
      showCodeReview();
      $("codeMessage").textContent =
        "Draft updated. Review the new diff before saving.";
    } else if (action === "codeRun" || action === "codeRunDraft") {
      const testingDrafts = action === "codeRunDraft";
      if (!testingDrafts && codeProposals.length)
        throw Error(
          "Finish reviewing drafts first. Saved-project tests use saved files only.",
        );
      const proposal = codeProposals[0];
      if (
        testingDrafts &&
        (!proposal || value("codeEdit") !== proposal.content)
      )
        throw Error("Update the review from your edits before testing.");
      if (
        testingDrafts &&
        codeProposals.some((p) => p.session !== proposal.session)
      )
        throw Error("Pending drafts belong to different workspaces.");
      const names = testingDrafts ? codeProposals.map((p) => p.path) : [];
      const prompt = testingDrafts
        ? "Run Python tests on a copy containing ALL " +
          names.length +
          " pending drafts, including files not yet individually reviewed? Tests execute project code.\n\n" +
          names.join("\n")
        : "Run Python unittest discovery on a copy of the saved project in Docker? Tests execute project code.";
      if (!confirm(prompt)) return;
      const result = await apiRequest(
        action,
        testingDrafts
          ? {
              proposals: codeProposals.map((p) => p.proposal),
              session: proposal.session,
            }
          : {},
      );
      $("codeTestOutput").hidden = false;
      $("codeTestOutput").textContent =
        (testingDrafts
          ? "Tested pending drafts: " + (result.draft_files || names).join(", ")
          : "Tested saved project") +
        "\n" +
        result.message +
        "\nExit status: " +
        result.status +
        "\n" +
        result.output +
        "\nResults describe this snapshot only; files may change afterwards.";
      $("codeMessage").textContent = result.message;
    } else {
      const proposal = codeProposals[0];
      if (!proposal) throw Error("Create a proposal first.");
      if (action === "codeApply" && value("codeEdit") !== proposal.content)
        throw Error("Update the review from your edits before saving.");
      if (
        action === "codeDiscard" &&
        value("codeEdit") !== proposal.content &&
        !confirm("Discard this proposal and your unsaved draft edits?")
      )
        return;
      if (
        action === "codeApply" &&
        !confirm(
          "Save the reviewed changes to " +
            proposal.path +
            "? Other files will not be saved automatically.",
        )
      )
        return;
      const result = await apiRequest(action, {
        proposal: proposal.proposal,
        session: proposal.session,
      });
      $("codeMessage").textContent =
        action === "codeApply"
          ? "Saved " + result.path + "."
          : "Proposal discarded.";
      codeProposals.shift();
      persistCodeDrafts();
      $("codeTestOutput").hidden = true;
      showCodeReview();
      $("codeCurrent").hidden = true;
    }
  } catch (e) {
    $("codeMessage").textContent =
      action === "codeApply"
        ? "Could not confirm the save. Check the project file before retrying. " +
          e.message
        : e.message;
    if (["codeInspect", "codeExplain"].includes(action))
      $("inspectMessage").textContent = e.message;
  } finally {
    codeBusy = false;
    codeControls();
  }
}
async function openCodingEditor() {
  if (codeBusy || $("codeDialog").open) return;
  $("codeDialog").showModal();
  codeBusy = true;
  codeEnabled = false;
  codeTestReady = false;
  codeControls();
  try {
    const d = await apiRequest("codeInfo");
    $("codeRoot").textContent = "Project folder: " + d.root;
    $("codeTestInfo").textContent = d.test_detail;
    if (Array.isArray(d.coding_skills) && d.coding_skills.length) {
      const list = $("codeSkills");
      list.replaceChildren();
      for (const skill of d.coding_skills.slice(0, 100)) {
        if (!skill || typeof skill.title !== "string" || typeof skill.description !== "string") continue;
        const item = document.createElement("li");
        item.textContent = skill.title + ": " + skill.description;
        list.appendChild(item);
      }
    }
    codeTestReady = !!d.test_ready;
    codeEnabled = true;
    refreshReaGate();
    if (!codeProposals.length) await recoverCodeDrafts();
  } catch (e) {
    $("codeRoot").textContent = e.message;
  } finally {
    codeBusy = false;
    codeControls();
  }
}
$("codeRetry").onclick = async () => {
  if (codeBusy) return;
  codeBusy = true;
  codeControls();
  try {
    await recoverCodeDrafts();
  } finally {
    codeBusy = false;
    codeControls();
  }
};
$("codeForget").onclick = () => {
  if (
    !confirm(
      "Forget these saved draft references? This does not delete or save any project files. Unavailable drafts may remain on the server until they expire.",
    )
  )
    return;
  try {
    sessionStorage.removeItem("groveCodeDrafts");
    codeRecoveryPending = false;
    $("codeRecoveryNotice").textContent =
      "Saved draft references forgotten. Check project files before continuing.";
  } catch (e) {
    $("codeRecoveryNotice").textContent =
      "Could not clear browser storage: " + e.message;
  }
  codeControls();
};
window.addEventListener("beforeunload", (e) => {
  const p = codeProposals[0];
  if (p && (!codeStorageAvailable || value("codeEdit") !== p.content)) {
    e.preventDefault();
    e.returnValue = "";
  }
});
let reaAdminBusy = false;
async function refreshReaGate() {
  try {
    const d = await apiRequest("codeRea", { operation: "status" });
    const gated = d && d.gated;
    const picker = $("reaGateCommand");
    if (picker && d && Array.isArray(d.gated_commands) && !picker.options.length) {
      for (const name of d.gated_commands) {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = name;
        picker.append(option);
      }
    }
    $("reaAckStatus").textContent =
      gated && gated.acknowledged
        ? "REA gated operations are unlocked (acknowledged " + (gated.at || "previously") + ")."
        : "REA gated operations are locked until the acknowledgment above is recorded.";
  } catch (e) {
    $("reaAckStatus").textContent = "REA gated status unavailable: " + e.message;
  }
  refreshReaMcpStatus();
}
async function refreshReaMcpStatus() {
  try {
    const d = await apiRequest("reaMcpStatus");
    const el = $("reaMcpStatus");
    if (!el) return;
    el.textContent =
      d && d.unlocked
        ? "REA MCP session unlocked" +
          (d.running
            ? " and running (" + (d.tool_count ?? "?") + " tools)."
            : "; first call starts the server.")
        : "REA MCP session locked until the acknowledgment above is recorded." +
          (d && d.rea && d.rea.detail ? " " + d.rea.detail : "");
    const admin = d && d.admin;
    const box = $("reaAdminEnabled");
    if (box && admin && !reaAdminBusy) box.checked = admin.enabled === true;
    const ael = $("reaAdminStatus");
    if (ael) {
      ael.textContent = !admin
        ? "REA administration: status unavailable."
        : admin.enabled
          ? "REA administration is on" +
            (admin.launcher ? " (launcher: " + admin.launcher + ")" : "") +
            "."
          : admin.saved
            ? "REA administration is switched off. Turn on Enable REA to install/use the pinned rea-agents 7.1.0."
            : d.rea && d.rea.available
              ? "REA is configured outside the dashboard switch (environment launcher)."
              : "REA is not installed. Turn on Enable REA to install the pinned rea-agents 7.1.0 per-user into Grove's private folder (Node.js required).";
    }
  } catch (e) {
    const el = $("reaMcpStatus");
    if (el) el.textContent = "REA MCP status unavailable: " + e.message;
  }
}
$("reaAdminEnabled").onchange = async () => {
  const box = $("reaAdminEnabled");
  reaAdminBusy = true;
  box.disabled = true;
  $("reaAdminStatus").textContent = box.checked
    ? "Installing pinned rea-agents 7.1.0 per-user into Grove's private folder… this can take a few minutes."
    : "Turning REA administration off…";
  try {
    await apiRequest("reaAdminister", { enabled: box.checked }, { timeoutMs: 900000 });
  } catch (e) {
    $("reaAdminStatus").textContent = e.message;
    box.checked = !box.checked;
  } finally {
    reaAdminBusy = false;
    box.disabled = false;
    refreshReaGate();
  }
};
$("reaAckSave").onclick = async () => {
  if (!$("reaAckCheck").checked) {
    $("reaAckStatus").textContent = "Tick the acknowledgment box first.";
    return;
  }
  try {
    await apiRequest("reaAcknowledge", { acknowledge: true });
    await refreshReaGate();
  } catch (e) {
    $("reaAckStatus").textContent = e.message;
  }
};
$("reaGateRun").onclick = async () => {
  const command = $("reaGateCommand").value;
  let args = [];
  const raw = $("reaGateArgs").value.trim();
  if (raw) {
    try {
      args = JSON.parse(raw);
    } catch (e) {
      $("reaGateResult").textContent = "Arguments must be a JSON array of strings.";
      return;
    }
    if (!Array.isArray(args) || !args.every((item) => typeof item === "string")) {
      $("reaGateResult").textContent = "Arguments must be a JSON array of strings.";
      return;
    }
  }
  $("reaGateResult").textContent = "Running " + command + " ...";
  try {
    const result = await apiRequest("codeRea", { operation: "gated", command, args });
    $("reaGateResult").textContent =
      "Done: " + JSON.stringify(result.evidence).slice(0, 500);
  } catch (e) {
    $("reaGateResult").textContent = e.message;
  }
};
$("reaMcpLoad").onclick = async () => {
  try {
    const d = await apiRequest("reaMcpTools");
    const picker = $("reaMcpTool");
    picker.replaceChildren();
    for (const tool of (d && d.tools) || []) {
      const option = document.createElement("option");
      option.value = tool.name;
      option.textContent = tool.name;
      picker.append(option);
    }
    $("reaMcpResult").textContent = "Loaded " + ((d && d.count) || 0) + " MCP tools.";
    await refreshReaMcpStatus();
  } catch (e) {
    $("reaMcpResult").textContent = e.message;
  }
};
$("reaMcpCallBtn").onclick = async () => {
  let args = {};
  const raw = $("reaMcpArgs").value.trim();
  if (raw) {
    try {
      args = JSON.parse(raw);
    } catch (e) {
      $("reaMcpResult").textContent = "Arguments must be a JSON object.";
      return;
    }
    if (!args || typeof args !== "object" || Array.isArray(args)) {
      $("reaMcpResult").textContent = "Arguments must be a JSON object.";
      return;
    }
  }
  try {
    const result = await apiRequest("reaMcpCall", {
      tool: $("reaMcpTool").value,
      arguments: args,
    });
    $("reaMcpResult").textContent =
      "Done: " + JSON.stringify(result.result).slice(0, 500);
  } catch (e) {
    $("reaMcpResult").textContent = e.message;
  }
};
$("dlRun").onclick = async () => {
  const url = $("dlUrl").value.trim();
  if (!url) {
    $("dlStatus").textContent = "Paste a public HTTPS URL first.";
    return;
  }
  $("dlStatus").textContent = "Downloading to quarantine ...";
  try {
    const d = await apiRequest("downloadQuarantine", { url });
    $("dlStatus").textContent =
      "Quarantined " +
      d.name +
      " (" +
      d.size +
      " bytes, sha256 " +
      String(d.sha256 || "").slice(0, 16) +
      "..., scan: " +
      d.verdict +
      "). Never executed or installed.";
  } catch (e) {
    $("dlStatus").textContent = e.message;
  }
};
$("dlListBtn").onclick = async () => {
  try {
    const d = await apiRequest("quarantineList");
    const files = (d && d.files) || [];
    $("dlListOut").textContent = files.length
      ? files.map((f) => f.name + "  " + f.size + " bytes  scan:" + f.verdict).join("\n")
      : "Quarantine is empty.";
  } catch (e) {
    $("dlStatus").textContent = e.message;
  }
};
$("specRun").onclick = async () => {
  const path = $("specPath").value.trim();
  const text = $("specText").value.trim();
  if (!path && !text) {
    $("specStatus").textContent = "Give a workspace path or paste a spec first.";
    return;
  }
  $("specStatus").textContent = "Cataloging operations ...";
  try {
    const d = await apiRequest("openapiCatalog", path ? { path } : { text });
    $("specStatus").textContent =
      "Found " + d.count + " operations" +
      (d.truncated ? " (truncated at the cap)" : "") + ".";
    $("specOut").textContent = (d.operations || [])
      .map((o) => o.method + " " + o.path + "  " + o.operation_id)
      .join("\n");
  } catch (e) {
    $("specStatus").textContent = e.message;
  }
};
$("pdfRun").onclick = async () => {
  const name = $("pdfName").value.trim();
  const text = $("pdfText").value;
  if (!name || !text.trim()) {
    $("pdfStatus").textContent = "Give the document a name and some text first.";
    return;
  }
  $("pdfStatus").textContent = "Writing PDF ...";
  try {
    const d = await apiRequest("pdfWrite", { name, text });
    $("pdfStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, " + d.pages +
      " pages, sha256 " + String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("pdfStatus").textContent = e.message;
  }
};
$("chartRun").onclick = async () => {
  const name = $("chartName").value.trim();
  const text = $("chartText").value.trim();
  if (!name || !text) {
    $("chartStatus").textContent = "Give the chart a name and JSON spec first.";
    return;
  }
  $("chartStatus").textContent = "Writing chart ...";
  try {
    const d = await apiRequest("chartWrite", { name, text });
    $("chartStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, sha256 " +
      String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("chartStatus").textContent = e.message;
  }
};
$("cognitionRun").onclick = async () => {
  const tool = $("cognitionTool").value;
  const text = $("cognitionText").value.trim();
  if (!text) {
    $("cognitionStatus").textContent = "Give the tool a JSON spec first.";
    return;
  }
  try {
    JSON.parse(text);
  } catch (e) {
    $("cognitionStatus").textContent = "Spec must be JSON: " + e.message;
    return;
  }
  $("cognitionStatus").textContent = "Running " + tool + " ...";
  try {
    const d = await apiRequest("cognitionAnalyze", { tool, text });
    $("cognitionOutput").textContent = JSON.stringify(d, null, 2);
    $("cognitionStatus").textContent = tool + " done.";
  } catch (e) {
    $("cognitionStatus").textContent = e.message;
  }
};
$("docxRun").onclick = async () => {
  const name = $("docxName").value.trim();
  const text = $("docxText").value;
  if (!name || !text.trim()) {
    $("docxStatus").textContent = "Give the document a name and some text first.";
    return;
  }
  $("docxStatus").textContent = "Writing DOCX ...";
  try {
    const d = await apiRequest("docxWrite", { name, text });
    $("docxStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, sha256 " +
      String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("docxStatus").textContent = e.message;
  }
};
$("xlsxRun").onclick = async () => {
  const name = $("xlsxName").value.trim();
  const text = $("xlsxText").value.trim();
  if (!name || !text) {
    $("xlsxStatus").textContent = "Give the spreadsheet a name and JSON rows first.";
    return;
  }
  $("xlsxStatus").textContent = "Writing XLSX ...";
  try {
    const d = await apiRequest("xlsxWrite", { name, text });
    $("xlsxStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, " + d.rows +
      " rows, sha256 " + String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("xlsxStatus").textContent = e.message;
  }
};
$("epubRun").onclick = async () => {
  const name = $("epubName").value.trim();
  const text = $("epubText").value;
  if (!name || !text.trim()) {
    $("epubStatus").textContent = "Give the book a name and some text first.";
    return;
  }
  $("epubStatus").textContent = "Writing EPUB ...";
  try {
    const d = await apiRequest("epubWrite", { name, text });
    $("epubStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, " + d.chapters +
      " chapters, sha256 " + String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("epubStatus").textContent = e.message;
  }
};
for (const [prefix, action, label, field] of [
  ["pptx", "pptxWrite", "slides", "slides"],
  ["notebook", "notebookWrite", "cells", "cells"],
]) {
  $(prefix + "Run").onclick = async () => {
    const name = $(prefix + "Name").value.trim();
    const text = $(prefix + "Text").value.trim();
    if (!name || !text) {
      $(prefix + "Status").textContent = "Give it a name and JSON first.";
      return;
    }
    $(prefix + "Status").textContent = "Writing ...";
    try {
      const d = await apiRequest(action, { name, text });
      $(prefix + "Status").textContent =
        "Wrote " + d.path + " (" + d.size + " bytes, " + d[field] +
        " " + label + ", sha256 " + String(d.sha256 || "").slice(0, 16) + "...).";
    } catch (e) {
      $(prefix + "Status").textContent = e.message;
    }
  };
}
for (const prefix of ["doc", "md"]) {
  $(prefix + "Run").onclick = async () => {
    const name = $(prefix + "Name").value.trim();
    const text = $(prefix + "Text").value;
    if (!name || !text.trim()) {
      $(prefix + "Status").textContent = "Give it a name and some text first.";
      return;
    }
    $(prefix + "Status").textContent = "Writing ...";
    try {
      const d = await apiRequest(prefix + "Write", { name, text });
      $(prefix + "Status").textContent =
        "Wrote " + d.path + " (" + d.size + " bytes, sha256 " +
        String(d.sha256 || "").slice(0, 16) + "...).";
    } catch (e) {
      $(prefix + "Status").textContent = e.message;
    }
  };
}
for (const [prefix, field, label] of [
  ["png", "pattern", "pattern"],
  ["wav", "seconds", "seconds"],
]) {
  $(prefix + "Run").onclick = async () => {
    const name = $(prefix + "Name").value.trim();
    const text = $(prefix + "Text").value.trim();
    if (!name || !text) {
      $(prefix + "Status").textContent = "Give it a name and JSON first.";
      return;
    }
    $(prefix + "Status").textContent = "Writing ...";
    try {
      const d = await apiRequest(prefix + "Write", { name, text });
      $(prefix + "Status").textContent =
        "Wrote " + d.path + " (" + d.size + " bytes, " + label + " " +
        d[field] + ", sha256 " + String(d.sha256 || "").slice(0, 16) + "...).";
    } catch (e) {
      $(prefix + "Status").textContent = e.message;
    }
  };
}
$("convertRun").onclick = async () => {
  const name = $("convertName").value.trim();
  const text = $("convertText").value;
  const target = $("convertTarget").value;
  if (!name || !text.trim()) {
    $("convertStatus").textContent = "Give it a name and some input first.";
    return;
  }
  $("convertStatus").textContent = "Converting ...";
  try {
    const d = await apiRequest("convertWrite", { name, text, target });
    $("convertStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, sha256 " +
      String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("convertStatus").textContent = e.message;
  }
};
$("buildRun").onclick = async () => {
  const name = $("buildName").value.trim();
  const text = $("buildText").value.trim();
  const kind = $("buildKind").value;
  if (!name || !text) {
    $("buildStatus").textContent = "Give it a name and a JSON spec first.";
    return;
  }
  $("buildStatus").textContent = "Writing build file ...";
  try {
    const d = await apiRequest("buildWrite", { name, text, kind });
    $("buildStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, sha256 " +
      String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("buildStatus").textContent = e.message;
  }
};
$("templateRun").onclick = async () => {
  const name = $("templateName").value.trim();
  const text = $("templateText").value;
  const values = $("templateValues").value.trim();
  if (!name || !text.trim()) {
    $("templateStatus").textContent = "Give it a name and a template first.";
    return;
  }
  $("templateStatus").textContent = "Rendering ...";
  try {
    const d = await apiRequest("templateWrite", { name, text, values });
    $("templateStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, " + d.substitutions +
      " substitutions, sha256 " + String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("templateStatus").textContent = e.message;
  }
};
$("exploitRun").onclick = async () => {
  const name = $("exploitName").value.trim();
  let text = $("exploitText").value.trim();
  if (!name || !text) {
    $("exploitStatus").textContent = "Give the probe a name and a JSON spec first.";
    return;
  }
  try {
    const spec = JSON.parse(text);
    spec.authorized = $("exploitAuthorized").checked;
    text = JSON.stringify(spec);
  } catch (e) {
    $("exploitStatus").textContent = "Spec must be JSON: " + e.message;
    return;
  }
  $("exploitStatus").textContent = "Generating probe ...";
  try {
    const d = await apiRequest("exploitPoc", { name, text });
    $("exploitStatus").textContent =
      "Wrote " + d.path + " and " + d.report_name + " for " + d.target +
      " (" + d.vuln_class + ", canary " + d.canary + ").";
  } catch (e) {
    $("exploitStatus").textContent = e.message;
  }
};
$("replicaRun").onclick = async () => {
  const name = $("replicaName").value.trim();
  const target = $("replicaTarget").value.trim();
  if (!name || !target) {
    $("replicaStatus").textContent = "Give the bundle a name and a target host first.";
    return;
  }
  $("replicaStatus").textContent = "Preparing replica bundle ...";
  try {
    const d = await apiRequest("replicaWrite", {
      name,
      target,
      installer_confirmed: $("replicaConfirm").checked,
    });
    $("replicaStatus").textContent =
      "Wrote " + d.path + " (" + d.files + " files, sha256 " +
      String(d.sha256 || "").slice(0, 16) + "...) for " + d.target + ".";
  } catch (e) {
    $("replicaStatus").textContent = e.message;
  }
};
for (const [prefix, action] of [
  ["hostmod", "hostModWrite"],
  ["persist", "persistWrite"],
]) {
  $(prefix + "Run").onclick = async () => {
    const name = $(prefix + "Name").value.trim();
    const text = $(prefix + "Text").value.trim();
    const kind = $(prefix + "Kind").value;
    if (!name || !text) {
      $(prefix + "Status").textContent = "Give it a bundle name and a JSON spec first.";
      return;
    }
    $(prefix + "Status").textContent = "Writing bundle ...";
    try {
      const d = await apiRequest(action, {
        name, text, kind,
        installer_confirmed: $(prefix + "Confirm").checked,
      });
      $(prefix + "Status").textContent =
        "Wrote " + d.path + " (" + d.files.length + " files: " +
        d.files.map((f) => f.name).join(", ") + ").";
    } catch (e) {
      $(prefix + "Status").textContent = e.message;
    }
  };
}
$("credRun").onclick = async () => {
  const operation = $("credOperation").value;
  const payload = {
    operation,
    credential_name: $("credName").value.trim(),
    secret: $("credSecret").value,
    passphrase: $("credPassphrase").value,
    new_passphrase: $("credNewPassphrase").value,
  };
  const ttl = $("credTtl").value.trim();
  if (ttl) payload.ttl_days = Number(ttl);
  $("credStatus").textContent = "Working ...";
  try {
    const d = await apiRequest("credential", payload);
    $("credStatus").textContent =
      operation === "list"
        ? "Credentials: " + (d.credentials.map((c) => c.name).join(", ") || "(none)")
        : operation === "get"
          ? "Retrieved (shown once): " + d.value
          : "Done: " + JSON.stringify(d);
  } catch (e) {
    $("credStatus").textContent = e.message;
  }
};
$("mailRun").onclick = async () => {
  const operation = $("mailOperation").value;
  const port = $("mailPort").value.trim();
  const payload = {
    operation,
    host: $("mailHost").value.trim(),
    username: $("mailUsername").value.trim(),
    credential_name: $("mailCredName").value.trim(),
    passphrase: $("mailPassphrase").value,
    sender: $("mailSender").value.trim(),
    subject: $("mailSubject").value,
    text: $("mailBody").value,
    recipients: JSON.stringify(
      $("mailRecipients").value.split(",").map((s) => s.trim()).filter(Boolean)),
  };
  if (port) payload.port = Number(port);
  $("mailStatus").textContent = "Working ...";
  try {
    const d = await apiRequest("mail", payload);
    $("mailStatus").textContent =
      operation === "send"
        ? "Sent to " + d.sent + " recipient(s)" + (d.refused.length ? "; refused: " + d.refused.join(", ") : "") + "."
        : d.messages.map((m) => m.date + " — " + m.from + " — " + m.subject).join("\n") || "(no messages)";
  } catch (e) {
    $("mailStatus").textContent = e.message;
  }
};
$("odtRun").onclick = async () => {
  const name = $("odtName").value.trim();
  const text = $("odtText").value;
  if (!name || !text.trim()) {
    $("odtStatus").textContent = "Give the document a name and some text first.";
    return;
  }
  $("odtStatus").textContent = "Writing ODT ...";
  try {
    const d = await apiRequest("odtWrite", { name, text });
    $("odtStatus").textContent =
      "Wrote " + d.path + " (" + d.size + " bytes, sha256 " +
      String(d.sha256 || "").slice(0, 16) + "...).";
  } catch (e) {
    $("odtStatus").textContent = e.message;
  }
};
$("reaAckRevoke").onclick = async () => {
  try {
    await apiRequest("reaRevokeAck");
    $("reaAckCheck").checked = false;
    await refreshReaGate();
  } catch (e) {
    $("reaAckStatus").textContent = e.message;
  }
};
for (const [id, action] of [
  ["codeRead", "codeRead"],
  ["codeFiles", "codeFiles"],
  ["codeInspect", "codeInspect"],
  ["codeExplain", "codeExplain"],
  ["codeDraft", "codeDraft"],
  ["codeApply", "codeApply"],
  ["codeDiscard", "codeDiscard"],
  ["codeRevise", "codeRevise"],
  ["codeImprove", "codeImprove"],
  ["codeRun", "codeRun"],
  ["codeRunDraft", "codeRunDraft"],
])
  $(id).onclick = () => codeAction(action);
function resetInspection() {
  lastCodeInspection = null;
  $("inspectReport").hidden = true;
  $("inspectAnswer").hidden = true;
  $("inspectMessage").textContent = "Inspect again to use these options.";
  codeControls();
}
$("inspectPath").oninput = resetInspection;
$("inspectStrings").onchange = resetInspection;
$("inspectSource").onchange = resetInspection;
$("codeEdit").oninput = () => {
  if (codeProposals.length && value("codeEdit") !== codeProposals[0].content)
    $("codeTestOutput").hidden = true;
  codeControls();
};
$("codeUndo").onclick = () => {
  if (codeProposals.length) {
    $("codeEdit").value = codeProposals[0].content;
    codeControls();
  }
};
