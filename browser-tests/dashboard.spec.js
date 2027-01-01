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
    const assets={'/assets/dashboard.css':['web/dashboard.css','text/css'], '/assets/dialog.css':['web/dialog.css','text/css']};
    for(const name of ['research','applications','shared','dashboard','workspace','editor_loader','coding','writing','writing_recovery','navigation','activity','autonomy_settings','chat_routing','user_settings','bootstrap'])
      assets[`/assets/${name}.js`]=[`web/${name}.js`,'text/javascript'];
    if(assets[path])return route.fulfill({contentType:assets[path][1],body:fs.readFileSync(assets[path][0],'utf8')});
    if(path==='/status')return route.fulfill({json:status});
    if(path==='/chat-routing')return route.fulfill({json:{settings:{revision:0,enabled:false,default:'',models:[],routes:{coding:'',research:'',writing:''},handoff:true,allow_remote:false},models:[],available:false}});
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
    if(data.action==='saveAutonomySettings')result={settings:{...data.settings,revision:(data.settings.revision??0)+1}};
    if(data.action==='saveChatRouting')result={settings:{...data.settings,revision:(data.settings.revision??0)+1}};
    if(data.action==='chatRoutingProgress')result={routing:null};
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
  await expect(page.locator('#codeSkills li')).toHaveCount(100);
  expect(loaded.filter(path=>path==='/assets/coding.js')).toHaveLength(1);
});

test('coding workspace shows the native skills and safely renders catalog descriptions',async({page})=>{
  await setup(page,async(data,route)=>{
    if(data.action==='codeInfo'){
      await route.fulfill({json:{root:'/test-project',test_ready:false,test_detail:'Disabled',coding_skills:[
        {id:'scope-and-plan',title:'Scope and plan',description:'<b>plain text</b>'},
        {id:'owner-controls',title:'Owner controls',description:'Human approval'},
        ...Array.from({length:97},(_,index)=>({id:'skill-'+index,title:'Skill '+index,description:'Bounded guidance'})),
        {id:'extra-skill',title:'Additional skill',description:'Visible at the fixed catalog limit'},
        {id:'overflow',title:'Overflow skill',description:'Must not be displayed'}]}});return true;
    }
  });await ready(page);await page.locator('#openCode').click();
  await expect(page.locator('#codeRoot')).toContainText('/test-project');
  await page.getByText('Grove coding skills',{exact:true}).click();
  await expect(page.locator('#codeSkills')).toContainText('Scope and plan');
  await expect(page.locator('#codeSkills')).toContainText('<b>plain text</b>');
  await expect(page.locator('#codeSkills b')).toHaveCount(0);
  await expect(page.locator('#codeSkills')).toContainText('Human approval');
  await expect(page.locator('#codeSkills')).toContainText('Additional skill');
  await expect(page.locator('#codeSkills li')).toHaveCount(100);
  await expect(page.locator('#codeSkills')).not.toContainText('Overflow skill');
});

