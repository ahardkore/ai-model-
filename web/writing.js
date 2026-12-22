let writingBusy = false,
  writingDirty = false;
function writingControls() {
  for (const id of [
    "writeGenerate",
    "writeNotes",
    "writeDoc",
    "writeInstruction",
    "writeContext",
    "writePassage",
    "writeAppend",
    "writeDiscard",
    "writeImport",
    "writeBackup",
    "writeExport",
    "writeRecoveryToggle",
  ])
    $(id).disabled = writingBusy;
  recoveryButtons();
}
function writingCount() {
  for (const [id, limit] of [
    ["writeNotes", 500],
    ["writeInstruction", 300],
  ])
    $(id + "Bytes").textContent =
      new TextEncoder().encode(value(id)).length +
      " / " +
      limit +
      " UTF-8 bytes";
  const text = value("writeDoc");
  $("writeCount").textContent =
    (text.trim() ? text.trim().split(/\s+/).length : 0) +
    " words · " +
    new TextEncoder().encode(text).length +
    " UTF-8 bytes";
}
function writingChanged() {
  writingDirty = true;
  writingCount();
  writingRecoveryChanged();
}
function writingTail(text, limit) {
  let size = 0,
    out = [];
  const encoder = new TextEncoder();
  for (const ch of Array.from(text).reverse()) {
    const n = encoder.encode(ch).length;
    if (size + n > limit) break;
    size += n;
    out.push(ch);
  }
  return out.reverse().join("");
}
function openWritingEditor() {
  if (!openWritingRecovery()) return;
  $("writingDialog").showModal();
  writingCount();
}
for (const id of ["writeDoc", "writeNotes", "writeInstruction", "writePassage"])
  $(id).addEventListener("input", writingChanged);
$("writeGenerate").onclick = async () => {
  if (writingBusy) return;
  if (
    !$("writeReview").hidden &&
    !confirm(
      "Replace the pending passage? It has not been added to the document.",
    )
  )
    return;
  const instruction = value("writeInstruction"),
    notes = value("writeNotes"),
    excerpt = writingTail(
      value("writeDoc"),
      Number(value("writeContext")) || 0,
    ),
    encoder = new TextEncoder();
  if (
    !instruction.trim() ||
    encoder.encode(instruction).length > 300 ||
    encoder.encode(notes).length > 500
  ) {
    $("writeStatus").textContent =
      "Enter instructions up to 300 UTF-8 bytes and notes up to 500 UTF-8 bytes.";
    return;
  }
  if (
    !confirm(
      "Send your instructions, continuity notes and the last " +
        encoder.encode(excerpt).length +
        " UTF-8 bytes of the document to the selected model?",
    )
  )
    return;
  writingBusy = true;
  writingControls();
  $("writeStatus").textContent = "Generating a passage…";
  try {
    const result = await apiRequest("writePassage", {
      model: value("model"),
      instruction,
      notes,
      excerpt,
    });
    $("writePassage").value = result.passage;
    $("writeReview").hidden = false;
    writingDirty = true;
    writingRecoveryChanged();
    $("writeStatus").textContent =
      "Review this passage before adding it. It may end abruptly or contradict earlier text.";
  } catch (e) {
    $("writeStatus").textContent = e.message;
  } finally {
    writingBusy = false;
    writingControls();
  }
};
$("writeAppend").onclick = () => {
  const p = value("writePassage");
  if (!p.trim()) return;
  const doc = value("writeDoc");
  if (
    (doc + "\n\n" + p).length > 500000 ||
    new TextEncoder().encode(doc + "\n\n" + p).length > 1048576
  ) {
    $("writeStatus").textContent =
      "Document limit is 500,000 characters or 1 MiB for appending. Export and start a new file.";
    return;
  }
  $("writeDoc").value = doc + (doc.trim() ? "\n\n" : "") + p;
  $("writePassage").value = "";
  $("writeReview").hidden = true;
  writingChanged();
  $("writeStatus").textContent = "Passage added; download a backup to keep it.";
};
$("writeDiscard").onclick = () => {
  if (confirm("Discard the pending passage?")) {
    $("writePassage").value = "";
    $("writeReview").hidden = true;
    writingChanged();
  }
};
$("writeBackup").onclick = () => {
  downloadFile(
    "grove-writing-project.json",
    JSON.stringify(
      {
        format: "grove-writing-1",
        document: value("writeDoc"),
        notes: value("writeNotes"),
        instruction: value("writeInstruction"),
        passage: $("writeReview").hidden ? null : value("writePassage"),
      },
      null,
      2,
    ),
    "application/json;charset=utf-8",
  );
  $("writeStatus").textContent =
    "Project backup download requested. Verify the download before closing.";
};
$("writeExport").onclick = () => {
  downloadFile(
    "grove-document.txt",
    value("writeDoc"),
    "text/plain;charset=utf-8",
  );
  $("writeStatus").textContent =
    "Text download requested; notes and pending passage are not included.";
};
$("writeImport").onchange = async (e) => {
  const input = e.target,
    file = input.files[0];
  if (!file) return;
  try {
    if (file.size > 8388608) throw Error("Choose a file no larger than 8 MiB.");
    if (
      (writingDirty ||
        value("writeDoc") ||
        value("writeNotes") ||
        !$("writeReview").hidden) &&
      !confirm("Replace current writing and notes with this file?")
    )
      return;
    writingBusy = true;
    writingControls();
    const text = new TextDecoder("utf-8", { fatal: true }).decode(
      await file.arrayBuffer(),
    );
    let data;
    if (file.name.toLowerCase().endsWith(".json")) {
      data = JSON.parse(text);
      if (
        !data ||
        data.format !== "grove-writing-1" ||
        !["document", "notes", "instruction"].every(
          (k) => typeof data[k] === "string",
        ) ||
        (data.passage !== null && typeof data.passage !== "string")
      )
        throw Error("Not a valid Grove writing project.");
    } else data = { document: text, notes: "", instruction: "", passage: null };
    if (
      data.document.length > 500000 ||
      new TextEncoder().encode(data.notes).length > 500 ||
      new TextEncoder().encode(data.instruction).length > 300 ||
      new TextEncoder().encode(data.passage || "").length > 16000
    )
      throw Error("Project fields exceed the editor limits.");
    $("writeDoc").value = data.document;
    $("writeNotes").value = data.notes;
    $("writeInstruction").value = data.instruction;
    $("writePassage").value = data.passage || "";
    $("writeReview").hidden = data.passage === null;
    writingChanged();
    $("writeStatus").textContent =
      "Opened. Download a backup to preserve any further changes.";
  } catch (err) {
    $("writeStatus").textContent = err.message;
  } finally {
    writingBusy = false;
    writingControls();
    input.value = "";
  }
};
window.addEventListener("beforeunload", (e) => {
  if (writingDirty || writingBusy) {
    e.preventDefault();
    e.returnValue = "";
  }
});
