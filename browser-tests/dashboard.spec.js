const { test, expect } = require('@playwright/test');
const fs = require('fs');
const html = fs.readFileSync('dashboard.html', 'utf8');
const origin = 'https://grove.e2b.app';
const proposal = {proposal:'opaque-draft', path:'app.py', content:'print("hello")\n', diff:'+print("hello")', new:true, check:'Python syntax OK'};
const status = {
  models:['Local tools','Chat'], profiles:['Default'], board:'Test host', architecture:'test', cores:2,
  memory_mib:{MemTotal:2048,MemAvailable:1024},load:0,temperature:null, training:'No training log',requests:[],
  studio:{records:{},versions:[],losses:[],validation:[],running:false,preview:false,resume:false}
};
async function setup(page, answer) {
  const calls=[];
  await page.route('**/*', async route => {
    const request=route.request(), path=new URL(request.url()).pathname;
    if(path==='/')return route.fulfill({contentType:'text/html',body:html});
    const assets={'/assets/dashboard.css':['web/dashboard.css','text/css']};
    for(const name of ['shared','dashboard','workspace','editor_loader','coding','writing','writing_recovery','navigation','bootstrap'])
      assets[`/assets/${name}.js`]=[`web/${name}.js`,'text/javascript'];
    if(assets[path])return route.fulfill({contentType:assets[path][1],body:fs.readFileSync(assets[path][0],'utf8')});
    if(path==='/status')return route.fulfill({json:status});
    if(path!=='/api')return route.fulfill({json:{}});
    const data=request.postDataJSON();calls.push(data);
    const custom=await answer?.(data,route);if(custom===true)return;
    let result={turns:[],route:''};
    if(data.action==='due')result={due:[]};
    if(data.action==='ask')result={turns:[[data.text,'Test answer']],route:'Test'};
    if(data.action==='codeInfo')result={root:'/test-project',test_ready:false,test_detail:'Disabled in test'};
    if(data.action==='codeDraft')result=proposal;
    if(data.action==='codeRecover')result={proposals:[proposal],unavailable:0};
    if(data.action==='codeApply')result={path:'app.py'};
    if(data.action==='writePassage')result={passage:'A new scene.'};
    if(data.action==='bookJob')result={state:'done',message:'Import complete'};
    await route.fulfill({json:result});
  });
  return calls;
}
async function ready(page) {
  await page.goto(origin);
  await expect(page.locator('#online')).toContainText('Connected');
  await expect(page.locator('#send')).toBeEnabled();
}

test('storage-denied startup still loads history and permits conversation', async ({page}) => {
  await page.addInitScript(()=>{
    for(const name of ['localStorage','sessionStorage'])Object.defineProperty(window,name,{get(){throw new DOMException('Denied','SecurityError')}});
  });
  const calls=await setup(page);await ready(page);
  await expect(page.locator('#notice')).toContainText('storage is unavailable');
  await expect(page.locator('#session')).not.toHaveValue('default');
  await page.locator('#text').fill('Explain test fixtures');await page.locator('#send').click();
  await expect(page.locator('#feed')).toContainText('Test answer');
  expect(calls.some(c=>c.action==='history')).toBeTruthy();
});

test('switching and clearing use the selected workspace',async({page})=>{
  const calls=await setup(page);await ready(page);
  await page.locator('details.settings > summary').click();
  await page.locator('#session').fill('second');await page.locator('#session').press('Tab');
  await expect(page.locator('#send')).toBeEnabled();
  page.on('dialog',d=>d.accept());await page.locator('#clear').click();
  await expect.poll(()=>calls.some(c=>c.action==='clear'&&c.session==='second')).toBeTruthy();
});

test('draft recovery after reload never applies a file without explicit approval',async({page})=>{
  const calls=await setup(page);await ready(page);
  await page.locator('details.settings > summary').click();
  await page.locator('#model').selectOption('Chat');await page.locator('#openCode').click();
  await page.locator('#codePath').fill('app.py');await page.locator('#codeRequest').fill('Print hello');
  await page.locator('#codeDraft').click();await expect(page.locator('#codeEdit')).toHaveValue(proposal.content);
  expect(calls.some(c=>c.action==='codeApply')).toBeFalsy();
  page.on('dialog',d=>d.accept());await page.reload();await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#openCode').click();await expect(page.locator('#codeRecoveryNotice')).toContainText('reconnected');
  expect(calls.some(c=>c.action==='codeRecover')).toBeTruthy();
  expect(calls.some(c=>c.action==='codeApply')).toBeFalsy();
  await page.locator('#codeApply').click();await expect(page.locator('#codeMessage')).toContainText('Saved app.py');
});

test('pending import reconnects after reload',async({page})=>{
  const calls=await setup(page);await ready(page);
  await page.evaluate(()=>sessionStorage.setItem('groveBookJob',JSON.stringify({id:'accepted-job',session:'first'})));
  await page.reload();await expect(page.locator('#bookResult')).toContainText('Import complete');
  expect(calls.some(c=>c.action==='bookJob'&&c.session==='first'&&c.job==='accepted-job')).toBeTruthy();
});