test('chat exposes all fixed reasoning skills without opening a coding workspace',async({page})=>{
  const calls=await setup(page);await ready(page);
  await expect(page.locator('#reasoningSkillsPanel')).toHaveJSProperty('open',false);
  await page.locator('#reasoningSkillsPanel > summary').click();
  await expect(page.getByRole('heading',{name:'Set 1: Foundations'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Set 2: Applied reasoning methods'})).toBeVisible();
  await expect(page.locator('#reasoningSkills li')).toHaveCount(100);
  await expect(page.locator('#reasoningSkillsApplied li')).toHaveCount(100);
  await expect(page.locator('#reasoningSkills')).toContainText('Causality versus correlation');
  await expect(page.locator('#reasoningSkills')).toContainText('Conditional probability');
  await expect(page.locator('#reasoningSkills')).toContainText('Professional boundaries');
  await expect(page.locator('#reasoningSkillsApplied')).toContainText('Control groups');
  await expect(page.locator('#reasoningSkillsApplied')).toContainText('Simpson’s paradox');
  await expect(page.locator('#reasoningSkillsApplied')).toContainText('Graph reachability');
  expect(calls.some(call=>call.action==='codeInfo')).toBeFalsy();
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

test('Studio training controls initialize only on first open and retain edits', async ({page}) => {
  await setup(page);
  await ready(page);
  await expect(page.locator('#dims input')).toHaveCount(0);
  await page.locator('#openStudio').click();
  await expect(page.locator('#studio')).toBeVisible();
  await expect(page.locator('#dims input')).toHaveCount(7);
  await expect(page.locator('#estimate')).toContainText('KiB KV cache');
  await page.evaluate(()=>{for(let node=document.getElementById('width').parentElement;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;});
  await page.locator('#width').fill('48');
  await page.evaluate(()=>document.getElementById('studio').close());
  await page.locator('[data-section=training]').click();
  await expect(page.locator('#dims input')).toHaveCount(7);
  await expect(page.locator('#width')).toHaveValue('48');
  await page.locator('#preset').selectOption('Micro');
  await expect(page.locator('#width')).toHaveValue('64');
});

test('startup recovery locks saved jobs immediately but defers polling past initial rendering', async ({page}) => {
  await page.addInitScript(()=>sessionStorage.setItem('groveBookJob',JSON.stringify({id:'saved-import',session:'owner'})));
  const calls=await setup(page);
  await ready(page);
  await expect.poll(()=>calls.some(c=>c.action==='bookJob')).toBeTruthy();
  expect(calls.findIndex(c=>c.action==='history')).toBeLessThan(calls.findIndex(c=>c.action==='bookJob'));
  await page.evaluate(async()=>{
    sessionStorage.setItem('groveBookJob',JSON.stringify({id:'held-import',session:'owner'}));
    window.releaseStartup=null;
    resumeJobs(new Promise(resolve=>window.releaseStartup=resolve));
  });
  await expect(page.locator('#importBooks')).toBeDisabled();
  expect(calls.some(c=>c.job==='held-import')).toBeFalsy();
  await page.evaluate(()=>window.releaseStartup());
  await expect.poll(()=>calls.some(c=>c.job==='held-import'&&c.session==='owner')).toBeTruthy();
});

test('saved-job recovery has a timer fallback when animation frames are suspended', async ({page}) => {
  await page.addInitScript(()=>{
    window.requestAnimationFrame=()=>0;
    sessionStorage.setItem('groveBookJob',JSON.stringify({id:'background-import',session:'owner'}));
  });
  const calls=await setup(page);
  await ready(page);
  await expect.poll(()=>calls.some(c=>c.action==='bookJob'&&c.job==='background-import')).toBeTruthy();
});

test('earlier history prepends text safely without replacing recent messages', async ({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='history') {await route.fulfill({json:{turns:[['new question','new answer']],before:20,has_more:true}});return true;}
    if(data.action==='historyPage') {await route.fulfill({json:{turns:[['<img src=x>','old answer']],before:10,has_more:false}});return true;}
  });
  await ready(page);
  await page.locator('#earlierHistory').click();
  await expect(page.locator('#feed')).toContainText('old answer');
  await expect(page.locator('#feed')).toContainText('new answer');
  await expect(page.locator('#feed img')).toHaveCount(0);
  await expect(page.locator('#earlierHistory')).toBeHidden();
  expect(calls.find(call=>call.action==='historyPage').before).toBe(20);
});

test('older history from a previous workspace cannot enter the new conversation',async({page})=>{
  let held;
  await setup(page,async(data,route)=>{
    if(data.action==='history'){
      await route.fulfill({json:{turns:[[data.session,'current answer']],before:20,has_more:true}});return true;
    }
    if(data.action==='historyPage'){held=route;return true;}
  });
  await ready(page);
  await page.locator('#earlierHistory').click();
  await expect.poll(()=>!!held).toBeTruthy();
  await page.locator('details.settings > summary').click();
  await page.locator('#session').fill('new-workspace');
  await page.locator('#session').press('Tab');
  await expect(page.locator('#feed')).toContainText('new-workspace');
  await held.fulfill({json:{turns:[['PRIVATE OLD QUESTION','PRIVATE OLD ANSWER']],before:10,has_more:false}});
  await page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,50)));
  await expect(page.locator('#feed')).not.toContainText('PRIVATE OLD');
});

test('Electronics topic builds labeled inputs and sends the explicit science command',async({page})=>{
  const calls=await setup(page);
  await page.route('**/stem',route=>route.fulfill({json:{formulas:{},biology:[],electronics:{
    led:{title:'LED series resistor',hint:'Fixed LED forward drop.',fields:[{label:'Supply voltage',example:'5 V'},{label:'LED forward voltage',example:'2 V'},{label:'Target current',example:'10 mA'}]},
    logic:{title:'Static logic-level margins',hint:'Absolute maximum is a damage limit.',fields:[{label:'Driver VOL maximum',example:'0.4 V'},{label:'Driver VOH minimum',example:'2.9 V'}]}
  }}}));
  await ready(page);
  await page.locator('#quickMath').click();
  await expect(page.locator('#stemRun')).toBeEnabled();
  await page.locator('#stemMode').selectOption('electronics');
  await expect(page.locator('#stemHint')).toContainText('not circuit safety certification');
  await expect(page.locator('#stemFields input')).toHaveCount(3);
  await page.getByLabel('Supply voltage',{exact:true}).fill('3.3 V');
  await page.locator('#stemRun').click();
  await expect.poll(()=>calls.some(call=>call.text==='/science electronics led 3.3 V, 2 V, 10 mA')).toBeTruthy();
  await page.locator('#stemOp').selectOption('logic');
  await expect(page.locator('#stemFields input')).toHaveCount(2);
  await expect(page.locator('#stemHint')).toContainText('Absolute maximum');
  await page.locator('#stemHelp').click();
  await expect.poll(()=>calls.some(call=>call.text==='/science electronics help')).toBeTruthy();
});

test('STEM catalog failure can retry without reloading the page',async({page})=>{
  await setup(page);
  let attempts=0;
  await page.route('**/stem',route=>{
    attempts++;
    return route.fulfill({json:attempts===1?{formulas:null,biology:[]}:{formulas:{},biology:[]}});
  });
  await ready(page);
  await page.locator('#quickMath').click();
  await expect(page.locator('#stemFeedback')).toContainText('Invalid tool catalog');
  await expect(page.locator('#stemRun')).toBeDisabled();
  await page.locator('#stemPanel > summary').click();
  await page.locator('#stemPanel > summary').click();
  await expect(page.locator('#stemRun')).toBeEnabled();
  await expect(page.locator('#stemFeedback')).toBeEmpty();
  expect(attempts).toBe(2);
});

test('blank STEM input is blocked locally while other values are preserved',async({page})=>{
  const calls=await setup(page);
  await page.route('**/stem',route=>route.fulfill({json:{formulas:{},biology:[],electronics:{led:{title:'LED',hint:'Fixed drop',fields:[
    {label:'Supply voltage',example:'5 V'},{label:'Forward drop',example:'2 V'},{label:'Current',example:'10 mA'}
  ]}}}}));
  await ready(page);await page.locator('#quickMath').click();
  await expect(page.locator('#stemRun')).toBeEnabled();
  await page.locator('#stemMode').selectOption('electronics');
  const inputs=page.locator('#stemFields input');
  await inputs.nth(0).fill('3.3 V');await inputs.nth(1).fill('   ');
  await page.locator('#stemRun').click();
  await expect(page.locator('#stemFeedback')).toContainText('Complete the required fields');
  expect(calls.filter(call=>call.action==='ask')).toHaveLength(0);
  await expect(inputs.nth(0)).toHaveValue('3.3 V');await expect(inputs.nth(2)).toHaveValue('10 mA');
  await inputs.nth(1).fill('2 V');await page.locator('#stemRun').click();
  await expect.poll(()=>calls.some(call=>call.text==='/science electronics led 3.3 V, 2 V, 10 mA')).toBeTruthy();
  await expect(page.locator('#stemFeedback')).toBeEmpty();
});

test('activity workspace shows recorded tools safely and stops polling on close',async({page})=>{
  await setup(page);
  let reads=0;
  await page.route('**/activity',route=>{reads++;return route.fulfill({json:{state:'running',current_step:'Running baseline tests',goal:'Improve arithmetic',events:[
    {stage:'planning',title:'Selecting a task',detail:'Previously failing baseline'},
    {stage:'result',title:'Baseline test result',command:['docker','run','local-image'],status:1,output:'<script>window.activityInjected=true</script>\nFAILED'}
  ]}})});
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityDialog')).toBeVisible();
  await expect(page.locator('#activityStep')).toHaveText('Running baseline tests');
  await page.locator('#activityTimeline summary').click();
  await expect(page.locator('#activityTimeline')).toContainText('FAILED');
  await expect(page.locator('#activityTimeline')).toContainText('docker');
  expect(await page.evaluate(()=>window.activityInjected)).toBeUndefined();
  await page.locator('#followActivity').uncheck();
  await page.locator('#refreshActivity').click();await expect.poll(()=>reads).toBe(2);
  await page.locator('#closeActivity').click();
  await page.waitForTimeout(2700);expect(reads).toBe(2);
});

test('activity workspace explains a not-started or disabled loop',async({page})=>{
  await setup(page);let report={state:'not_started',events:[],message:'No autonomous experiment has run yet.'};
  await page.route('**/activity',route=>route.fulfill({json:report}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityNotice')).toContainText('No autonomous experiment');
  await expect(page.locator('#activityTimeline')).toContainText('No recorded events');
  report={state:'disabled',events:[],message:'Local experiment activity is unavailable in shared preview.'};
  await page.locator('#refreshActivity').click();
  await expect(page.locator('#activityBenchmark')).toContainText('unavailable in shared preview');
  await expect(page.locator('#activityProposal')).toContainText('unavailable in shared preview');
});

test('activity skill growth shows evidence and requires explicit owner review',async({page})=>{
  let skill={id:'learned-example',title:'Review failures',description:'A bounded rule.',guidance:'<img src=x onerror="window.skillInjected=true">',stage:'review',origin:'model',status:'proposed',observations:0};
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='skillReview') { skill={...skill,status:data.decision==='approve'?'active':'rejected'};await route.fulfill({json:{skill}});return true; }
    if(data.action==='skillSuggest') { await route.fulfill({json:{skill}});return true; }
  });
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[],skills:{fixed:677,coding_fixed:173,reasoning_fixed:300,writing_fixed:90,research_fixed:90,self_maintenance_fixed:24,active:skill.status==='active'?1:0,proposed:skill.status==='proposed'?1:0,skills:[skill]}}}));
  await ready(page);await page.locator('#openActivity').click();await page.locator('#skillPanel > summary').click();
  await expect(page.locator('#skillStatus')).toContainText('677 fixed skills (173 coding · 300 reasoning · 90 writing · 90 research · 24 self-maintenance)');
  await expect(page.locator('#skillList')).toContainText('<img src=x');
  expect(await page.evaluate(()=>window.skillInjected)).toBeUndefined();
  await expect(page.locator('#suggestSkill')).toBeDisabled();await page.locator('#skillModel').selectOption('Chat');
  await page.locator('#suggestSkill').click();await expect(page.locator('#skillMessage')).toContainText('Owner approval is required');
  await page.locator('#skillList').getByRole('button',{name:'Approve'}).click();
  await expect(page.locator('#skillMessage')).toContainText('active');
  expect(calls.some(call=>call.action==='skillReview'&&call.skill==='learned-example'&&call.decision==='approve')).toBeTruthy();
  expect(calls.some(call=>call.action==='skillSuggest'&&call.model==='Chat')).toBeTruthy();
});


