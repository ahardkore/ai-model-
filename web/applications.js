/* Application generation stays separate from live coding and deployment. */
let applicationProject = null, applicationFiles = {}, applicationSession = null,
  applicationBusy = false, applicationPath = "", applicationPlan = null;
const applicationDirty = () => applicationPath && $("applicationContent").value !== applicationFiles[applicationPath];
function applicationContext() {
  if (sessionName() !== applicationSession) throw Error("Workspace changed. Close and reopen Create application to load this workspace's projects.");
}
function applicationRender(data) {
  applicationProject = data.project;
  applicationFiles = data.files || {};
  const names = Object.keys(applicationFiles);
  $("applicationResearchIds").value=(applicationProject.research_ids || []).join("\n");
  $("applicationFile").replaceChildren(...names.map(name => {
    const option = document.createElement("option"); option.value = name; option.textContent = name; return option;
  }));
  applicationPath = names.includes(applicationPath) ? applicationPath : names.includes("app.py") ? "app.py" : names[0] || "";
  $("applicationFile").value=applicationPath;
  $("applicationContent").value = applicationFiles[applicationPath] || "";
  $("applicationPlan").textContent=applicationProject.plan ? JSON.stringify(applicationProject.plan,null,2) : "No saved model plan; this project uses the supplied file list.";
  $("applicationSummary").textContent = `${applicationProject.kind} · ${applicationProject.status} · revision ${applicationProject.revision || "not generated"} · ${applicationProject.description}`;
  $("applicationHistory").replaceChildren(...(data.history?.revisions || []).map(revision => {
    const option=document.createElement("option"); option.value=revision.revision;
    option.textContent=`${revision.revision} · ${revision.status} · ${revision.paths.length} files`; return option;
  }));
  $("applicationDependencies").textContent=JSON.stringify(data.dependencies || {},null,2);
  $("applicationQuality").textContent=JSON.stringify(data.quality || {},null,2);
  $("applicationEvidence").textContent = JSON.stringify({checks:applicationProject.checks,tests:applicationProject.test_result,rea:applicationProject.rea_result,limitations:applicationProject.limitations},null,2);
}
async function applicationSend(action, extra = {}) {
  applicationContext();
  const result = await apiRequest(action,{session:applicationSession,...extra});
  applicationContext();
  return result;
}
async function applicationLoad() {
  const result = await applicationSend("appList");
  $("applicationList").replaceChildren(...result.projects.map(project => {
    const option = document.createElement("option"); option.value=project.id;
    option.textContent=`${project.kind}: ${project.description.slice(0,100)} (${project.status})`; return option;
  }));
}
async function applicationOperation(work) {
  if (applicationBusy) return;
  applicationBusy = true;
  for (const button of $("applicationDialog").querySelectorAll("button")) if (button.id !== "closeApplications") button.disabled=true;
  $("applicationContent").disabled = true;
  $("applicationFile").disabled = true;
  $("applicationStatus").textContent="Working in the development project…";
  try { applicationContext(); await work(); applicationContext(); $("applicationStatus").textContent="Finished. See revision status and evidence below; deployment remains manual."; }
  catch(error) { $("applicationStatus").textContent=error.message; }
  finally {
    applicationBusy=false;
    for (const button of $("applicationDialog").querySelectorAll("button")) button.disabled=false;
    $("applicationControls").disabled = !applicationProject;
    $("applicationContent").disabled=false;
    $("applicationFile").disabled=false;
  }
}
async function applicationRefresh() {
  applicationRender(await applicationSend("appOpen",{application:applicationProject.id}));
}
function applicationRequireSaved() {
  if (applicationDirty()) throw Error("Save your edited file as a new revision before switching projects, generating, testing or exporting.");
}
async function openApplicationBuilder() {
  if (applicationBusy || $("applicationDialog").open) return;
  $("applicationDialog").showModal();
  if (applicationSession !== sessionName()) {
    if (applicationSession !== null) { $("applicationDescription").value=""; $("applicationPaths").value=""; }
    applicationSession=sessionName(); applicationProject=null; applicationFiles={}; applicationPath="";
    $("applicationContent").value=""; $("applicationSummary").textContent=""; $("applicationEvidence").textContent="";
    $("applicationFile").replaceChildren(); $("applicationHistory").replaceChildren();
    $("applicationDependencies").textContent=""; $("applicationQuality").textContent=""; $("applicationNewPath").value="";
    $("applicationResearchQuestion").value=""; $("applicationResearchTrace").textContent="";
    applicationPlan=null; $("applicationPlan").textContent=""; $("applicationResearchIds").value="";
    $("applicationInstruction").value=""; $("applicationTargets").value="";
  }
  await applicationOperation(async()=>{
    await applicationLoad();
    const tools=await applicationSend("appTools");
    $("applicationTools").textContent=`Tests: ${tools.tests.detail} REA: ${tools.rea.detail}`;
  });
}
$("closeApplications").onclick=()=>$("applicationDialog").close();
$("reloadApplications").onclick=()=>applicationOperation(applicationLoad);
$("createApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const paths=$("applicationPaths").value.split("\n").map(path=>path.trim()).filter(Boolean);
  const matchingPlan=applicationPlan && applicationPlan.kind===$("applicationKind").value && applicationPlan.description===$("applicationDescription").value && JSON.stringify(paths)===JSON.stringify(applicationPlan.plan.files.map(file=>file.path));
  const data=await applicationSend("appCreate",{kind:$("applicationKind").value,description:$("applicationDescription").value,...(paths.length?{paths}:{}),...(matchingPlan?{plan:applicationPlan.plan}:{})});
  applicationProject=data.project;
  await applicationSend("appScaffold",{application:applicationProject.id});
  await applicationRefresh(); await applicationLoad();
});
$("openApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  applicationRender(await applicationSend("appOpen",{application:$("applicationList").value}));
});
for (const [button,action] of [["generateApplication","appGenerate"],["testApplication","appTest"],["repairApplication","appRepair"]]) {
  $(button).onclick=()=>applicationOperation(async()=>{
    applicationRequireSaved();
    await applicationSend(action,{application:applicationProject.id,model:value("model")});
    await applicationRefresh();
  });
}
$("applicationFile").onchange=()=>{
  if (applicationDirty()) {
    $("applicationFile").value=applicationPath;
    $("applicationStatus").textContent="Save this file as a new revision before switching files."; return;
  }
  applicationPath=$("applicationFile").value;
  $("applicationContent").value=applicationFiles[applicationPath] || "";
};
$("saveApplicationFile").onclick=()=>applicationOperation(async()=>{
  await applicationSend("appSave",{application:applicationProject.id,revision:applicationProject.revision,files:{[applicationPath]:$("applicationContent").value}});
  await applicationRefresh();
});
$("inspectApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const result=await applicationSend("appInspect",{application:applicationProject.id,path:applicationPath});
  $("applicationEvidence").textContent=JSON.stringify(result.inspection,null,2);
});
$("exportApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const result=await applicationSend("appExport",{application:applicationProject.id});
  const bytes=Uint8Array.from(atob(result.base64),character=>character.charCodeAt(0));
  downloadFile(result.filename,bytes,"application/zip");
});