test('writing import checks UTF-8 bytes and export preserves document',async({page})=>{
  await setup(page);await ready(page);await page.locator('#openWriting').click();await expect(page.locator('#writingDialog')).toBeVisible();
  const upload=data=>page.locator('#writeImport').setInputFiles({name:'project.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))});
  const data={format:'grove-writing-1',document:'Café 世界',notes:'',instruction:'Write next',passage:null};
  for(const fields of [{notes:'界'.repeat(167)},{notes:'é'.repeat(251)},{instruction:'😀'.repeat(76)}]){
    await upload({...data,...fields});await expect(page.locator('#writeStatus')).toContainText('exceed');
  }
  await upload(data);await expect(page.locator('#writeDoc')).toHaveValue(data.document);
  await page.locator('#writeNotes').fill('界');await expect(page.locator('#writeNotesBytes')).toContainText('3 / 500');
  const downloadEvent=page.waitForEvent('download');await page.locator('#writeExport').click();
  const download=await downloadEvent;expect(fs.readFileSync(await download.path(),'utf8')).toBe(data.document);
  const backupEvent=page.waitForEvent('download');await page.locator('#writeBackup').click();
  const backup=await backupEvent;const saved=JSON.parse(fs.readFileSync(await backup.path(),'utf8'));
  expect(saved).toMatchObject({format:'grove-writing-1',document:data.document,notes:'界',instruction:'Write next'});
  await page.locator('#writeDoc').fill('Unsaved edit');
  const dialogEvent=page.waitForEvent('dialog');const reload=page.reload();
  const dialog=await dialogEvent;expect(dialog.type()).toBe('beforeunload');await dialog.accept();await reload;
});

test('busy, failed and malformed chat responses restore usable controls',async({page})=>{
  let mode='busy';await setup(page,async(data,route)=>{
    if(data.action!=='ask')return false;
    if(mode==='malformed')await route.fulfill({contentType:'application/json',body:'not json'});
    else await route.fulfill({status:mode==='busy'?503:500,json:{error:mode==='busy'?'Assistant is busy':'Model failed'}});
    return true;
  });await ready(page);
  for(const next of ['busy','failed','malformed']){
    mode=next;await page.locator('#text').fill('Explain async testing');await page.locator('#send').click();
    await expect(page.locator('#err')).not.toBeEmpty();await expect(page.locator('#send')).toBeEnabled();await expect(page.locator('#session')).toBeEnabled();
  }
});

const preparedData={content:'Reviewed training text from pages one and two. '.repeat(8),validation:'Held-out source page three. '.repeat(8),encoding:'byte',
 report:{pages:3,readable_pages:3,train_bytes:360,validation_bytes:216,split:'pages',duplicate_pages:0,duplicate_paragraphs:0,removed_edge_lines:3,
 warnings:['Same-document validation loss is not factual answer accuracy.'],samples:[{source:'page 1',text:'Reviewed training sample.'}]}};

test('PDF preparation requires review, sets safe defaults, and sends separate validation',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='analysisJob'){await route.fulfill({json:{state:'done',...preparedData}});return true}
  });
  let uploads=0;
  await page.route('**/prepare-training',async route=>{
    uploads++;expect(route.request().headers()['x-book']).toBe('manual.pdf');
    expect(route.request().headers()['x-pi']).toBe('1');
    await route.fulfill({status:202,json:{job:'preparation-job'}});
  });
  await ready(page);await page.locator('#openStudio').click();
  await page.locator('#trainingDocument').setInputFiles({name:'manual.pdf',mimeType:'application/pdf',buffer:Buffer.from('sample uploaded to fixture only')});
  await page.locator('#prepareDocument').click();await expect(page.locator('#preparationStatus')).toContainText('Preparation complete');
  await expect(page.locator('#preparationSample')).toContainText('page 1');
  await expect(page.locator('#preparationWarnings')).toContainText('not factual');
  expect(uploads).toBe(1);expect(calls.some(c=>c.action==='train')).toBeFalsy();
  await page.locator('#usePreparedTraining').click();
  await expect(page.locator('#corpus')).toHaveValue(preparedData.content);
  expect(calls.some(c=>c.action==='train')).toBeFalsy();
  await page.locator('#trainingSection > details.advanced > summary').click();
  await expect(page.locator('#validationText')).toHaveValue(preparedData.validation);
  await expect(page.locator('#encoding')).toHaveValue('byte');await expect(page.locator('#earlyPatience')).toHaveValue('3');
  page.on('dialog',d=>d.accept());await page.locator('#train').click();
  await expect.poll(()=>calls.some(c=>c.action==='train')).toBeTruthy();
  const request=calls.find(c=>c.action==='train');
  expect(request).toMatchObject({content:preparedData.content,validation:preparedData.validation,encoding:'byte',eval_every:100,patience:3,steps:1000,checkpoint_every:500});
});

