const {test,expect}=require('@playwright/test');
const http=require('http');
const {spawn}=require('child_process');
const fs=require('fs');
let server,base,logs='';
test.use({httpCredentials:{username:'grove',password:'integration-only-password'}});
test.beforeAll(async()=>{
  const python=process.env.GROVE_TEST_PYTHON||(fs.existsSync('.venv/bin/python')?'.venv/bin/python':'python3');
  server=spawn(python,['-B','-u','browser-tests/live_server.py'],{stdio:['ignore','pipe','pipe'],env:{...process.env,OPENBLAS_NUM_THREADS:'1'}});
  server.stderr.on('data',chunk=>{logs+=chunk.toString()});
  base=await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{server.kill();reject(Error('Dashboard startup timeout: '+logs))},15000);
    server.stdout.on('data',chunk=>{const match=chunk.toString().match(/READY (http:\/\/[^\s]+)/);if(match){clearTimeout(timer);resolve(match[1])}});
    server.once('exit',code=>{clearTimeout(timer);reject(Error('Dashboard exited '+code+': '+logs))});
    server.once('error',error=>{clearTimeout(timer);reject(error)});
  });
});
test.afterAll(async()=>{
  if(server&&server.exitCode===null){
    const exited=new Promise(resolve=>server.once('exit',resolve));
    server.kill('SIGTERM');
    const timer=setTimeout(()=>server.kill('SIGKILL'),5000);
    await exited;clearTimeout(timer);
  }
});

test('real page and protected scripts load without intercepted requests',async({page})=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto(base);await expect(page.locator('#online')).toContainText('Connected');
  await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#openWriting').click();await expect(page.locator('#writingDialog')).toBeVisible();
  expect(errors).toEqual([]);
});

test('real assets use MIME, compression and ETag revalidation',async({request})=>{
  const response=await request.get(base+'/assets/shared.js',{headers:{'Accept-Encoding':'gzip'}});
  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toContain('javascript');
  expect(response.headers()['content-encoding']).toBe('gzip');
  expect(response.headers()['x-content-type-options']).toBe('nosniff');
  const again=await request.get(base+'/assets/shared.js',{headers:{'If-None-Match':response.headers().etag}});
  expect(again.status()).toBe(304);
  const status=await request.get(base+'/status?details=0');
  expect(status.headers()['cache-control']).toBe('no-store');
  expect((await status.json()).studio.details).toBe(false);
});

test('real API computes locally and stores history in an isolated workspace',async({request})=>{
  const post=payload=>request.post(base+'/api',{headers:{'X-Pi':'1'},data:payload});
  const answer=await post({action:'ask',session:'live-a',model:'Local tools',profile:'Default',text:'/calc 2 + 2'});
  expect(answer.status()).toBe(200);
  expect((await answer.json()).turns.at(-1)[1]).toContain('4');
  const other=await post({action:'history',session:'live-b'});
  expect((await other.json()).turns).toEqual([]);
});

test('real reasoning catalog is available without a model',async({request})=>{
  const post=text=>request.post(base+'/api',{headers:{'X-Pi':'1'},data:{action:'ask',session:'live-reasoning',model:'Local tools',profile:'Default',text}});
  const full=await post('/coach skills');expect(full.status()).toBe(200);
  const catalog=(await full.json()).turns.at(-1)[1];expect(catalog.split('\n')).toHaveLength(301);expect(catalog).toContain('Conditional probability');expect(catalog).toContain('Graph reachability');
  const topic=await post('/reason skills conditional probability');expect(topic.status()).toBe(200);
  const result=await topic.json();expect(result.route).toContain('Reasoning skills');expect(result.turns.at(-1)[1]).toContain('Conditional probability');expect(result.turns.at(-1)[1].split('\n')).toHaveLength(4);
  const second=await post('/coach skills set 2');expect(second.status()).toBe(200);
  const applied=(await second.json()).turns.at(-1)[1];expect(applied.split('\n')).toHaveLength(101);expect(applied).toContain('Control groups');expect(applied).not.toContain('Question intent');
  const third=await post('/coach skills set 3');expect(third.status()).toBe(200);
  const decisions=(await third.json()).turns.at(-1)[1];expect(decisions.split('\n')).toHaveLength(101);expect(decisions).toContain('Fermi estimation');expect(decisions).not.toContain('Question intent');
});

