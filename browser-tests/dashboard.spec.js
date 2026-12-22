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
  await page.locator('#session').fill('second');await page.locator('#session').dispatchEvent('change');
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
  await setup(page);await ready(page);await page.locator('#openWriting').click();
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
  await page.route('**/status',r=>r.fulfill({json:state}));let requests=0;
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
  await page.route('**/status',r=>r.fulfill({json:{...status,memory_mib:{MemTotal:0,MemAvailable:0}}}));
  await ready(page);
  await expect(page.locator('#ram')).toHaveText('0 / 0 MiB');
  expect(await page.locator('#bar').evaluate(el=>el.value)).toBe(0);
  expect(await page.locator('#charts').textContent()).not.toMatch(/NaN|Infinity/);
  expect(errors).toEqual([]);
});