test('prepared data reconnects without training and cited-answer path does not change weights',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='analysisJob'){await route.fulfill({json:{state:'done',...preparedData}});return true}
  });await ready(page);
  await page.evaluate(()=>sessionStorage.setItem('grovePreparationJob',JSON.stringify({id:'old-preparation',session:'school'})));
  await page.reload();await page.locator('#openStudio').click();
  await expect(page.locator('#preparationStatus')).toContainText('Preparation complete');
  await expect(page.locator('#corpus')).toHaveValue('');expect(calls.some(c=>c.action==='train')).toBeFalsy();
  await page.locator('#trainingDocument').setInputFiles({name:'source.pdf',mimeType:'application/pdf',buffer:Buffer.from('sample')});
  await page.locator('#trainingCitations').click();
  await expect(page.locator('#studio')).not.toBeVisible();
  expect(await page.locator('#bookFiles').evaluate(el=>el.files[0].name)).toBe('source.pdf');
  await expect(page.locator('#bookResult')).toContainText('no model weights will be changed');
  expect(calls.some(c=>c.action==='train')).toBeFalsy();
});

test('idle status polling backs off and hidden tabs stop status requests',async({page})=>{
  await page.clock.install();let requests=0;
  page.on('request',r=>{if(new URL(r.url()).pathname==='/status')requests++});
  await setup(page);await ready(page);
  await page.evaluate(()=>Promise.resolve());const initial=requests;
  await page.clock.runFor(14000);expect(requests).toBe(initial);
  await page.clock.runFor(2000);await expect.poll(()=>requests).toBe(initial+1);
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))});
  const hidden=requests;await page.clock.runFor(60000);expect(requests).toBe(hidden);
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'))});
  await expect.poll(()=>requests).toBe(hidden+1);
});

test('running Studio uses one bounded status loop rather than overlapping intervals',async({page})=>{
  await page.clock.install();await setup(page);
  const state={...status,studio:{...status.studio,running:true,can_stop:true}};
  await page.route('**/status*',r=>r.fulfill({json:state}));let requests=0;
  page.on('request',r=>{if(new URL(r.url()).pathname==='/status')requests++});
  await ready(page);await page.locator('#openStudio').click();
  await expect(page.locator('#progress')).toContainText('Running');
  await page.evaluate(()=>Promise.resolve());const initial=requests;
  await page.clock.runFor(2600);await expect.poll(()=>requests).toBe(initial+1);
});

test('explicit model release handles busy responses without clearing the conversation',async({page})=>{
  let busy=true;
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='releaseModel'){
      await route.fulfill({status:busy?503:200,json:busy?{error:'Assistant is busy; try again shortly'}:{message:'Local model released. No model files or conversations were deleted.'}});
      return true;
    }
  });await ready(page);
  await page.locator('#text').fill('Explain low CPU settings');await page.locator('#send').click();
  await expect(page.locator('#feed')).toContainText('Test answer');
  await page.locator('details.settings > summary').click();page.on('dialog',d=>d.accept());
  await page.locator('#releaseResident').click();await expect(page.locator('#err')).toContainText('busy');
  await expect(page.locator('#releaseResident')).toBeEnabled();busy=false;
  await page.locator('#releaseResident').click();await expect(page.locator('#info')).toContainText('No model files or conversations');
  await expect(page.locator('#feed')).toContainText('Test answer');
  expect(calls.some(c=>c.action==='clear')).toBeFalsy();
});


test('zero effective RAM budget does not break dashboard charts',async({page})=>{
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await setup(page);
  await page.route('**/status*',r=>r.fulfill({json:{...status,memory_mib:{MemTotal:0,MemAvailable:0}}}));
  await ready(page);
  await expect(page.locator('#ram')).toHaveText('0 / 0 MiB');
  expect(await page.locator('#bar').evaluate(el=>el.value)).toBe(0);
  expect(await page.locator('#charts').textContent()).not.toMatch(/NaN|Infinity/);
  expect(errors).toEqual([]);
});

test('history and local tools do not wait for a slow status response',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='history'){
      await route.fulfill({json:{turns:[['Earlier question','Saved answer']],route:''}});return true;
    }
  });
  let release;const gate=new Promise(resolve=>release=resolve);
  await page.route('**/status*',async route=>{await gate;await route.fulfill({json:status})});
  try{
    await page.goto(origin);
    await expect(page.locator('#feed')).toContainText('Saved answer');
    await expect(page.locator('#send')).toBeEnabled();
    await page.locator('#text').fill('2 + 2');await page.locator('#send').click();
    await expect(page.locator('#feed')).toContainText('Test answer');
    expect(calls.find(c=>c.action==='ask').model).toBe('Local tools');
    expect(calls.find(c=>c.action==='ask').profile).toBe('Default');
  }finally{release()}
});

test('slow reminders do not delay answers or keep the composer disabled',async({page})=>{
  let release;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='due'){await gate;await route.fulfill({json:{due:[]}});return true}
  });
  try{
    await ready(page);
    await page.locator('#text').fill('Show an answer now');await page.locator('#send').click();
    await expect(page.locator('#feed')).toContainText('Test answer');
    await expect(page.locator('#send')).toBeEnabled();
    await expect(page.locator('#session')).toBeEnabled();
    await expect(page.locator('#text')).toHaveValue('');
  }finally{release()}
});