test('real validation and origin controls reject requests',async({request})=>{
  const invalid=await request.post(base+'/api',{headers:{'X-Pi':'1'},data:{action:'unknown',session:'a'}});
  expect(invalid.status()).toBe(400);expect((await invalid.json()).code).toBe('invalid_request');
  const crossOrigin=await request.post(base+'/api',{headers:{'X-Pi':'1',Origin:'https://untrusted.invalid'},data:{action:'history',session:'a'}});
  expect(crossOrigin.status()).toBe(403);
});

test('unauthenticated page and lazy assets remain protected',async()=>{
  for(const path of ['/','/assets/coding.js','/status?details=0']){
    const code=await new Promise((resolve,reject)=>{
      const request=http.get(base+path,response=>{response.resume();resolve(response.statusCode)});
      request.on('error',reject);request.setTimeout(5000,()=>request.destroy(Error('Timeout')));
    });
    expect(code).toBe(401);
  }
});

test('startup stays inside generous readiness and transfer budgets', async ({page})=>{
  await page.goto(base);
  await expect(page.locator('#online')).toContainText('Connected');
  await expect(page.locator('#send')).toBeEnabled();
  const metrics=await page.evaluate(()=>({
    ready:performance.now(),
    resources:performance.getEntriesByType('resource').filter(entry=>['script','link'].includes(entry.initiatorType)).map(entry=>({url:entry.name,size:entry.encodedBodySize}))
  }));
  expect(metrics.ready).toBeLessThan(15000);
  expect(metrics.resources.length).toBeLessThanOrEqual(11);
  expect(metrics.resources.reduce((sum,entry)=>sum+entry.size,0)).toBeLessThan(150*1024);
  expect(metrics.resources.some(entry=>/\/(coding|writing|writing_recovery)\.js/.test(entry.url))).toBeFalsy();
  await expect(page.locator('#dims input')).toHaveCount(0);
  expect(await page.evaluate(()=>document.getElementById('writingDialog'))).toBeNull();
});

test('versioned assets are private immutable snapshots behind authentication',async({request})=>{
  const html=await (await request.get(base)).text();
  const url=html.match(/src="(\/assets\/shared\.js\?v=[a-f0-9]+)"/)[1];
  const asset=await request.get(base+url);
  expect(asset.status()).toBe(200);
  expect(asset.headers()['cache-control']).toBe('private, max-age=31536000, immutable');
  const code=await new Promise((resolve,reject)=>http.get(base+url,response=>{response.resume();resolve(response.statusCode)}).on('error',reject));
  expect(code).toBe(401);
});

test('reliability tools work through the real API and keep workspace records isolated',async({request})=>{
  const post=async(text,session='coach-owner')=>{
    const response=await request.post(base+'/api',{headers:{'X-Pi':'1'},data:{action:'ask',session,model:'Local tools',profile:'Default',text}});
    expect(response.status()).toBe(200);
    return (await response.json()).turns.at(-1)[1];
  };
  expect(await post('convert 25 cm to m')).toBe('0.25 m');
  expect(await post('/science uncertainty add 1 +/- 0 m, 2 +/- 0 m')).toContain('3 +/- 0 meter');
  expect(await post('/science fit 0 s:1 m, 1 s:3 m, 2 s:5 m')).toContain('Slope = 2 meter / second');
  expect(await post('/science electronics led 5 V, 2 V, 10 mA')).toContain('E12 nominal resistance (rounded up) = 330 ohm');
  expect(await post('/science electronics linearreg 12 V, 5 V, 200 mA')).toContain('dissipation estimate = 1.4 W');
  expect(await post('/science electronics bands yellow violet red gold')).toContain('Nominal resistance = 4700 ohm');
  expect(await post('/science electronics battery 10 Wh, 2 W, 85 %')).toContain('Idealized runtime = 4.25 h');
  expect(await post('/science programming inspect return 1')).toContain('context/syntax error');
  expect(await post('/coach memory set '+JSON.stringify({id:'units',text:'Use metric',approved:true,days:30}))).toContain('Saved');
  expect(await post('/coach memory list')).toContain('Use metric');
  expect(await post('/coach memory list','coach-other')).toBe('No records.');
  expect(await post('/coach verify '+JSON.stringify({question:'calculate 2+2',answer:'5'}))).toContain('Exact answer match: False');
});