test('zero-w profile hides blocked panels but keeps chat', async ({page}) => {
  await setup(page);
  status.zero_w = true;
  try {
    await ready(page);
    await expect(page.locator('#bookPanel')).toBeHidden();
    await expect(page.locator('#openStudio')).toBeHidden();
    await expect(page.locator('#chatSetupPanel')).toBeHidden();
    await expect(page.locator('.chat-card')).toBeVisible();
  } finally {
    delete status.zero_w;
  }
});
test('activity shows opt-in proposals and distinguishes a missing benchmark baseline',async({page})=>{
  await setup(page);
  let report={state:'awaiting_review',events:[],proposal:{state:'published',url:'https://github.com/owner/repo/pull/7',draft:true},
    growth:{deterministic:{passed:17,total:17,comparison:null},models:[]}};
  await page.route('**/activity',route=>route.fulfill({json:report}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityProposal a')).toHaveAttribute('href','https://github.com/owner/repo/pull/7');
  await expect(page.locator('#activityBenchmark')).toContainText('no baseline set');
  report={...report,proposal:{state:'publication_failed',url:'javascript:alert(1)',error:'Owner inspection required.'},
    growth:{deterministic:{passed:16,total:17,comparison:{comparable:true,regressions:['arithmetic']}},models:[{model:'Configured model',passed:3,total:4}]}};
  await page.locator('#refreshActivity').click();
  await expect(page.locator('#activityProposal')).toContainText('Owner inspection required');
  await expect(page.locator('#activityProposal a')).toHaveCount(0);
  await expect(page.locator('#activityBenchmark')).toContainText('1 baseline regressions');
  await expect(page.locator('#activityBenchmark')).toContainText('Configured model');
});

test('activity explains actions with evidence and uncertainty without rendering summary HTML',async({page})=>{
  await setup(page);
  const summary={action:'Testing a development candidate',why:'Compare against unchanged reference tests.',evidence:'Exit status 1 recorded.',uncertainty:'May be a test or environment problem.',next:'Inspect output before a bounded repair.'};
  await page.route('**/activity',route=>route.fulfill({json:{state:'running',current_summary:summary,events:[{stage:'result',title:'Test result',summary:{...summary,evidence:'<img src=x onerror="window.summaryInjected=true">'}}]}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activitySummary')).toContainText(summary.why);
  await expect(page.locator('#activitySummary')).toContainText(summary.uncertainty);
  await expect(page.locator('#activitySummary')).toContainText(summary.next);
  await page.locator('#activityTimeline summary').click();
  await expect(page.locator('#activityTimeline')).toContainText('<img src=x');
  expect(await page.evaluate(()=>window.summaryInjected)).toBeUndefined();
  await expect(page.locator('.activity-summary-label')).toContainText('not hidden thoughts');
});

test('activity shows evidence-based decisions safely and clears older decisions',async({page})=>{
  await setup(page);
  let data={state:'runner_error',events:[],decision:{action:'stop',reason:'candidate_runner_error',guidance:'Inspect Docker before retrying.',
    baseline:{kind:'passed'},candidate:{kind:'runner_error'}}};
  await page.route('**/activity',route=>route.fulfill({json:data}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityDecision')).toContainText('Decision: stop · candidate runner error');
  await expect(page.locator('#activityDecision')).toContainText('Inspect Docker before retrying.');
  await expect(page.locator('#activityDecision')).toContainText('Baseline: passed · Candidate: runner error');
  data={state:'not_started',events:[],decision:{action:'draft',guidance:'<img src=x onerror="window.decisionInjected=true">'}};
  await page.locator('#refreshActivity').click();
  await expect(page.locator('#activityDecision')).toContainText('<img src=x');
  expect(await page.evaluate(()=>window.decisionInjected)).toBeUndefined();
  data={state:'not_started',events:[]};await page.locator('#refreshActivity').click();
  await expect(page.locator('#activityDecision')).toBeEmpty();
});

test('activity shows idle review holds and last process failure without implying a new run',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'awaiting_review',events:[],scheduler:{state:'pending_review',runs:1,last_exit_state:'failed',last_exit_code:2}}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityScheduler')).toContainText('waiting for owner review');
  await expect(page.locator('#activityScheduler')).toContainText('unchanged candidates will not rerun');
  await expect(page.locator('#activityScheduler')).toContainText('Last idle process: failed (exit 2)');
});

test('activity explains runner setup without implying a launch',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[],scheduler:{state:'needs_runner_setup',runs:0,message:'Configured local test image is unavailable',retry_after:1800000060}}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityScheduler')).toContainText('isolated test runner is not ready');
  await expect(page.locator('#activityScheduler')).toContainText('0 launches today');
  await expect(page.locator('#activityScheduler')).toContainText('Configured local test image is unavailable');
  await expect(page.locator('#activityScheduler')).toContainText('Recheck no earlier than');
});

test('activity shows the exit code for a current failed idle process',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[],scheduler:{state:'failed',runs:1,last_exit_state:'failed',last_exit_code:2}}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityScheduler')).toContainText('failed (exit 2)');
});

test('activity distinguishes idle yields from owner pauses and unreadable controls',async({page})=>{
  await setup(page);
  let data={state:'yielded',stop_reason:'waiting_for_idle',message:'Idle work yielded to dashboard activity.',events:[],
    owner_control:{paused:false,instruction:''},scheduler:{state:'waiting_for_idle',runs:1},
    current_summary:{action:'Experiment: yielded',evidence:'Dashboard activity returned; idle work yielded at a checkpoint.',next:'A later idle launch starts fresh.'}};
  await page.route('**/activity',route=>route.fulfill({json:data}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityState')).toHaveText('yielded · dashboard activity returned');
  await expect(page.locator('#activityNotice')).toContainText('dashboard activity');
  await expect(page.locator('#activitySummary')).toContainText('A later idle launch starts fresh');
  await expect(page.locator('#activitySummary')).not.toContainText('owner paused');
  data={state:'paused',stop_reason:'owner_paused',message:'Paused by owner.',events:[],owner_control:{paused:true,instruction:''},scheduler:{state:'owner_paused',runs:1}};
  await page.locator('#refreshActivity').click();
  await expect(page.locator('#activityState')).toHaveText('paused');
  await expect(page.locator('#activityNotice')).toContainText('Paused by owner');
  await expect(page.locator('#activityScheduler')).toContainText('paused by owner');
  data={state:'paused',stop_reason:'owner_control_unavailable',message:'Owner control is unreadable.',events:[],
    owner_control:{paused:true,instruction:'',error:'Set Pause or Resume explicitly to recover.'},scheduler:{state:'owner_control_unavailable',runs:0}};
  await page.locator('#refreshActivity').click();
  await expect(page.locator('#activityState')).toHaveText('paused · owner controls unavailable');
  await expect(page.locator('#autonomyControlState')).toContainText('Set Pause or Resume explicitly');
  await expect(page.locator('#activityScheduler')).toContainText('owner controls unavailable');
});

test('activity distinguishes launch failures, retry timing and the selected model',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',model:'Configured specialist',task_kind:'research',events:[],
    model_profile:{coding:'specialized',min_memory_bytes:8589934592,context_tokens:32768,autonomy_coding:true},
    scheduler:{state:'launch_failed',runs:1,message:'Idle process could not start: unavailable',retry_after:1800000300}}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#activityScheduler')).toContainText('launch failed');
  await expect(page.locator('#activityScheduler')).toContainText('1 launch today');
  await expect(page.locator('#activityScheduler')).toContainText('Retry no earlier than');
  await expect(page.locator('#activityScheduler')).toContainText('unavailable');
  await expect(page.locator('#activityModel')).toContainText('Configured specialist');
  await expect(page.locator('#activityModel')).toContainText('research');
  await expect(page.locator('#activityModel')).toContainText('coding: specialized');
  await expect(page.locator('#activityModel')).toContainText('RAM floor: 8 GiB');
  await expect(page.locator('#activityModel')).toContainText('context: 32,768 tokens');
  await expect(page.locator('#activityDialog')).toContainText('not a fit or quality guarantee');
});

test('activity shows bounded checkpoint and held-out policy evidence without raw output',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'paused',events:[],task_type:'coding',test_mode:'isolated',
    checkpoint:{completed:['baseline','draft'],reused:['baseline'],resumable:true},heldout:{state:'not_verified'},
    flakiness:{baseline:{state:'stable_pass'}},diff_stats:{total:4},safety:{requires_owner_permission:false},
    reference_integrity:{checked:true,changed:[]},acceptance_checks:[{state:'met'},{state:'not_verified'}]}}));
  await ready(page);await page.locator('#openActivity').click();await page.locator('#activityPolicyPanel > summary').click();
  await expect(page.locator('#activityPolicy')).toContainText('Workflow: coding · isolated');
  await expect(page.locator('#activityPolicy')).toContainText('Checkpoint stages: baseline, draft');
  await expect(page.locator('#activityPolicy')).toContainText('Reused: baseline');
  await expect(page.locator('#activityPolicy')).toContainText('Held-out: not verified');
  await expect(page.locator('#activityPolicy')).toContainText('Diff: 4 changed lines');
  await expect(page.locator('#activityPolicy')).toContainText('Acceptance: 1/2 met');
  await expect(page.locator('#activityPolicy')).not.toContainText('private');
});

test('activity owner pause and direction use explicit control actions',async({page})=>{
  const calls=await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[],owner_control:{paused:false,instruction:''}}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#pauseAutonomy')).toBeEnabled();
  await page.locator('#pauseAutonomy').click();
  await expect.poll(()=>calls.some(c=>c.action==='pauseAutonomy')).toBeTruthy();
  await expect(page.locator('#autonomyControls')).toBeEnabled();
  await page.locator('#autonomyInstruction').fill('Focus on failed tests');
  await expect(page.locator('#autonomyInstruction')).toHaveValue('Focus on failed tests');
  await page.locator('#saveAutonomyInstruction').click();
  await expect.poll(()=>calls.filter(c=>c.action==='directAutonomy')).toEqual([expect.objectContaining({instruction:'Focus on failed tests'})]);
});

