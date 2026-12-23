/* Opt-in, workspace-scoped browser recovery. Never restores or sends text automatically. */
let recoverySession = null,
  recoveryEnabled = false,
  recoveryPending = false;
let recoverySaved = null,
  recoveryTimer = null;
const recoveryKey = (session) =>
  "grove-writing-recovery:" + encodeURIComponent(session);
function recoveryMessage(text) {
  $("writeRecoveryStatus").textContent = text;
}
function recoveryButtons() {
  $("writeRecoveryToggle").checked = recoveryEnabled;
  $("writeRecoveryRestore").disabled = writingBusy || !recoveryPending;
  $("writeRecoveryDelete").disabled = writingBusy || !recoverySaved;
}
function recoveryProject() {
  return {
    format: "grove-writing-1",
    document: value("writeDoc"),
    notes: value("writeNotes"),
    instruction: value("writeInstruction"),
    passage: $("writeReview").hidden ? null : value("writePassage"),
  };
}
function validRecoveryProject(data) {
  const bytes = (text) => new TextEncoder().encode(text).length;
  return (
    data &&
    data.format === "grove-writing-1" &&
    ["document", "notes", "instruction"].every(
      (key) => typeof data[key] === "string",
    ) &&
    (data.passage === null || typeof data.passage === "string") &&
    data.document.length <= 500000 &&
    bytes(data.document) <= 1048576 &&
    bytes(data.notes) <= 500 &&
    bytes(data.instruction) <= 300 &&
    bytes(data.passage || "") <= 16000
  );
}
function recoveryFailure() {
  clearTimeout(recoveryTimer);
  recoveryEnabled = false;
  recoveryButtons();
  recoveryMessage(
    "Browser recovery is unavailable or full. Your editor text is unchanged. Download a project backup.",
  );
}
function saveWritingRecovery() {
  clearTimeout(recoveryTimer);
  if (!recoveryEnabled || recoveryPending || recoverySession === null) return;
  const project = recoveryProject();
  if (!validRecoveryProject(project)) {
    recoveryMessage(
      "Not saved: recovery fields exceed editor limits. Download a backup; any earlier recovery copy is unchanged.",
    );
    return;
  }
  try {
    const record = { version: 1, enabled: true, savedAt: Date.now(), project };
    localStorage.setItem(recoveryKey(recoverySession), JSON.stringify(record));
    recoverySaved = record;
    recoveryButtons();
    recoveryMessage(
      "Recovery copy saved in this browser for workspace " +
        recoverySession +
        ". Keep downloaded backups too.",
    );
  } catch (error) {
    recoveryFailure();
  }
}
function writingRecoveryChanged() {
  clearTimeout(recoveryTimer);
  if (recoveryEnabled && !recoveryPending)
    recoveryTimer = setTimeout(saveWritingRecovery, 1000);
}
function openWritingRecovery() {
  const session = sessionName();
  if (recoverySession === session) return true;
  if (recoverySession !== null && writingBusy) {
    alert(
      "A writing operation is still running for the previous workspace. Wait for it to finish before switching the writing editor.",
    );
    return false;
  }
  if (
    recoverySession !== null &&
    (writingDirty ||
      value("writeDoc") ||
      value("writeNotes") ||
      !$("writeReview").hidden)
  ) {
    if (
      !confirm(
        "Switch the writing editor to workspace " +
          session +
          "? Download a backup first. Unsaved text will be cleared; an enabled recovery copy stays with its original workspace.",
      )
    )
      return false;
    saveWritingRecovery();
    for (const id of [
      "writeDoc",
      "writeNotes",
      "writeInstruction",
      "writePassage",
    ])
      $(id).value = "";
    $("writeReview").hidden = true;
    writingDirty = false;
  }
  clearTimeout(recoveryTimer);
  recoverySession = session;
  recoverySaved = null;
  recoveryPending = false;
  recoveryEnabled = false;
  try {
    const raw = localStorage.getItem(recoveryKey(session));
    if (raw !== null) {
      recoverySaved = { invalid: true };
      if (raw.length > 2097152) throw Error("Oversized recovery record");
      const record = JSON.parse(raw);
      if (
        !record ||
        record.version !== 1 ||
        record.enabled !== true ||
        !validRecoveryProject(record.project)
      )
        throw Error("Invalid recovery record");
      recoverySaved = record;
      recoveryEnabled = true;
      recoveryPending = true;
      recoveryMessage(
        "A recovery draft is available for this workspace. Restore it explicitly, or delete it before saving a new draft.",
      );
    } else
      recoveryMessage(
        "Recovery is off. Nothing is saved to browser storage unless you enable it.",
      );
    recoveryButtons();
  } catch (error) {
    recoveryFailure();
  }
  return true;
}
$("writeRecoveryToggle").onchange = () => {
  if (!$("writeRecoveryToggle").checked) {
    if (
      recoverySaved &&
      !confirm(
        "Turn off recovery and delete this workspace’s browser recovery copy? The editor text is kept.",
      )
    ) {
      recoveryButtons();
      return;
    }
    deleteWritingRecovery(false);
    return;
  }
  if (
    !confirm(
      "Save this workspace’s writing, notes and pending passage as plaintext in this browser? Anyone using this browser profile may access it. No copy is sent to Grove’s server.",
    )
  ) {
    recoveryButtons();
    return;
  }
  recoveryEnabled = true;
  recoveryButtons();
  saveWritingRecovery();
};
function deleteWritingRecovery(confirmFirst = true) {
  if (
    confirmFirst &&
    !confirm(
      "Delete this workspace’s browser recovery copy and turn recovery off? The editor text and downloaded files are unchanged.",
    )
  )
    return;
  clearTimeout(recoveryTimer);
  try {
    localStorage.removeItem(recoveryKey(recoverySession));
    recoverySaved = null;
    recoveryPending = false;
    recoveryEnabled = false;
    recoveryButtons();
    recoveryMessage(
      "Browser recovery copy deleted; recovery is off. Editor text and downloaded backups are unchanged.",
    );
  } catch (error) {
    recoveryFailure();
  }
}
$("writeRecoveryDelete").onclick = () => deleteWritingRecovery();
$("writeRecoveryRestore").onclick = () => {
  if (
    !recoverySaved ||
    writingBusy ||
    !validRecoveryProject(recoverySaved.project)
  )
    return;
  if (
    (writingDirty || value("writeDoc") || value("writeNotes")) &&
    !confirm(
      "Replace current editor text with the saved browser recovery draft?",
    )
  )
    return;
  const data = recoverySaved.project;
  $("writeDoc").value = data.document;
  $("writeNotes").value = data.notes;
  $("writeInstruction").value = data.instruction;
  $("writePassage").value = data.passage || "";
  $("writeReview").hidden = data.passage === null;
  recoveryPending = false;
  writingChanged();
  recoveryButtons();
  recoveryMessage(
    "Recovery draft restored to the editor. Review it and download a backup.",
  );
};
$("writingDialog").addEventListener("close", saveWritingRecovery);
window.addEventListener("pagehide", saveWritingRecovery);