test('hidden device charts and training estimates are not rebuilt by status polls',async({page})=>{
  await page.clock.install();await setup(page);await ready(page);
  await expect(page.locator('#charts article')).toHaveCount(0);
  await page.evaluate(()=>{
    window.estimateCalls=0;const original=estimate;estimate=()=>{window.estimateCalls++;return original()};
  });
  await page.clock.runFor(16000);
  expect(await page.evaluate(()=>window.estimateCalls)).toBe(0);
  await expect(page.locator('#charts article')).toHaveCount(0);
  await page.locator('details.settings > summary').click();await page.locator('#openDevice').click();
  await expect(page.locator('#charts article')).toHaveCount(4);
  await page.locator('#hub').evaluate(dialog=>dialog.close());
  await page.locator('#openStudio').click();
  await expect.poll(()=>page.evaluate(()=>window.estimateCalls)).toBeGreaterThan(0);
});

test('a stalled status request times out and the polling loop can recover',async({page})=>{
  await page.clock.install();await setup(page);
  let count=0,release;const gate=new Promise(resolve=>release=resolve);
  await page.route('**/status*',async route=>{
    if(++count===1)await gate;
    await route.fulfill({json:status});
  });
  try{
    await page.goto(origin);
    await expect(page.locator('#send')).toBeEnabled();
    await page.clock.runFor(10100);
    await expect(page.locator('#online')).toContainText('Can’t connect');
    release();await page.clock.runFor(15100);
    await expect(page.locator('#online')).toContainText('Connected');
    expect(count).toBe(2);
  }finally{release()}
});

test('late reminders from a previous workspace cannot replace current reminders',async({page})=>{
  let release,first=true;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='due'){
      if(first){first=false;await gate;await route.fulfill({json:{due:['Old workspace reminder']}})}
      else await route.fulfill({json:{due:['New workspace reminder']}});
      return true;
    }
  });
  try{
    await ready(page);await expect.poll(()=>first).toBe(false);
    await page.locator('details.settings > summary').click();
    await page.locator('#session').fill('new-workspace');await page.locator('#session').dispatchEvent('change');
    await expect(page.locator('#due')).toContainText('New workspace reminder');
    release();await expect(page.locator('#due')).not.toContainText('Old workspace reminder');
  }finally{release()}
});

for(const viewport of [{width:1280,height:900},{width:390,height:844}]){
  test(`section navigation keeps tools organized at ${viewport.width}px`,async({page})=>{
    await page.setViewportSize(viewport);
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await setup(page,async(data,route)=>{
      if(data.action==='project'){
        await route.fulfill({json:{summary:'Workspace ready',tasks:[],entries:{notes:[],facts:[],preferences:[]},results:[]}});
        return true;
      }
    });
    await ready(page);
    const nav=page.getByRole('navigation',{name:'Grove sections'});
    await expect(nav.getByRole('button')).toHaveCount(5);
    await nav.getByRole('button',{name:/Library/}).click();
    await expect(page.locator('#bookPanel')).toHaveAttribute('open','');
    await expect(page.locator('#libraryTools')).toContainText('Library & reference');
    expect(await page.locator('#libraryTools #stemPanel').count()).toBe(0);
    await nav.getByRole('button',{name:/Training/}).click();
    await expect(page.locator('#studio')).toBeVisible();
    await expect(page.locator('#corpus')).toBeFocused();
    await page.keyboard.press('Escape');
    await nav.getByRole('button',{name:/Workspace/}).click();
    await expect(page.locator('#boardTab')).toBeVisible();
    await page.keyboard.press('Escape');
    await nav.getByRole('button',{name:/System/}).click();
    await expect(page.locator('#healthTab')).toBeVisible();
    await expect(page.locator('#boardTab')).toBeHidden();
    await page.keyboard.press('Escape');
    await nav.getByRole('button',{name:/Chat/}).focus();await page.keyboard.press('Enter');
    await expect(page.locator('#text')).toBeFocused();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
    expect(errors).toEqual([]);
  });
}

test('System shows device-wide scope without querying workspace records',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='project'){
      await route.fulfill({json:{summary:'Workspace ready',tasks:[],entries:{notes:[],facts:[],preferences:[]},results:[]}});
      return true;
    }
  });await ready(page);
  await page.getByRole('navigation',{name:'Grove sections'}).getByRole('button',{name:/System/}).click();
  await expect(page.locator('#hubTitle')).toHaveText('System · device health');
  await expect(page.locator('#systemScope')).toBeVisible();
  await expect(page.locator('#workspaceScope')).toBeHidden();
  expect(calls.some(c=>c.action==='project')).toBeFalsy();
  await page.locator('#hub nav button[data-tab="boardTab"]').click();
  await expect(page.locator('#hubTitle')).toContainText('Workspace');
  await expect(page.locator('#workspaceScope')).toBeVisible();
  await expect(page.locator('#systemScope')).toBeHidden();
  await expect(page.locator('#overview')).toHaveText('Workspace ready');
  expect(calls.filter(c=>c.action==='project')).toHaveLength(1);
});