test('cluster onboarding previews only public fields and submits explicit enrollment',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='enrollWorker'){await route.fulfill({json:{worker:'pi-one',message:'Worker registered. No job was started.'}});return true;}
  });
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#clusterSetupControls')).toBeEnabled();
  const enrollment={version:1,id:'pi-one',url:'https://pi-one.local:8091',token:'test-secret-must-not-be-displayed',certificate:'test-certificate',models:['local-model'],test_image_configured:true};
  await page.locator('#workerJoinFile').setInputFiles({name:'join.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(enrollment))});
  await expect(page.locator('#workerJoinPreview')).toContainText('pi-one');
  await expect(page.locator('#activityDialog')).not.toContainText(enrollment.token);
  await page.locator('#workerJoinModel').selectOption('local-model');
  await page.locator('#workerJoinTests').check();
  await page.locator('#enrollWorkerButton').click();
  await expect(page.locator('#workerJoinStatus')).toContainText('No job was started');
  expect(calls.some(c=>c.action==='enrollWorker'&&c.worker_model==='local-model'&&c.use_tests)).toBeTruthy();
  await expect(page.locator('#workerJoinFile')).toHaveValue('');
});

test('network panel checks registered workers and requires explicit scoped scan consent',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='checkWorkers'){
      await route.fulfill({json:{message:'Snapshot only',workers:[
        {id:'pi-one',url:'https://pi-one.local:8091',state:'busy',tests:true,models:['local-model'],host:{cpus:4,memory_available_bytes:1073741824,memory_total_bytes:2147483648}},
        {id:'pi-two',url:'https://pi-two.local:8091',state:'offline',problem:'certificate',message:'Certificate verification failed'}]}});return true;
    }
    if(data.action==='scanWorkers'){
      await route.fulfill({json:{checked:2,message:'Identity unverified',candidates:[{address:'192.168.1.2',port:8091,state:'open'}]}});return true;
    }
  });
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await ready(page);await page.locator('#openNetwork').click();
  await expect(page.locator('#networkPanel')).toHaveAttribute('open','');
  await page.locator('#checkWorkers').click();
  await expect(page.locator('#registeredWorkers')).toContainText('pi-one · busy');
  await expect(page.locator('#registeredWorkers')).toContainText('1024 MiB');
  await expect(page.locator('#registeredWorkers')).toContainText('certificate');
  await page.locator('#scanWorkers').click();
  expect(calls.some(c=>c.action==='scanWorkers')).toBeFalsy();
  await page.locator('#workerScanRange').fill('192.168.1.0/30');
  await page.locator('#workerScanConsent').check();await page.locator('#scanWorkers').click();
  await expect(page.locator('#workerScanResults')).toContainText('identity unverified');
  expect(calls.some(c=>c.action==='scanWorkers'&&c.cidr==='192.168.1.0/30'&&c.port===8091)).toBeTruthy();
});

test('idle goals load and save scoped persistent settings without starting a run', async ({page}) => {
  const calls = await setup(page);
  await page.route('**/autonomy/settings', route => route.fulfill({json: {
    settings: {enabled:true, idle_seconds:300, daily_runs:3, goals:[
      {id:'goal-one', text:'Investigate numeric edge cases', task_id:'scope-one', priority:3, enabled:true}
    ]}, tasks:[{id:'scope-one', label:'numeric_range.py'}]
  }}));
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#idleGoalSettings > summary').click();
  await page.getByRole('button',{name:'Load goals & settings'}).click();
  await expect(page.getByLabel('Goal 1', {exact:true})).toHaveValue('Investigate numeric edge cases');
  await page.getByLabel('Goal 1', {exact:true}).fill('Preserve legitimate zeros');
  await page.locator('#idleWorkSeconds').fill('600');
  await page.getByRole('button',{name:'Save idle settings'}).click();
  await expect(page.locator('#idleGoalStatus')).toContainText('Saved.');
  const saved = calls.find(call=>call.action==='saveAutonomySettings');
  expect(saved.settings.idle_seconds).toBe(600);
  expect(saved.settings.goals[0].text).toBe('Preserve legitimate zeros');
  expect(saved.settings.goals[0].task_id).toBe('scope-one');
  expect(calls.some(call=>call.action==='userActivity')).toBe(true);
  expect(calls.some(call=>call.action==='codeDraftBatch')).toBe(false);
});

test('idle settings expose model setup and corrupt-budget guidance without inventing launches',async({page})=>{
  await setup(page);
  let scheduler={state:'needs_model_setup',runs:0,message:'Configure an installed coding model.'};
  await page.route('**/autonomy/settings',route=>route.fulfill({json:{settings:{enabled:true,idle_seconds:300,daily_runs:3,goals:[
    {id:'one',text:'Investigate',task_id:'scope',priority:3,enabled:true}]},tasks:[{id:'scope',label:'a.py'}],scheduler}}));
  await ready(page);await page.locator('details.settings > summary').click();await page.locator('#idleGoalSettings > summary').click();
  await page.locator('#loadIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('coding model is not available');
  await expect(page.locator('#idleGoalStatus')).toContainText('Configure an installed coding model');
  scheduler={state:'needs_runner_setup',runs:0,message:'Local Docker is unavailable.',retry_after:1800000060};
  await page.locator('#loadIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('isolated test runner is not ready');
  await expect(page.locator('#idleGoalStatus')).toContainText('Local Docker is unavailable');
  scheduler={state:'configuration_error',runs:24,budget_invalid:true,message:'Inspect and repair local scheduler state.'};
  await page.locator('#loadIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('launch budget unavailable');
  await expect(page.locator('#idleGoalStatus')).not.toContainText('24 launches today');
});

test('idle settings unavailable in preview remain disabled', async ({page}) => {
  await setup(page);
  await page.route('**/autonomy/settings', route => route.fulfill({json: {
    disabled:true, message:'Idle autonomy settings are local-only'
  }}));
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#idleGoalSettings > summary').click();
  await page.locator('#loadIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('local-only');
  await expect(page.locator('#saveIdleGoals')).toBeDisabled();
});

test('idle goal criteria dependencies owner completion and budgets persist in save payload', async ({page}) => {
  const calls = await setup(page);
  await page.route('**/autonomy/settings', route => route.fulfill({json: {
    settings: {enabled:true, idle_seconds:300, daily_runs:3,
      budgets:{runtime_seconds:3600,model_calls:24,storage_bytes:268435456,workers:1},goals:[
      {id:'first',text:'Fix one demonstrated defect',task_id:'scope',priority:3,enabled:true,criteria:'',depends_on:[],completed:false},
      {id:'second',text:'Follow-up investigation',task_id:'scope',priority:2,enabled:true,criteria:'',depends_on:['first'],completed:false}
    ]}, tasks:[{id:'scope',label:'numeric_range.py'}]
  }}));
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#idleGoalSettings > summary').click();
  await page.locator('#loadIdleGoals').click();
  await page.getByLabel('Acceptance criteria 1',{exact:true}).fill('Reproduction fails before and passes after');
  await page.getByLabel('Owner verified completion 1',{exact:true}).check();
  await page.locator('#idleCallBudget').fill('12');
  await page.locator('#saveIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('Saved.');
  const saved=calls.find(call=>call.action==='saveAutonomySettings').settings;
  expect(saved.goals[0].completed).toBe(true);
  expect(saved.goals[0].criteria).toContain('Reproduction');
  expect(saved.goals[1].depends_on).toEqual(['first']);
  expect(saved.budgets.model_calls).toBe(12);
  expect(saved.budgets.workers).toBe(1);
});

test('stale idle settings preserve local edits and require reload/merge without retry', async ({page}) => {
  let attempts=0, loads=0;
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='saveAutonomySettings' && ++attempts===1) {
      await route.fulfill({status:409,json:{error:'Settings changed elsewhere',conflict:true}});return true;
    }
  });
  await page.route('**/autonomy/settings',route=>route.fulfill({json:{
    settings:{revision:loads++ ? 8 : 7,enabled:true,idle_seconds:300,daily_runs:3,goals:[
      {id:'one',text:loads>1?'Another tab edit':'Original',task_id:'scope',priority:3,enabled:true}
    ]},tasks:[{id:'scope',label:'a.py'}]
  }}));
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#idleGoalSettings > summary').click();
  await page.locator('#loadIdleGoals').click();
  await page.getByLabel('Goal 1',{exact:true}).fill('My unsaved edit');
  await page.locator('#saveIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('Your edits are still here');
  await expect(page.getByLabel('Goal 1',{exact:true})).toHaveValue('My unsaved edit');
  expect(calls.filter(call=>call.action==='saveAutonomySettings')).toHaveLength(1);
  expect(calls.find(call=>call.action==='saveAutonomySettings').settings.revision).toBe(7);
  await page.locator('#loadIdleGoals').click();
  await expect(page.getByLabel('Goal 1',{exact:true})).toHaveValue('Another tab edit');
  await page.getByLabel('Goal 1',{exact:true}).fill('Merged owner goal');
  await page.locator('#saveIdleGoals').click();
  await expect(page.locator('#idleGoalStatus')).toContainText('Saved.');
  expect(calls.filter(call=>call.action==='saveAutonomySettings').at(-1).settings.revision).toBe(8);
});

test('idle settings revision advances without erasing edits made during save',async({page})=>{
  let release;
  const gate=new Promise(resolve=>{release=resolve});
  let first=true;
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='saveAutonomySettings' && first) {
      first=false;await gate;
      await route.fulfill({json:{settings:{...data.settings,revision:data.settings.revision+1}}});return true;
    }
  });
  await page.route('**/autonomy/settings',route=>route.fulfill({json:{
    settings:{revision:2,enabled:true,idle_seconds:300,daily_runs:3,goals:[
      {id:'one',text:'Original',task_id:'scope',priority:3,enabled:true}
    ]},tasks:[{id:'scope',label:'a.py'}]
  }}));
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#idleGoalSettings > summary').click();
  await page.locator('#loadIdleGoals').click();
  await page.locator('#saveIdleGoals').click();
  await expect(page.locator('#loadIdleGoals')).toBeDisabled();
  await page.getByLabel('Goal 1',{exact:true}).fill('Newer unsaved goal');
  release();
  await expect(page.locator('#idleGoalStatus')).toContainText('Saved.');
  await expect(page.getByLabel('Goal 1',{exact:true})).toHaveValue('Newer unsaved goal');
  await page.locator('#saveIdleGoals').click();
  await expect.poll(()=>calls.filter(call=>call.action==='saveAutonomySettings').length).toBe(2);
  const last=calls.filter(call=>call.action==='saveAutonomySettings').at(-1).settings;
  expect(last.revision).toBe(3);expect(last.goals[0].text).toBe('Newer unsaved goal');
});