$("addApplicationFile").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const path=$("applicationNewPath").value.trim();
  if (!path) throw Error("Enter a relative path for the new file.");
  if (Object.hasOwn(applicationFiles,path)) throw Error("This file already exists. Select it to edit.");
  await applicationSend("appSave",{application:applicationProject.id,revision:applicationProject.revision,files:{[path]:path.toLowerCase().endsWith(".json") ? "{}\n" : ""}});
  applicationPath=path;
  await applicationRefresh(); $("applicationNewPath").value="";
});
$("removeApplicationFile").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  await applicationSend("appSave",{application:applicationProject.id,revision:applicationProject.revision,files:{[applicationPath]:null}});
  await applicationRefresh();
});
$("restoreApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const revision=$("applicationHistory").value;
  if (!revision) throw Error("Select a retained application revision.");
  await applicationSend("appRestore",{application:applicationProject.id,revision,current_revision:applicationProject.revision});
  await applicationRefresh();
});

$("planApplication").onclick=()=>applicationOperation(async()=>{
  const kind=$("applicationKind").value, description=$("applicationDescription").value, previousPaths=$("applicationPaths").value;
  const result=await applicationSend("appPlan",{kind,description,model:value("model")});
  // Keep newer owner edits if they changed the request while planning ran.
  if (kind!==$("applicationKind").value || description!==$("applicationDescription").value || previousPaths!==$("applicationPaths").value) throw Error("Request changed while planning. Current inputs were preserved; plan again for this request.");
  applicationPlan={kind,description,plan:result.plan};
  $("applicationPaths").value=result.plan.files.map(file=>file.path).join("\n");
  $("applicationPlan").textContent=JSON.stringify(result.plan,null,2);
});
$("changeApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const instruction=$("applicationInstruction").value;
  const paths=$("applicationTargets").value.split("\n").map(path=>path.trim()).filter(Boolean);
  if (!instruction.trim() || !paths.length) throw Error("Describe the improvement and select the existing files to revise.");
  await applicationSend("appChange",{application:applicationProject.id,revision:applicationProject.revision,instruction,paths,model:value("model")});
  await applicationRefresh();
});

$("reviewApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  await applicationSend("appReview",{application:applicationProject.id,model:value("model")});
  await applicationRefresh();
});

$("attachApplicationResearch").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const research_ids=$("applicationResearchIds").value.split("\n").map(id=>id.trim()).filter(Boolean);
  await applicationSend("appAttachResearch",{application:applicationProject.id,research_ids});
  await applicationRefresh();
});

$("researchBuildApplication").onclick=()=>applicationOperation(async()=>{
  applicationRequireSaved();
  const result=await applicationSend('appResearchBuild',{application:applicationProject.id,revision:applicationProject.revision,question:value('applicationResearchQuestion'),model:value('model')});
  await applicationRefresh();
  $("applicationResearchTrace").textContent=JSON.stringify({research:result.research,continued:result.continued,implementation_error:result.implementation_error},null,2);
  if (!result.continued) throw Error(result.implementation_error || 'Research did not produce readable evidence. No implementation revision was generated.');
});