test('JSON request deadlines cover the response body and never retry mutations',async({page})=>{
  await setup(page);await ready(page);
  const result=await page.evaluate(async()=>{
    const original=window.fetch;let calls=0;
    try{
      window.fetch=async(url,options)=>{
        calls++;
        return {ok:true,json:()=>new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')),{once:true}))};
      };
      try{await apiRequest('saveEntry',{title:'x',body:'y'},{timeoutMs:25})}
      catch(error){return {calls,message:error.message}}
    }finally{window.fetch=original}
  });
  expect(result.calls).toBe(1);expect(result.message).toContain('may still be running');
});

test('job checks retry transient errors without starting a duplicate job',async({page})=>{
  await page.clock.install();let checks=0;
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='bookJob'){
      checks++;
      if(checks===1)await route.fulfill({status:503,json:{error:'Busy'}});
      else if(checks===2)await route.abort('failed');
      else await route.fulfill({json:{state:'done',message:'Recovered'}});
      return true;
    }
  });await ready(page);
  await page.evaluate(()=>{
    rememberJob('retry-test',{id:'existing',session:'owner'});
    window.retryOutcome=null;
    pollJob('bookJob',{id:'existing',session:'owner'},'retry-test').then(value=>window.retryOutcome=value);
  });
  for(const [delay,count] of [[2100,1],[4100,2],[8100,3]]){
    await page.clock.runFor(delay);await expect.poll(async()=>{await page.clock.runFor(250);return checks}).toBe(count);
  }
  await expect.poll(()=>page.evaluate(()=>window.retryOutcome?.message)).toBe('Recovered');
  await expect.poll(()=>page.evaluate(()=>savedJob('retry-test'))).toBeNull();
  expect(calls.filter(c=>c.action==='bookJob').every(c=>c.job==='existing'&&c.session==='owner')).toBeTruthy();
  expect(calls.some(c=>c.action==='setupChatModel'||c.action==='index')).toBeFalsy();
});

test('job retry exhaustion preserves its saved identity for reconnecting',async({page})=>{
  await page.clock.install();let checks=0;
  await setup(page,async(data,route)=>{
    if(data.action==='bookJob'){checks++;await route.fulfill({status:503,json:{error:'Still busy'}});return true}
  });await ready(page);
  await page.evaluate(()=>{
    rememberJob('retry-test',{id:'existing',session:'owner'});
    window.retryError=null;
    pollJob('bookJob',{id:'existing',session:'owner'},'retry-test').catch(error=>window.retryError=error.message);
  });
  for(const [delay,count] of [[2100,1],[4100,2],[8100,3],[16100,4]]){
    await page.clock.runFor(delay);await expect.poll(async()=>{await page.clock.runFor(250);return checks}).toBe(count);
  }
  await expect.poll(()=>page.evaluate(()=>window.retryError)).toBe('Still busy');
  expect(await page.evaluate(()=>savedJob('retry-test'))).toEqual({id:'existing',session:'owner'});
  await page.clock.runFor(60000);expect(checks).toBe(4);
});

test('unknown jobs clear recovery state and mutating actions cannot enter polling',async({page})=>{
  await page.clock.install();let checks=0;
  await setup(page,async(data,route)=>{
    if(data.action==='bookJob'){checks++;await route.fulfill({status:400,json:{error:'Unknown job'}});return true}
  });await ready(page);
  await page.evaluate(()=>{
    rememberJob('retry-test',{id:'missing',session:'owner'});
    pollJob('bookJob',{id:'missing',session:'owner'},'retry-test').catch(()=>{});
  });
  await page.clock.runFor(2100);await expect.poll(()=>checks).toBe(1);
  await expect.poll(()=>page.evaluate(()=>savedJob('retry-test'))).toBeNull();
  const message=await page.evaluate(()=>pollJob('train',{},'unused').catch(error=>error.message));
  expect(message).toContain('Only job-status checks');
});

const projectFixture=label=>({summary:label,tasks:[],entries:{notes:[],facts:[],preferences:[]},results:[[1,label,'Matching answer']]});

test('older workspace search results cannot replace a newer search',async({page})=>{
  let release;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='project'){
      if(data.query==='old')await gate;
      await route.fulfill({json:projectFixture(data.query||'Initial')});return true;
    }
  });await ready(page);
  await page.getByRole('navigation',{name:'Grove sections'}).getByRole('button',{name:/Workspace/}).click();
  await expect(page.locator('#overview')).toHaveText('Initial');
  try{
    await page.evaluate(()=>{window.oldWorkspaceRequest=projectRequest('project',{query:'old'})});
    await page.evaluate(()=>projectRequest('project',{query:'new'}));
    await expect(page.locator('#overview')).toHaveText('new');
    release();await page.evaluate(()=>window.oldWorkspaceRequest);
    await expect(page.locator('#overview')).toHaveText('new');
    await expect(page.locator('#turnList')).not.toContainText('old');
  }finally{release()}
});