test('Activity persistently displays degraded worker monitoring as plain text',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[],owner_control:{paused:false,instruction:''},
    monitor:{state:'degraded',category:'configuration',last_attempt:1800000000,
      message:'Inspect monitoring configuration. <script>window.monitorInjected=true</script>'}}}));
  await page.goto(origin);
  await page.locator('#openActivity').click();
  await expect(page.locator('#workerMonitorStatus')).toContainText('Worker monitoring: degraded');
  await expect(page.locator('#workerMonitorStatus')).toContainText('<script>');
  await expect(page.locator('#workerMonitorStatus')).toContainText('Last check:');
  expect(await page.evaluate(()=>window.monitorInjected)).toBeUndefined();
});

test('application builder creates a separate starter, retains revisions and exports without deployment',async({page})=>{
  let project={id:'a'.repeat(24),kind:'cli',description:'Build a useful tool',revision:null,status:'planned'};
  let files={'app.py':'answer = 1\n','test_app.py':'# tests\n','README.md':'<script>window.appInjected=true</script>'};
  const calls=await setup(page,async(data,route)=>{
    if(!data.action.startsWith('app'))return;
    let result={};
    if(data.action==='appList')result={projects:project.revision?[project]:[]};
    if(data.action==='appTools')result={tests:{available:false,detail:'Configure Docker.'},rea:{available:false,detail:'Optional REA not installed.'}};
    if(data.action==='appCreate') {project.description=data.description;result={project};}
    if(data.action==='appScaffold') {project={...project,revision:'b'.repeat(24),status:'scaffolded'};result={project};}
    if(data.action==='appOpen')result={project,files};
    if(data.action==='appSave') {expect(data.revision).toBe('b'.repeat(24));files={...files,...data.files};project={...project,revision:'c'.repeat(24),status:'edited'};result={project};}
    if(data.action==='appExport')result={filename:'grove-app.zip',base64:Buffer.from('synthetic zip').toString('base64')};
    await route.fulfill({json:result});return true;
  });
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#openApplications').click();
  await expect(page.locator('#applicationDialog')).toBeVisible();
  await page.locator('#applicationDescription').fill('Build a useful tool');
  await page.locator('#createApplication').click();
  await expect(page.locator('#applicationSummary')).toContainText('scaffolded');
  await expect(page.locator('#applicationContent')).toHaveValue('answer = 1\n');
  await page.locator('#applicationContent').fill('answer = 42\n');
  await page.locator('#saveApplicationFile').click();
  await expect(page.locator('#applicationSummary')).toContainText('edited');
  await expect(page.locator('#applicationContent')).toHaveValue('answer = 42\n');
  await page.locator('#applicationFile').selectOption('README.md');
  await expect(page.locator('#applicationContent')).toHaveValue('<script>window.appInjected=true</script>');
  expect(await page.evaluate(()=>window.appInjected)).toBeUndefined();
  const download=page.waitForEvent('download');
  await page.locator('#exportApplication').click();
  expect((await download).suggestedFilename()).toBe('grove-app.zip');
  expect(calls.some(call=>['appGenerate','appRepair','codeApply','train'].includes(call.action))).toBe(false);
});

test('application generation failure preserves edited source and reports the failure',async({page})=>{
  const project={id:'a'.repeat(24),kind:'cli',description:'A tool',revision:'b'.repeat(24),status:'scaffolded'};
  await setup(page,async(data,route)=>{
    if(!data.action.startsWith('app'))return;
    if(data.action==='appGenerate'){await route.fulfill({status:400,json:{error:'Configured coding model is unavailable'}});return true;}
    const result=data.action==='appTools'?{tests:{detail:'Docker'},rea:{detail:'Optional'}}:
      data.action==='appList'?{projects:[project]}:{project,files:{'app.py':'answer=1\n'}};
    await route.fulfill({json:result});return true;
  });
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#openApplications').click();
  await page.locator('#openApplication').click();
  await expect(page.locator('#applicationContent')).toHaveValue('answer=1\n');
  await page.locator('#generateApplication').click();
  await expect(page.locator('#applicationStatus')).toContainText('coding model is unavailable');
  await expect(page.locator('#applicationContent')).toHaveValue('answer=1\n');
  await expect(page.locator('#applicationSummary')).toContainText('scaffolded');
});

test('application file growth, removal, dependencies and restore retain revision provenance',async({page})=>{
  const id='a'.repeat(24), first='b'.repeat(24);
  let project={id,kind:'cli',description:'Growing app',revision:first,status:'scaffolded'};
  let files={'app.py':'answer=1\n','requirements.txt':'example==1.0\n'};
  const originals={...files};
  const history=[{revision:first,status:'scaffolded',paths:Object.keys(files)}];
  let serial=0;
  const calls=await setup(page,async(data,route)=>{
    if(!data.action.startsWith('app'))return;
    let result={};
    if(data.action==='appTools')result={tests:{detail:'Configured runner'},rea:{detail:'Optional'}};
    if(data.action==='appList')result={projects:[project]};
    if(data.action==='appOpen')result={project,files,history:{revisions:history},dependencies:{dependencies:[{specification:'example==1.0'}],message:'Nothing installed'}};
    if(data.action==='appSave' || data.action==='appRestore'){
      if(data.action==='appRestore'){
        expect(data.current_revision).toBe(project.revision);expect(data.revision).toBe(first);files={...originals};
      }else{
        expect(data.revision).toBe(project.revision);
        for(const [path,content] of Object.entries(data.files)){if(content===null)delete files[path];else files[path]=content;}
      }
      project={...project,revision:String(++serial).repeat(24),status:data.action==='appRestore'?'restored':'edited'};
      history.unshift({revision:project.revision,status:project.status,paths:Object.keys(files)});
      result={project};
    }
    await route.fulfill({json:result});return true;
  });
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#openApplications').click();
  await page.locator('#openApplication').click();
  await expect(page.locator('#applicationDependencies')).toContainText('example==1.0');
  await page.locator('#applicationNewPath').fill('package.json');
  await page.locator('#addApplicationFile').click();
  await expect(page.locator('#applicationFile')).toHaveValue('package.json');
  await expect(page.locator('#applicationContent')).toHaveValue('{}\n');
  await page.locator('#removeApplicationFile').click();
  await expect(page.locator('#applicationFile option')).toHaveCount(2);
  await page.locator('#applicationHistory').selectOption(first);
  await page.locator('#restoreApplication').click();
  await expect(page.locator('#applicationSummary')).toContainText('restored');
  expect(calls.filter(call=>call.action==='appSave')).toHaveLength(2);
  expect(calls.some(call=>call.action==='appRestore')).toBe(true);
  expect(calls.some(call=>['appGenerate','codeApply','installPack'].includes(call.action))).toBe(false);
});

