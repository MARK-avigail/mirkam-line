import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { once } from 'node:events';
import { Store } from '../../src/mirkam/store.js';
import { Mirkam } from '../../src/mirkam/service.js';
import { createMirkamServer } from '../../src/mirkam/http.js';

test('Yemot release check uses the real HTTP routes and preserves the trial bridge', async t => {
  const trial = 'a'.repeat(64), yemot = 'b'.repeat(64);
  process.env.VOICE_ELEMENTS_BRIDGE_TOKEN = trial;
  process.env.YEMOT_BRIDGE_TOKEN = yemot;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mirkam-yemot-release-'));
  const store = new Store(dir);
  const server = createMirkamServer(new Mirkam(store));
  t.after(async () => {
    await new Promise(resolve => server.close(resolve));
    store.close();
    fs.rmSync(dir, { recursive: true, force: true });
    delete process.env.VOICE_ELEMENTS_BRIDGE_TOKEN;
    delete process.env.YEMOT_BRIDGE_TOKEN;
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const port = String(server.address().port);
  async function check(token) {
    const p = spawn(process.execPath, ['scripts/check-yemot-release.mjs'], {
      env: { ...process.env, PORT: port, YEMOT_BRIDGE_TOKEN: token },
      stdio: ['ignore', 'pipe', 'pipe']
    });
    let output = '';
    for (const stream of [p.stdout, p.stderr]) stream.on('data', chunk => { output += chunk; });
    const [code] = await once(p, 'close');
    assert.ok(!output.includes(trial) && !output.includes(yemot) && !output.includes(token));
    return { code, output };
  }
  const ok = await check(yemot);
  assert.equal(ok.code, 0, ok.output);
  assert.match(ok.output, /YEMOT_RELEASE_HTTP_OK/);
  const failed = await check('c'.repeat(64));
  assert.equal(failed.code, 1, failed.output);
  assert.match(failed.output, /YEMOT_RELEASE_HTTP_FAILED/);
  const signedRoute = await fetch('http://127.0.0.1:' + port + '/voice/step', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + yemot },
    body: new URLSearchParams({ CallSid: 'CA' + '1'.repeat(32) })
  });
  assert.equal(signedRoute.status, 403);
  assert.equal(store.list('call').length, 0);
});

test('isolated Yemot pilot signs in, counts own listed documents and revokes access',async t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ml-pilot-'));
  const store=new Store(dir), service=new Mirkam(store), server=createMirkamServer(service);
  const register=identity=>service.identity.register({name:'בדיקה',identity,prison:'בדיקה',prisonerNumber:'123'},'owner');
  const u=register('123456789'), other=register('223456789');
  const key='c'.repeat(64);
  t.after(async()=>{
    await new Promise(resolve=>server.close(resolve));
    store.close(); fs.rmSync(dir,{recursive:true,force:true});
    for(const k of ['YEMOT_PILOT_TOKEN','YEMOT_PILOT_USER_ID','YEMOT_BRIDGE_TOKEN'])delete process.env[k];
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  const post=async(fields={},status=200)=>{
    const res=await fetch('http://127.0.0.1:'+server.address().port+'/api/yemot/pilot',{
      method:'POST', body:new URLSearchParams({BridgeToken:key,ApiCallId:'one',...fields})});
    assert.equal(res.status,status);
    assert.match(res.headers.get('content-type'),/^text\/plain/);
    return res.text();
  };
  const field=out=>out.match(/=(ML[a-f0-9]+),/)[1];
  await post({},503);
  process.env.YEMOT_BRIDGE_TOKEN='b'.repeat(64);
  process.env.YEMOT_PILOT_USER_ID=u.user.id;
  process.env.YEMOT_PILOT_TOKEN=key;
  await post({BridgeToken:process.env.YEMOT_BRIDGE_TOKEN},403);
  const code=field(await post());
  const pin=field(await post({[code]:u.user.code}));
  const input={[code]:u.user.code,[pin]:u.pin};
  const result=await post(input);
  assert.match(result,/הכניסה הצליחה/);
  assert.equal(await post(input),result);
  assert.equal(store.list('token').length,1);
  for(const owner of [u.user.id,other.user.id])store.create('draft',owner,{stage:'court'});
  store.create('draft',u.user.id,{stage:'archived'});
  assert.match(await post({...input,[field(result)]:'1'}),/הוא 1$/);
  assert.equal(store.list('token').length,0);
  assert.doesNotMatch(await post(input),/הכניסה הצליחה/);
  const wrong=field(await post({[field(await post())]:other.user.code}));
  assert.match(await post({[wrong]:other.pin}),/לא התאימו/);
  await post({hangup:'yes'});
  const pass=field(await post({[field(await post())]:u.user.code}));
  await post({[pass]:u.pin});
  assert.equal(store.list('token').length,1);
  await post({hangup:'yes'});
  assert.equal(store.list('token').length,0);
});