test('responses from a closed previous workspace cannot populate the new workspace',async({page})=>{
  let release;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='project'){
      if(data.query==='delayed')await gate;
      await route.fulfill({json:projectFixture(data.query==='delayed'?'Old private note':data.session)});return true;
    }
  });await ready(page);
  await page.getByRole('navigation',{name:'Grove sections'}).getByRole('button',{name:/Workspace/}).click();
  try{
    await page.evaluate(()=>{window.oldWorkspaceRequest=projectRequest('project',{query:'delayed'})});
    await page.keyboard.press('Escape');
    await page.evaluate(()=>{$('session').value='new-owner';openHub('boardTab')});
    await expect(page.locator('#overview')).toHaveText('new-owner');
    release();await page.evaluate(()=>window.oldWorkspaceRequest);
    await expect(page.locator('#overview')).toHaveText('new-owner');
    await expect(page.locator('#hub')).not.toContainText('Old private note');
  }finally{release()}
});

test('late diagnostics errors cannot overwrite the selected workspace panel',async({page})=>{
  let release;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='project'){await route.fulfill({json:projectFixture('Current workspace')});return true}
  });
  await page.route('**/diagnostics',async route=>{await gate;await route.fulfill({status:503,json:{error:'Old diagnostics failure'}})});
  await ready(page);
  await page.getByRole('navigation',{name:'Grove sections'}).getByRole('button',{name:/Workspace/}).click();
  try{
    await page.evaluate(()=>{window.oldDiagnostics=tab('healthTab')});
    await page.locator('#hub nav button[data-tab="boardTab"]').click();
    await expect(page.locator('#overview')).toHaveText('Current workspace');
    release();await page.evaluate(()=>window.oldDiagnostics);
    await expect(page.locator('#hubMessage')).not.toContainText('Old diagnostics failure');
  }finally{release()}
});

test('a completed save cannot erase notes typed while it was pending',async({page})=>{
  let release,started=false;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='saveEntry'){started=true;await gate;await route.fulfill({json:projectFixture('Saved')});return true}
    if(data.action==='project'){await route.fulfill({json:projectFixture('Initial')});return true}
  });await ready(page);
  await page.getByRole('navigation',{name:'Grove sections'}).getByRole('button',{name:/Workspace/}).click();
  await page.locator('#hub nav button[data-tab="memoryTab"]').click();
  await expect(page.locator('#overview')).toHaveText('Initial');
  try{
    await page.locator('#entryTitle').fill('First note');await page.locator('#entryBody').fill('Saved text');
    await page.locator('#saveEntry').click();await expect.poll(()=>started).toBe(true);
    await page.locator('#entryTitle').fill('Next note');await page.locator('#entryBody').fill('Unsaved draft');
    release();await expect(page.locator('#overview')).toHaveText('Saved');
    await expect(page.locator('#entryTitle')).toHaveValue('Next note');
    await expect(page.locator('#entryBody')).toHaveValue('Unsaved draft');
  }finally{release()}
});

test('closed Training uses lightweight status and opening it requests full details',async({page})=>{
  await setup(page);const requests=[];
  await page.route('**/status*',async route=>{
    const light=new URL(route.request().url()).searchParams.get('details')==='0';
    requests.push(light?'light':'full');
    await route.fulfill({json:{...status,studio:light?
      {running:false,preview:false,resume:false,can_stop:false,details:false}:status.studio}});
  });
  await ready(page);expect(requests).toEqual(['light']);
  await page.locator('#openStudio').click();
  await expect.poll(()=>requests.includes('full')).toBeTruthy();
  await expect(page.locator('#progress')).toContainText('No runs yet');
});

test('opening Training during an in-flight lightweight poll follows with full details',async({page})=>{
  await setup(page);let release;const gate=new Promise(resolve=>release=resolve),requests=[];
  await page.route('**/status*',async route=>{
    const light=new URL(route.request().url()).searchParams.get('details')==='0';
    requests.push(light?'light':'full');
    if(light)await gate;
    await route.fulfill({json:{...status,studio:light?
      {running:false,preview:true,resume:false,can_stop:false,details:false}:status.studio}});
  });
  try{
    await page.goto(origin);await expect.poll(()=>requests.length).toBe(1);
    await page.locator('#openStudio').click();release();
    await expect.poll(()=>requests).toEqual(['light','full']);
    await expect(page.locator('#progress')).toContainText('No runs yet');
  }finally{release()}
});

test('writing recovery is off by default and does not store edits',async({page})=>{
  await page.clock.install();await setup(page);await ready(page);
  await page.locator('#openWriting').click();await page.locator('#writeDoc').fill('Private draft');
  await page.clock.runFor(1500);
  expect(await page.evaluate(()=>Object.keys(localStorage).filter(key=>key.startsWith('grove-writing-recovery:')))).toEqual([]);
  await expect(page.locator('#writeRecoveryToggle')).not.toBeChecked();
});