test('model file planning feeds project creation and requested changes target selected files',async({page})=>{
  const plan={summary:'A useful utility',files:[{path:'app.py',purpose:'Logic'},{path:'test_app.py',purpose:'Tests'}],acceptance:['Expected output for known input'],limitations:['Local use only']};
  let project={id:'a'.repeat(24),kind:'utility',description:'A useful utility',revision:null,status:'planned',plan};
  let files={'app.py':'answer=1\n','test_app.py':'# independent context\n'};
  const calls=await setup(page,async(data,route)=>{
    if(!data.action.startsWith('app'))return;
    let result={};
    if(data.action==='appTools')result={tests:{detail:'Configured'},rea:{detail:'Optional'}};
    if(data.action==='appList')result={projects:project.revision?[project]:[]};
    if(data.action==='appPlan')result={plan};
    if(data.action==='appCreate'){expect(data.plan).toEqual(plan);expect(data.paths).toEqual(['app.py','test_app.py']);result={project};}
    if(data.action==='appScaffold'){project={...project,revision:'b'.repeat(24),status:'scaffolded'};result={project};}
    if(data.action==='appOpen')result={project,files};
    if(data.action==='appChange'){
      expect(data.paths).toEqual(['app.py']);expect(data.revision).toBe('b'.repeat(24));
      expect(data.instruction).toBe('Return the corrected answer');
      files={...files,'app.py':'answer=42\n'};project={...project,revision:'c'.repeat(24),status:'generated'};result={project};
    }
    await route.fulfill({json:result});return true;
  });
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#openApplications').click();
  await page.locator('#applicationKind').selectOption('utility');
  await page.locator('#applicationDescription').fill('A useful utility');
  await page.locator('#planApplication').click();
  await expect(page.locator('#applicationPaths')).toHaveValue('app.py\ntest_app.py');
  await expect(page.locator('#applicationPlan')).toContainText('Expected output for known input');
  await page.locator('#createApplication').click();
  await expect(page.locator('#applicationSummary')).toContainText('scaffolded');
  await page.locator('#applicationInstruction').fill('Return the corrected answer');
  await page.locator('#applicationTargets').fill('app.py');
  await page.locator('#changeApplication').click();
  await expect(page.locator('#applicationContent')).toHaveValue('answer=42\n');
  expect(calls.some(call=>call.action==='appChange')).toBe(true);
  expect(calls.some(call=>call.action==='appGenerate')).toBe(false);
});

test('application quality separates static findings, tests and advisory fresh-context review',async({page})=>{
  const project={id:'a'.repeat(24),kind:'utility',description:'A useful library',revision:'b'.repeat(24),status:'scaffolded'};
  let reviewed=false;
  const calls=await setup(page,async(data,route)=>{
    if(!data.action.startsWith('app'))return;
    let result={};
    if(data.action==='appTools')result={tests:{detail:'Configured'},rea:{detail:'Optional'}};
    if(data.action==='appList')result={projects:[project]};
    if(data.action==='appReview'){reviewed=true;result={review:{result:{verdict:'changes_requested',authority:'advisory only'}}};}
    if(data.action==='appOpen')result={project,files:{'app.py':'def transform(text): return text.strip()\n'},quality:{
      test_state:'not_run',review_state:reviewed?'current':'not_run',findings:[{message:'Starter content remains; <script>window.qualityInjected=true</script>'}],
      review:reviewed?{result:{verdict:'changes_requested',authority:'advisory only'}}:null}};
    await route.fulfill({json:result});return true;
  });
  await page.goto(origin);
  await page.locator('details.settings > summary').click();
  await page.locator('#openApplications').click();
  await page.locator('#openApplication').click();
  await page.getByText('Coding quality evidence and guidance',{exact:true}).click();
  await expect(page.locator('#applicationQuality')).toContainText('not_run');
  await expect(page.locator('#applicationQuality')).toContainText('Starter content remains');
  await page.locator('#reviewApplication').click();
  await expect(page.locator('#applicationQuality')).toContainText('changes_requested');
  await expect(page.locator('#applicationQuality')).toContainText('advisory only');
  expect(await page.evaluate(()=>window.qualityInjected)).toBeUndefined();
  expect(calls.some(call=>call.action==='appReview')).toBe(true);
  expect(calls.some(call=>['appGenerate','appRepair','codeApply'].includes(call.action))).toBe(false);
});

test('persistent research cites sources and labels model assessment as non-verified',async({page})=>{
  const note={id:'a'.repeat(24),question:'Does this version support Unicode?',status:'evidence_collected_not_verified',sources:[{
    url:'https://pypi.org/project/example/1.0/',version:'1.0',text:'Supports Unicode. <script>window.researchInjected=true</script>'}]};
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='researchCollect'){
      expect(data.sources).toEqual([{kind:'pypi',package:'example',version:'1.0'}]);
      await route.fulfill({json:{note}});return true;
    }
    if(data.action==='researchAssess'){
      expect(data.research).toBe(note.id);
      await route.fulfill({json:{note,assessment:{verdict:'supported',authority:'model-assisted assessment; not a verified fact',citations:[{source:1,quote:'Supports Unicode.',url:note.sources[0].url}]}}});return true;
    }
  });
  await ready(page);
  await page.locator('#internetPanel > summary').click();
  await page.getByText('Save sources and assess a claim',{exact:true}).click();
  await page.locator('#researchQuestion').fill(note.question);
  await page.locator('#researchKind').selectOption('pypi');
  await page.locator('#researchTarget').fill('example');
  await page.locator('#researchDetail').fill('1.0');
  await page.locator('#collectResearch').click();
  await expect(page.locator('#researchEvidence')).toContainText('evidence_collected_not_verified');
  await expect(page.locator('#researchId')).toHaveValue(note.id);
  await page.locator('#assessResearch').click();
  await expect(page.locator('#researchStatus')).toContainText('not a verified fact');
  await expect(page.locator('#researchEvidence')).toContainText(note.sources[0].url);
  expect(await page.evaluate(()=>window.researchInjected)).toBeUndefined();
  expect(calls.some(call=>call.action==='researchAssess')).toBe(true);
});

test('Auto settings are opt-in, explicit and preserve edits on conflict',async({page})=>{
  const settings={revision:0,enabled:false,default:'',models:[],routes:{coding:'',research:'',writing:''},handoff:true,allow_remote:false};
  let saves=0;
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='saveChatRouting'){
      saves++;
      if(saves===1)await route.fulfill({json:{settings:{...data.settings,revision:data.settings.revision+1}}});
      else await route.fulfill({status:409,json:{error:'Settings changed elsewhere',conflict:true}});return true;
    }
  });
  await page.route('**/chat-routing',route=>route.fulfill({json:{settings,models:[{name:'General',remote:false},{name:'Coder',remote:false},{name:'Remote',remote:true}],available:false}}));
  await ready(page);await page.locator('details.settings > summary').click();await page.locator('#autoChatSettings > summary').click();
  await expect(page.locator('#autoChatControls')).toBeEnabled();await expect(page.locator('#autoChatEnabled')).not.toBeChecked();
  const remote=page.locator('#autoChatModels label').filter({hasText:'Remote'}).locator('input');
  await expect(remote).toBeDisabled();await page.locator('#autoChatRemote').check();await expect(remote).toBeEnabled();
  await page.locator('#autoChatModels label').filter({hasText:'General'}).locator('input').check();
  await page.locator('#autoChatModels label').filter({hasText:'Coder'}).locator('input').check();
  await page.locator('#autoChatDefault').selectOption('General');await page.locator('#autoChatCoding').selectOption('Coder');
  await page.locator('#autoChatEnabled').check();await page.locator('#saveAutoChat').click();
  await expect(page.locator('#autoChatStatus')).toContainText('Saved. Select Auto');
  await page.locator('#saveAutoChat').click();await expect(page.locator('#autoChatStatus')).toContainText('Settings changed in another tab');
  await expect(page.locator('#autoChatDefault')).toHaveValue('General');await expect(page.locator('#autoChatEnabled')).toBeChecked();
  const saved=calls.filter(call=>call.action==='saveChatRouting');expect(saved[0].settings).toMatchObject({revision:0,enabled:true,default:'General',models:['General','Coder'],routes:{coding:'Coder'},allow_remote:true});expect(saved[1].settings.revision).toBe(1);
});