test('real Electronics catalog opens on demand and computes a loaded divider',async({page,request})=>{
  const catalog=await request.get(base+'/stem');
  expect(catalog.headers()['cache-control']).toBe('no-store');
  expect(Object.keys((await catalog.json()).electronics)).toHaveLength(13);
  await page.goto(base);
  await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#quickMath').click();
  await expect(page.locator('#stemRun')).toBeEnabled();
  await page.locator('#stemMode').selectOption('electronics');
  await page.locator('#stemOp').selectOption('loadeddivider');
  await expect(page.locator('#stemFields input')).toHaveCount(4);
  await page.locator('#stemRun').click();
  await expect(page.locator('#feed')).toContainText('Loaded output = 1.666666667 V');
  await expect(page.locator('#feed')).toContainText('not a regulated supply');
});

test('all four new subjects are discoverable and use the real science API',async({page,request})=>{
  const response=await request.get(base+'/stem');
  const data=await response.json();
  expect(Object.keys(data.subjects).sort()).toEqual(['biology','chemistry','mechanical','programming']);
  await page.goto(base);await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#quickMath').click();await expect(page.locator('#stemRun')).toBeEnabled();
  for(const [mode,operation,expected] of [
    ['mechanical','torque','Torque magnitude = 5 N*m'],
    ['chemistry','masspercent','Mass percentage = 5 %'],
    ['biology','dna','Reverse complement'],
    ['programming','inspect','code was NOT executed']
  ]){
    await page.locator('#stemMode').selectOption(mode);
    await page.locator('#stemOp').selectOption(operation);
    await page.locator('#stemRun').click();
    await expect(page.locator('#feed')).toContainText(expected);
    await expect(page.locator('#send')).toBeEnabled();
  }
});

test('invalid electronics units explain the failure without clearing dashboard inputs',async({page})=>{
  await page.goto(base);await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#quickMath').click();await expect(page.locator('#stemRun')).toBeEnabled();
  await page.locator('#stemMode').selectOption('electronics');
  await page.locator('#stemOp').selectOption('led');
  const inputs=page.locator('#stemFields input');
  await inputs.nth(0).fill('5 A');
  await page.locator('#stemRun').click();
  await expect(page.locator('#feed')).toContainText('[incompatible units]');
  await expect(inputs.nth(0)).toHaveValue('5 A');
  await expect(inputs.nth(1)).toHaveValue('2 V');
  await inputs.nth(0).fill('5 V');
  await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#stemRun').click();
  await expect(page.locator('#feed')).toContainText('E12 nominal resistance');
});

test('shared preview disables the worker package link instead of offering a failing download',async({request,page})=>{
  const response=await request.get(base+'/cluster/worker.zip');
  expect(response.status()).toBe(403);
  expect((await response.json()).error).toContain('shared preview');
  await page.goto(base);await expect(page.locator('#online')).toContainText('Connected');
  await page.locator('#openActivity').click();
  await expect(page.locator('#downloadWorkerPackage')).toHaveAttribute('aria-disabled','true');
  await expect(page.locator('#downloadWorkerPackage')).not.toHaveAttribute('href');
  await expect(page.locator('#workerPackageStatus')).toContainText('unavailable in shared preview');
});

test('shared preview rejects network checks with an explicit reason',async({request})=>{
  for(const action of ['checkWorkers','scanWorkers']){
    const response=await request.post(base+'/api',{headers:{'X-Pi':'1'},data:{action,session:'preview-network',cidr:'127.0.0.1/32',port:8091}});
    expect(response.status()).toBe(400);
    expect((await response.json()).error).toContain('Network checks are unavailable in shared preview');
  }
});

test('shared preview blocks the guided worker setup file',async({request})=>{
  const response=await request.get(base+'/cluster/worker-setup.sh?id=pi-one&host=pi-one.local');
  expect(response.status()).toBe(403);
  expect((await response.json()).error).toContain('shared preview');
});
