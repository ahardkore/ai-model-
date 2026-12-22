/* Section shortcuts, kept separate from chat, jobs and training behavior. */
function navigateSection(section) {
  switch (section) {
    case "chat":
      $("text").scrollIntoView({ block: "center" });
      $("text").focus({ preventScroll: true });
      break;
    case "library":
      openTool("bookPanel");
      $("bookPanel").querySelector("summary").focus({ preventScroll: true });
      break;
    case "training":
      $("openTraining").click();
      break;
    case "workspace":
      openHub("boardTab");
      break;
    case "system":
      openHub("healthTab");
      break;
  }
}
for (const button of document.querySelectorAll("[data-section]")) {
  button.addEventListener("click", () =>
    navigateSection(button.dataset.section),
  );
}