test('Auto shows a live model switch and retains the route in chat history',async({page})=>{
  const routing={category:'coding',selected:'Coder',selection_reason:'configured coding route',handoff_reason:'outside capability',attempts:[{model:'General',status:'declined',reason:'model requested a capability handoff'},{model:'Coder',status:'answered'}],switched:true,state:'done'};
  let release;const gate=new Promise(resolve=>release=resolve);let polled=false;
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='chatRoutingProgress'){
      polled=true;await route.fulfill({json:{routing:{...routing,state:'running',attempts:[routing.attempts[0],{model:'Coder',status:'running'}]}}});return true;
    }
    if(data.action==='ask'){
      await gate;await route.fulfill({json:{turns:[[data.text,'Final answer']],turn_routes:[routing],route:'Auto · coding · General → Coder',routing}});return true;
    }
  });
  await ready(page);await page.locator('details.settings > summary').click();await page.locator('#model').selectOption('Auto');
  await page.locator('#text').fill('Write a Python function');await page.locator('#send').click();
  await expect(page.locator('#autoProgress')).toContainText('General → Coder');await expect.poll(()=>polled).toBeTruthy();
  await expect(page.locator('#autoProgress')).toContainText('configured coding route');await expect(page.locator('#autoProgress')).toContainText('outside capability');
  release();await expect(page.locator('#feed')).toContainText('Final answer');await expect(page.locator('.routing-note')).toContainText('General → Coder');
  await expect(page.locator('.routing-note')).toContainText('configured coding route');await expect(page.locator('.routing-note')).toContainText('outside capability');
  await expect(page.locator('#routeDetail')).toContainText('Auto · coding · General → Coder');
  const ask=calls.find(call=>call.action==='ask');expect(ask.model).toBe('Auto');expect(ask.routing_id).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
  expect(calls.some(call=>call.action==='chatRoutingProgress'&&call.routing_id===ask.routing_id)).toBe(true);
});

test('Auto disabled errors are actionable and never leave a misleading progress state',async({page})=>{
  await setup(page,async(data,route)=>{
    if(data.action==='ask'){await route.fulfill({status:400,json:{error:'Auto chat is off. Open Conversation settings.'}});return true;}
  });
  await ready(page);await page.locator('details.settings > summary').click();await page.locator('#model').selectOption('Auto');
  await page.locator('#text').fill('hello');await page.locator('#send').click();
  await expect(page.locator('#err')).toContainText('Auto chat is off');await expect(page.locator('#autoProgress')).toBeHidden();await expect(page.locator('#send')).toBeEnabled();
});

test('larger chat models require approval and show RAM and external-storage guidance',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='setupChatModel'){await route.fulfill({json:{job:'model-job'}});return true;}
    if(data.action==='chatModelJob'){await route.fulfill({json:{state:'done',model:'advanced',model_name:'Grove Chat · advanced',message:'Ready'}});return true;}
  });
  await page.route('**/status*',route=>route.fulfill({json:{...status,models:['Local tools','Auto','Grove Chat · advanced']}}));
  await ready(page);await page.locator('details.settings > summary').click();
  await page.getByText('Install a chat model',{exact:true}).click();
  await expect(page.locator('#chatSetupSize option')).toHaveCount(14);
  await expect(page.locator('#chatSetupSize')).toHaveValue('compact');
  await page.locator('#chatSetupSize').selectOption('large');
  await expect(page.locator('#chatSetupAdvice')).toContainText('16–24 GiB available RAM');
  await expect(page.locator('#chatSetupAdvice')).toContainText('24 GiB free');
  await expect(page.getByText('GROVE_OLLAMA_ROOT',{exact:true})).toBeVisible();
  await expect(page.locator('#chatModelSafety')).toContainText('not uncensored');
  await expect(page.locator('#chatModelSafety')).toContainText('Grove’s own controls');
  let dialogText='';page.once('dialog',async dialog=>{dialogText=dialog.message();await dialog.dismiss();});
  await page.locator('#chatSetup').click();expect(dialogText).toContain('14B');expect(dialogText).toContain('24 GiB');
  expect(calls.some(call=>call.action==='setupChatModel')).toBeFalsy();
  await page.locator('#chatSetupSize').selectOption('advanced');
  page.once('dialog',async dialog=>{expect(dialog.message()).toContain('7B');await dialog.accept();});
  await page.locator('#chatSetup').click();
  await expect(page.locator('#chatSetupStatus')).toContainText('Ready',{timeout:18000});
  await expect(page.locator('#model')).toHaveValue('Grove Chat · advanced');
  expect(calls.find(call=>call.action==='setupChatModel').model_size).toBe('advanced');
});

test('Dolphin and Qwen coding variants are opt-in and retain Grove safety guidance',async({page})=>{
  const options=[
    ['dolphin3','Grove Chat · Dolphin 3.0 8B','Dolphin 3.0 8B','8–12 GiB','19','owner-steerable'],
    ['qwen25_abliterate_1_5b','Grove Chat · Qwen2.5 1.5B abliterated','Qwen2.5 1.5B','tight 2 GiB','15','abliterated'],
    ['llama32_abliterate_1b','Grove Chat · Llama 3.2 1B abliterated','Llama 3.2 1B','tight 2 GiB','15','abliterated'],
    ['qwen25_coder_05b','Grove Chat · Qwen2.5-Coder 0.5B abliterated','Qwen2.5-Coder 0.5B','tight 2 GiB','14','abliterated'],
    ['qwen25_coder_1_5b','Grove Chat · Qwen2.5-Coder 1.5B abliterated','Qwen2.5-Coder 1.5B','tight 2 GiB','15','abliterated'],
    ['qwen25_coder_3b','Grove Chat · Qwen2.5-Coder 3B abliterated','Qwen2.5-Coder 3B','tight 2 GiB','16','abliterated'],
    ['qwen25_coder_7b','Grove Chat · Qwen2.5-Coder 7B abliterated','Qwen2.5-Coder 7B','8–12 GiB','19','abliterated'],
    ['qwen25_coder_14b','Grove Chat · Qwen2.5-Coder 14B abliterated','Qwen2.5-Coder 14B','16–24 GiB','24','abliterated'],
    ['qwen3_coder_30b','Grove Chat · Qwen3-Coder 30B abliterated','Qwen3-Coder 30B','24–32 GiB','36','abliterated'],
  ];
  let selected='';
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='setupChatModel'){selected=data.model_size;await route.fulfill({json:{job:'optional-model-'+selected}});return true;}
    if(data.action==='chatModelJob'){await route.fulfill({json:{state:'done',model:selected,message:'Ready'}});return true;}
  });
  await page.route('**/status*',route=>route.fulfill({json:{...status,models:['Local tools','Auto',...options.map(option=>option[1])]}}));
  await ready(page);await page.evaluate(()=>Object.defineProperty(document,'hidden',{configurable:true,get:()=>false}));await page.locator('details.settings > summary').click();
  await page.getByText('Install a chat model',{exact:true}).click();
  expect(calls.some(call=>call.action==='setupChatModel')).toBe(false);
  for(const [key,name,label,ram,disk,safety] of options){
    await page.locator('#chatSetupSize').selectOption(key);
    await expect(page.locator('#chatSetupSize option:checked')).toContainText(label);
    await expect(page.locator('#chatSetupAdvice')).toContainText(ram);
    await expect(page.locator('#chatSetupAdvice')).toContainText(disk+' GiB free');
    await expect(page.locator('#chatModelSafety')).toContainText(safety);
    await expect(page.locator('#chatModelSafety')).toContainText('Grove’s own controls');
    if(key==='qwen3_coder_30b')await expect(page.locator('#chatSetupAdvice')).toContainText('3.3B active');
    if(key!=='dolphin3')await expect(page.locator('#chatModelSafety')).toContainText('not as a guarantee');
    if(key==='dolphin3'){
      let message='';page.once('dialog',async dialog=>{message=dialog.message();await dialog.dismiss();});
      await page.locator('#chatSetup').click();expect(message).toContain('Dolphin 3.0 8B');
      expect(calls.some(call=>call.action==='setupChatModel')).toBe(false);
    }
    page.once('dialog',async dialog=>{expect(dialog.message()).toContain(label);await dialog.accept();});
    await page.locator('#chatSetup').click();
    await expect(page.locator('#chatSetupStatus')).toContainText('Ready',{timeout:18000});
    await expect(page.locator('#model')).toHaveValue(name);
  }
  expect(calls.filter(call=>call.action==='setupChatModel').map(call=>call.model_size)).toEqual(options.map(option=>option[0]));
  await page.locator('#chatSetupSize').selectOption('compact');
  await expect(page.locator('#chatModelSafety')).toContainText('not uncensored');
});

