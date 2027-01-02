$("internetSearch").onclick = () => {
  const query = value("internetQuery").trim();
  if (!query) return;
  if (
    confirm(
      "Send this query to " +
        (value("internetSource") === "wiki" ? "Wikipedia" : "GitHub") +
        "? Conversation history is not included.",
    )
  )
    run("ask", "/online " + value("internetSource") + " " + query);
};
$("quickBooks").onclick = () => openTool("bookPanel");
$("quickMath").onclick = () => openTool("stemPanel");
$("feed").onclick = (e) => {
  if (e.target.tagName === "BUTTON") run("ask", e.target.textContent);
};
document.querySelector("form").onsubmit = (e) => {
  e.preventDefault();
  if (value("text").trim()) run("ask", value("text"));
};
$("mic").onclick = () => run("listen");
$("wakeToggle").onclick = () => toggleWake();
$("cam").onclick = () => run("ask", "camera");
$("model").onchange = updateChatBadge;
$("autoChatSettings").addEventListener("toggle", async () => {
  if (!$("autoChatSettings").open) return;
  try {
    await loadEditorAsset("chat_routing");
  } catch (error) {
    $("autoChatStatus").textContent = error.message + " Close and reopen this section to retry.";
  }
});
$("session").onchange = () => run("history");
$("clear").onclick = () => {
  if (
    confirm(
      "Clear this workspace? This permanently removes its conversations, notes, saved answers, reminders, learned passages and imported books. Other workspaces and model files are not affected.",
    )
  )
    run("clear");
};
if (location.hostname.endsWith(".e2b.app")) {
  let session;
  try {
    session = localStorage.getItem("groveSession");
    if (!session) {
      session = crypto.randomUUID();
      localStorage.setItem("groveSession", session);
    }
  } catch (e) {
    session = crypto.randomUUID();
    $("notice").textContent =
      "Browser storage is unavailable. This workspace name lasts only until you reload; copy it to reconnect.";
  }
  $("session").value = session;
}
// Give essential status/history requests priority over saved-job polling.
// A timer fallback also releases recovery in background tabs without animation frames.
const startupRecoveryReady = new Promise((resolve) => {
  const fallback = setTimeout(resolve, 250);
  requestAnimationFrame(() =>
    setTimeout(() => {
      clearTimeout(fallback);
      resolve();
    }, 0),
  );
});
refresh().finally(scheduleStatus);
run("history");
resumeJobs(startupRecoveryReady);

$("researchPanel").addEventListener("toggle",async()=>{
  if (!$("researchPanel").open) return;
  try {
    await loadEditorAsset("research");
    $("researchControls").disabled=false;
  } catch(error) { $("researchStatus").textContent=error.message+" Close and reopen this section to retry."; }
});
