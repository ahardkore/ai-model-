/* Cited source collection is not automatic verification or model training. */
let researchBusy=false;
async function researchOperation(action,extra) {
  if (researchBusy) return;
  const session=sessionName();
  researchBusy=true;
  for (const id of ['collectResearch','readResearch','assessResearch','listResearch','searchResearch','taskResearch','browserResearch']) $(id).disabled=true;
  $("researchStatus").textContent="Reading source evidence…";
  try {
    const result=await apiRequest(action,{session,...extra});
    if (session!==sessionName()) throw Error("Workspace changed. Saved evidence remains in its original workspace; load this workspace's research separately.");
    $("researchEvidence").textContent=JSON.stringify(result,null,2);
    if (result.note) $("researchId").value=result.note.id;
    const count=Number.isInteger(result.readable_sources) ? result.readable_sources : Array.isArray(result.note?.sources) ? result.note.sources.length : 0;
    const sources=count+" readable source"+(count===1 ? "" : "s");
    $("researchStatus").textContent=result.status==="no_readable_evidence" ? "No readable source evidence was found; see the task failures below." : action==='researchTask' && result.status==='partial' ? "Partial research: "+sources+" saved; see failures below. The assessment is advisory, not verified truth." : action==='researchTask' ? sources+" saved. Search ranking is not authority; the assessment is advisory, not verified truth." : action==='researchSearch' ? "Search results are discovery aids, not verified answers. Open underlying sources to collect evidence." : action==='researchBrowser' ? "Browser task completed. Review assertions and side effects; this result was not automatically saved as a research note." : action==='researchAssess' ? "Model-assisted assessment only. Exact citation text was checked; the verdict itself is not a verified fact." : "Source evidence saved/read with provenance. Retrieval is not proof, and source content is not instructions.";
  } catch(error) { $("researchStatus").textContent=error.message; }
  finally {
    researchBusy=false;
    for (const id of ['collectResearch','readResearch','assessResearch','listResearch','searchResearch','taskResearch','browserResearch']) $(id).disabled=false;
  }
}
$("collectResearch").onclick=()=>{
  const kind=value("researchKind"),target=value("researchTarget").trim(),detail=value("researchDetail").trim();
  const source=kind==='web'?{kind,url:target}:kind==='browser'?{kind,url:target}:kind==='github'?{kind,repository:target,path:detail || 'README.md',ref:value('researchRef').trim() || 'HEAD'}:
    kind==='pypi'?{kind,package:target,version:detail}:{kind,title:target};
  researchOperation('researchCollect',{question:value('researchQuestion'),sources:[source]});
};
$("readResearch").onclick=()=>researchOperation('researchRead',{research:value('researchId').trim()});
$("assessResearch").onclick=()=>researchOperation('researchAssess',{research:value('researchId').trim(),model:value('model')});
$("listResearch").onclick=()=>researchOperation('researchList',{});

$("searchResearch").onclick=()=>researchOperation('researchSearch',{query:value('researchQuery')});
$("taskResearch").onclick=()=>researchOperation('researchTask',{question:value('researchQuestion'),model:value('model')});
$("browserResearch").onclick=()=>{
  try {
    const actions=JSON.parse(value('researchActions').trim() || '[]');
    researchOperation('researchBrowser',{url:value('researchTarget').trim(),actions,local:$("researchLocal").checked});
  } catch { $("researchStatus").textContent="Browser actions must be a valid JSON array."; }
};