test('general web tools expose search, document reading, browser assertions and research tasks',async({page})=>{
  const note={id:'d'.repeat(24),status:'evidence_collected_not_verified',sources:[{url:'https://example.org/manual.pdf',text:'Document evidence'}]};
  const calls=await setup(page,async(data,route)=>{
    let result;
    if(data.action==='researchSearch')result={status:'search_results_not_verified',results:[{title:'Manual',url:'https://example.org/manual.pdf'}]};
    if(data.action==='researchCollect'){expect(data.sources).toEqual([{kind:'web',url:'https://example.org/manual.pdf'}]);result={note};}
    if(data.action==='researchBrowser'){expect(data.local).toBe(true);expect(data.actions).toEqual([{type:'assert_text',text:'Ready'}]);result={browser:{text:'Ready',steps:[{type:'assert_text',status:'completed'}]}};}
    if(data.action==='researchTask')result={status:'completed_with_advisory_assessment',note,assessment:{verdict:'insufficient_evidence'}};
    if(result){await route.fulfill({json:result});return true;}
  });
  await ready(page);
  await page.locator('#internetPanel > summary').click();
  await page.getByText('Save sources and assess a claim',{exact:true}).click();
  await page.locator('#researchQuery').fill('application API documentation');
  await page.locator('#searchResearch').click();
  await expect(page.locator('#researchEvidence')).toContainText('search_results_not_verified');
  await page.locator('#researchKind').selectOption('web');
  await page.locator('#researchTarget').fill('https://example.org/manual.pdf');
  await page.locator('#researchQuestion').fill('What does the manual establish?');
  await page.locator('#collectResearch').click();
  await expect(page.locator('#researchId')).toHaveValue(note.id);
  await page.locator('#researchTarget').fill('http://127.0.0.1:8080');
  await page.locator('#researchActions').fill('[{"type":"assert_text","text":"Ready"}]');
  await page.locator('#researchLocal').check();
  await page.locator('#browserResearch').click();
  await expect(page.locator('#researchEvidence')).toContainText('assert_text');
  await page.locator('#taskResearch').click();
  await expect(page.locator('#researchEvidence')).toContainText('insufficient_evidence');
  await expect(page.locator('#researchStatus')).toContainText('1 readable source saved');
  expect(calls.some(call=>call.action==='researchTask')).toBe(true);
});

test('worker package download reports server errors instead of a browser download failure',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await page.route('**/cluster/worker.zip',route=>route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({error:'Cluster setup is unavailable in shared preview'})}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#clusterSetupControls')).toBeEnabled();
  await page.locator('#workerManualPackage > summary').click();
  await page.locator('#downloadWorkerPackage').click();
  await expect(page.locator('#workerPackageStatus')).toContainText('Cluster setup is unavailable in shared preview');
});

test('worker package downloads as grove-worker.zip when enabled',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await page.route('**/cluster/worker.zip',route=>route.fulfill({status:200,contentType:'application/zip',body:Buffer.from('PK-w worker archive')}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#clusterSetupControls')).toBeEnabled();
  const download=page.waitForEvent('download');
  await page.locator('#workerManualPackage > summary').click();
  await page.locator('#downloadWorkerPackage').click();
  expect((await download).suggestedFilename()).toBe('grove-worker.zip');
  await expect(page.locator('#workerPackageStatus')).toContainText('Worker package downloaded');
});

test('shared preview disables the worker package link with an explanation',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'disabled',events:[]}}));
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#clusterSetupControls')).toHaveAttribute('disabled','');
  await expect(page.locator('#downloadWorkerPackage')).toHaveAttribute('aria-disabled','true');
  await expect(page.locator('#downloadWorkerPackage')).not.toHaveAttribute('href');
  await expect(page.locator('#workerPackageStatus')).toContainText('unavailable in shared preview');
  await expect(page.locator('#prepareWorkerSetup')).toBeDisabled();
  await expect(page.locator('#workerSetupStatus')).toContainText('unavailable in shared preview');
});

test('shared preview explains why network checks are disabled',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'disabled',events:[]}}));
  await ready(page);await page.locator('#openNetwork').click();
  await expect(page.locator('#networkControls')).toHaveAttribute('disabled','');
  await expect(page.locator('#workerNetworkStatus')).toContainText('unavailable in shared preview');
  await expect(page.locator('#workerScanStatus')).toContainText('unavailable in shared preview');
});

test('local dashboard explains that a LAN scan cannot identify Grove machines',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await ready(page);await page.locator('#openNetwork').click();
  await expect(page.locator('#networkControls')).toBeEnabled();
  await expect(page.locator('#networkPanel')).toContainText('does not identify a Grove machine');
  await expect(page.locator('#workerNetworkStatus')).toContainText('Checks are manual');
});

test('guided worker setup creates a one-line self-extracting setup file from form options',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  let query;
  await page.route('**/cluster/worker-setup.sh*',route=>{
    query=new URL(route.request().url()).searchParams;
    return route.fulfill({status:200,contentType:'application/x-shellscript',body:'#!/bin/sh\necho setup'});
  });
  await ready(page);await page.locator('#openActivity').click();
  await expect(page.locator('#clusterSetupControls')).toBeEnabled();
  await expect(page.locator('#workerRunCard')).toBeHidden();
  await page.locator('#workerSetupId').fill('pi-one');
  await page.locator('#workerSetupHost').fill('pi-one.local');
  await page.locator('#workerSetupPort').fill('8092');
  await page.locator('#workerSetupImage').fill('grove-test:latest');
  await page.locator('#workerSetupBackend').selectOption('native');
  await expect(page.locator('#workerSetupImage')).toBeDisabled();
  await page.locator('#workerSetupModel').fill('tiny 3b');
  await page.locator('#workerSetupStart').uncheck();
  const download=page.waitForEvent('download');
  await page.locator('#prepareWorkerSetup').click();
  expect((await download).suggestedFilename()).toBe('grove-worker-pi-one.sh');
  expect(Object.fromEntries(query)).toEqual({id:'pi-one',host:'pi-one.local',port:'8092',
    backend:'native',model:'tiny 3b',start:'0'});
  await expect(page.locator('#workerRunCard')).toBeVisible();
  await expect(page.locator('#workerRunCommand')).toHaveText('cd ~ && sh grove-worker-pi-one.sh');
  await expect(page.locator('#workerRunCard')).not.toContainText('python3');
  await expect(page.locator('#workerSetupForm')).not.toContainText('python3');
  await expect(page.locator('#workerSetupStatus')).toContainText('Run it on the Pi');
});

test('guided worker setup surfaces validation errors in the form',async({page})=>{
  await setup(page);
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await page.route('**/cluster/worker-setup.sh*',route=>route.fulfill({status:400,contentType:'application/json',
    body:JSON.stringify({error:'Use a worker id of lowercase letters, digits or hyphens, starting with a letter (max 32)'})}));
  await ready(page);await page.locator('#openActivity').click();
  await page.locator('#workerSetupId').fill('Bad_Id');
  await page.locator('#workerSetupHost').fill('pi-one.local');
  await page.locator('#prepareWorkerSetup').click();
  await expect(page.locator('#workerSetupStatus')).toContainText('lowercase letters');
});

test('pasting a private join.json enrolls a worker and clears the secret',async({page})=>{
  const calls=await setup(page,async(data,route)=>{
    if(data.action==='enrollWorker'){await route.fulfill({json:{worker:'pi-one',message:'Worker registered. No job was started.'}});return true;}
  });
  await page.route('**/activity',route=>route.fulfill({json:{state:'not_started',events:[]}}));
  await ready(page);await page.locator('#openActivity').click();
  const enrollment={version:1,id:'pi-one',url:'https://pi-one.local:8091',token:'test-secret-must-not-be-displayed',certificate:'test-certificate',models:['local-model'],test_image_configured:true};
  await page.locator('#workerJoinPastePanel > summary').click();
  await page.locator('#workerJoinText').fill(JSON.stringify(enrollment));
  await expect(page.locator('#workerJoinPreview')).toContainText('pi-one');
  await expect(page.locator('#activityDialog')).not.toContainText(enrollment.token);
  await expect(page.locator('#enrollWorkerButton')).toBeEnabled();
  await page.locator('#enrollWorkerButton').click();
  await expect(page.locator('#workerJoinStatus')).toContainText('No job was started');
  await expect(page.locator('#workerJoinText')).toHaveValue('');
  expect(calls.some(c=>c.action==='enrollWorker'&&c.enrollment===JSON.stringify(enrollment))).toBeTruthy();
});