test('opt-in writing recovery saves a debounced copy and requires explicit restoration',async({page})=>{
  await page.clock.install();await setup(page);await ready(page);
  page.on('dialog',dialog=>dialog.accept());
  await page.locator('#openWriting').click();await page.locator('#writeRecoveryPanel > summary').click();
  await page.locator('#writeRecoveryToggle').check();
  await page.locator('#writeDoc').fill('Café 世界');await page.locator('#writeNotes').fill('Continuity');
  await page.locator('#writeInstruction').fill('Next scene');
  await page.evaluate(()=>{$('writePassage').value='Pending passage';$('writeReview').hidden=false;writingChanged()});
  await page.clock.runFor(900);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem(recoveryKey(sessionName()))).project.document)).toBe('');
  await page.clock.runFor(200);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem(recoveryKey(sessionName()))).project.document)).toBe('Café 世界');
  await page.reload();await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#openWriting').click();
  await expect(page.locator('#writeDoc')).toHaveValue('');
  await page.locator('#writeRecoveryPanel > summary').click();
  await expect(page.locator('#writeRecoveryStatus')).toContainText('available');
  await page.locator('#writeRecoveryRestore').click();
  await expect(page.locator('#writeDoc')).toHaveValue('Café 世界');
  await expect(page.locator('#writeNotes')).toHaveValue('Continuity');
  await expect(page.locator('#writeInstruction')).toHaveValue('Next scene');
  await expect(page.locator('#writePassage')).toHaveValue('Pending passage');
  await expect(page.locator('#writeReview')).toBeVisible();
  await page.locator('#writeRecoveryDelete').click();
  await expect(page.locator('#writeRecoveryToggle')).not.toBeChecked();
  expect(await page.evaluate(()=>localStorage.getItem(recoveryKey(sessionName())))).toBeNull();
  await expect(page.locator('#writeDoc')).toHaveValue('Café 世界');
});

test('browser storage failures leave writing usable and warn about manual backups',async({page})=>{
  await setup(page);await ready(page);
  await page.evaluate(()=>{const original=Storage.prototype.setItem;Storage.prototype.setItem=function(key,value){if(key.startsWith('grove-writing-recovery:'))throw new DOMException('Full','QuotaExceededError');return original.call(this,key,value)}});
  page.on('dialog',dialog=>dialog.accept());
  await page.locator('#openWriting').click();await page.locator('#writeDoc').fill('Keep my text');
  await page.locator('#writeRecoveryPanel > summary').click();await page.locator('#writeRecoveryToggle').click();
  await expect(page.locator('#writeRecoveryStatus')).toContainText('unavailable or full');
  await expect(page.locator('#writeDoc')).toHaveValue('Keep my text');
  await expect(page.locator('#writeBackup')).toBeEnabled();
  await expect(page.locator('#writeRecoveryToggle')).not.toBeChecked();
});

test('writing recovery stays scoped to the originating workspace',async({page})=>{
  await setup(page);await ready(page);page.on('dialog',dialog=>dialog.accept());
  await page.locator('#openWriting').click();
  await page.locator('#writeRecoveryPanel > summary').click();await page.locator('#writeRecoveryToggle').check();
  await page.locator('#writeDoc').fill('Workspace one draft');
  const original=await page.locator('#session').inputValue();
  await page.keyboard.press('Escape');
  await page.evaluate(()=>{$('session').value='another-workspace'});
  await page.locator('#openWriting').click();
  await expect(page.locator('#writeDoc')).toHaveValue('');
  await expect(page.locator('#writeRecoveryToggle')).not.toBeChecked();
  expect(await page.evaluate(session=>JSON.parse(localStorage.getItem(recoveryKey(session))).project.document,original)).toBe('Workspace one draft');
  expect(await page.evaluate(()=>localStorage.getItem(recoveryKey(sessionName())))).toBeNull();
});

test('corrupted writing recovery can be deleted without overwriting the editor',async({page})=>{
  await setup(page);await ready(page);
  await page.evaluate(()=>localStorage.setItem('grove-writing-recovery:'+encodeURIComponent(sessionName()),'{invalid'));
  page.on('dialog',dialog=>dialog.accept());await page.locator('#openWriting').click();
  await page.locator('#writeRecoveryPanel > summary').click();
  await expect(page.locator('#writeRecoveryRestore')).toBeDisabled();
  await expect(page.locator('#writeRecoveryDelete')).toBeEnabled();
  await page.locator('#writeDoc').fill('New text');await page.locator('#writeRecoveryDelete').click();
  await expect(page.locator('#writeDoc')).toHaveValue('New text');
  expect(await page.evaluate(()=>localStorage.getItem(recoveryKey(sessionName())))).toBeNull();
});

