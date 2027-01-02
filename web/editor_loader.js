/* Optional editors load once, on demand. Late loads cannot cause duplicate execution. */
const editorAssets = new Map(),
  editorLoads = new Map();
const editorDefinitions = {
  icm: {button: "openIcm", template: "icmTemplate", files: ["icm"], open: () => openIcmEditor()},
  applications: {button: "openApplications", template: "applicationTemplate", files: ["applications"], open: () => openApplicationBuilder()},
  coding: {
    button: "openCode",
    template: "codeTemplate",
    files: ["coding"],
    open: () => openCodingEditor(),
  },
  writing: {
    button: "openWriting",
    template: "writingTemplate",
    files: ["writing_recovery", "writing"],
    open: () => openWritingEditor(),
  },
};
function loadEditorAsset(name) {
  if (editorAssets.has(name)) return editorAssets.get(name);
  const promise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const url = "/assets/" + name + ".js";
    const versions = $("assetVersions");
    script.src = versions ? JSON.parse(versions.textContent)[url] || url : url;
    script.async = false;
    script.onload = () => resolve();
    script.onerror = () => {
      script.remove();
      editorAssets.delete(name);
      reject(
        Error(
          "Could not load editor tools. Check the connection, then try opening the tool again.",
        ),
      );
    };
    document.head.append(script);
  });
  editorAssets.set(name, promise);
  return promise;
}
function loadEditor(name) {
  const template = $(editorDefinitions[name].template);
  if (template) {
    template.replaceWith(template.content.cloneNode(true));
  }
  if (!editorLoads.has(name)) {
    const operation = (async () => {
      for (const asset of editorDefinitions[name].files)
        await loadEditorAsset(asset);
    })().catch((error) => {
      editorLoads.delete(name);
      throw error;
    });
    editorLoads.set(name, operation);
  }
  // Keep the underlying load registered after a UI timeout: if it arrives late,
  // the next click waits for it instead of declaring the same globals twice.
  let timer;
  return Promise.race([
    editorLoads.get(name),
    new Promise((resolve, reject) => {
      timer = setTimeout(
        () =>
          reject(
            Error(
              "Editor loading timed out. Check the connection and try opening the tool again.",
            ),
          ),
        10000,
      );
    }),
  ]).finally(() => clearTimeout(timer));
}
async function openOptionalEditor(name) {
  enableDialogStyles();
  const definition = editorDefinitions[name],
    button = $(definition.button);
  if (button.disabled) return;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  $("editorLoadStatus").textContent = "Loading " + name + " tools…";
  try {
    await loadEditor(name);
    $("editorLoadStatus").textContent = "";
    await definition.open();
  } catch (error) {
    $("editorLoadStatus").textContent = error.message;
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}
for (const [name, definition] of Object.entries(editorDefinitions)) {
  $(definition.button).onclick = () => openOptionalEditor(name);
}
