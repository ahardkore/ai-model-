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