test('an in-flight writing request cannot rebind recovery to another workspace',async({page})=>{
  let release,started=false;const gate=new Promise(resolve=>release=resolve);
  await setup(page,async(data,route)=>{
    if(data.action==='writePassage'){started=true;await gate;await route.fulfill({json:{passage:'Original workspace passage'}});return true}
  });await ready(page);const dialogs=[];page.on('dialog',dialog=>{dialogs.push(dialog.message());dialog.accept()});
  await page.locator('#openWriting').click();const original=await page.locator('#session').inputValue();
  await page.locator('#writeInstruction').fill('Continue');
  try{
    await page.locator('#writeGenerate').click();await expect.poll(()=>started).toBe(true);
    await page.keyboard.press('Escape');await page.evaluate(()=>{$('session').value='other'});
    await page.locator('#openWriting').click();
    expect(dialogs.some(message=>message.includes('still running'))).toBeTruthy();
    expect(await page.evaluate(()=>recoverySession)).toBe(original);
    await expect(page.locator('#writingDialog')).not.toBeVisible();
    release();await expect.poll(()=>page.evaluate(()=>writingBusy)).toBe(false);
    expect(await page.evaluate(()=>localStorage.getItem(recoveryKey('other')))).toBeNull();
  }finally{release()}
});

test('optional editor assets load only on first use and are reused on reopening',async({page})=>{
  const loaded=[];page.on('request',request=>{const path=new URL(request.url()).pathname;if(['/assets/coding.js','/assets/writing.js','/assets/writing_recovery.js'].includes(path))loaded.push(path)});
  await setup(page);await ready(page);expect(loaded).toEqual([]);
  await page.locator('#openWriting').click();await expect(page.locator('#writingDialog')).toBeVisible();
  expect(loaded).toEqual(['/assets/writing_recovery.js','/assets/writing.js']);
  await page.keyboard.press('Escape');await page.locator('#openWriting').click();
  await expect(page.locator('#writingDialog')).toBeVisible();expect(loaded).toHaveLength(2);
  await page.keyboard.press('Escape');await page.locator('#openCode').click();
  await expect(page.locator('#codeRoot')).toContainText('/test-project');
  expect(loaded.filter(path=>path==='/assets/coding.js')).toHaveLength(1);
});

test('a failed editor asset can be retried without breaking chat',async({page})=>{
  await setup(page);let loads=0;
  await page.route('**/assets/coding.js',async route=>{
    if(++loads===1)await route.abort('failed');
    else await route.fulfill({contentType:'text/javascript',body:fs.readFileSync('web/coding.js','utf8')});
  });await ready(page);
  await page.locator('#openCode').click();await expect(page.locator('#editorLoadStatus')).toContainText('Could not load');
  await expect(page.locator('#openCode')).toBeEnabled();
  await page.locator('#text').fill('Chat still works');await page.locator('#send').click();
  await expect(page.locator('#feed')).toContainText('Test answer');
  await page.locator('#openCode').click();await expect(page.locator('#codeRoot')).toContainText('/test-project');
  expect(loads).toBe(2);
});

test('retry after a recovery-script failure does not initialize writing twice',async({page})=>{
  await setup(page);let writingLoads=0,recoveryLoads=0;
  page.on('request',request=>{if(new URL(request.url()).pathname==='/assets/writing.js')writingLoads++});
  await page.route('**/assets/writing_recovery.js',async route=>{
    if(++recoveryLoads===1)await route.abort('failed');
    else await route.fulfill({contentType:'text/javascript',body:fs.readFileSync('web/writing_recovery.js','utf8')});
  });await ready(page);
  await page.locator('#openWriting').click();await expect(page.locator('#editorLoadStatus')).toContainText('Could not load');
  await page.locator('#openWriting').click();await expect(page.locator('#writingDialog')).toBeVisible();
  expect(writingLoads).toBe(1);expect(recoveryLoads).toBe(2);
  await page.locator('#writeDoc').fill('One editor instance');await expect(page.locator('#writeCount')).toContainText('3 words');
});

test('a late editor asset after timeout is reused rather than executed twice',async({page})=>{
  await page.clock.install();await setup(page);let release,loads=0;const gate=new Promise(resolve=>release=resolve);
  await page.route('**/assets/coding.js',async route=>{
    loads++;await gate;await route.fulfill({contentType:'text/javascript',body:fs.readFileSync('web/coding.js','utf8')});
  });await ready(page);
  try{
    await page.locator('#openCode').click();await expect.poll(()=>loads).toBe(1);
    await page.clock.runFor(10100);await expect(page.locator('#editorLoadStatus')).toContainText('timed out');
    await expect(page.locator('#openCode')).toBeEnabled();
    release();await page.locator('#openCode').click();
    await expect(page.locator('#codeRoot')).toContainText('/test-project');expect(loads).toBe(1);
  }finally{release()}
});

test('internet lookup requires confirmation and sends only the explicit command',async({page})=>{
  const calls=await setup(page);await ready(page);
  await page.locator('#internetPanel > summary').click();
  await page.locator('#internetSource').selectOption('github');
  await page.locator('#internetQuery').fill('raspberry pi audio');
  page.once('dialog',dialog=>dialog.dismiss());await page.locator('#internetSearch').click();
  expect(calls.some(call=>call.action==='ask')).toBeFalsy();
  page.once('dialog',dialog=>dialog.accept());await page.locator('#internetSearch').click();
  await expect(page.locator('#feed')).toContainText('Test answer');
  expect(calls.filter(call=>call.action==='ask')).toHaveLength(1);
  expect(calls.find(call=>call.action==='ask').text).toBe('/online github raspberry pi audio');
});
