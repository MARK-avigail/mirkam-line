import test from 'node:test';
import assert from 'node:assert/strict';
import {writeFile,mkdir,mkdtemp,rm,readFile,stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {check,prepare} from '../check-yemot-public.mjs';
import {yemotIncoming} from '../../src/mirkam/yemot.js';
import {createPilot} from '../../src/mirkam/yemot-pilot.js';
import {Readable} from 'node:stream';

const env={YEMOT_BRIDGE_TOKEN:'a'.repeat(64),YEMOT_PILOT_TOKEN:'b'.repeat(64),YEMOT_PILOT_USER_ID:'dummy'};
Object.assign(process.env,env);
const pilot=createPilot({});
async function request(url,options){
  assert.equal(options.redirect,'error');
  assert.equal(options.method,'POST');
  assert.equal(new URL(url).origin,'https://mirkam-line.159-195-86-97.sslip.io');
  const req=Readable.from([Buffer.from(options.body.toString())]);
  req.method='POST';req.headers={'content-type':'application/x-www-form-urlencoded'};
  let result;
  const res={writeHead(status,headers){this.fields={status,headers};},end(data){result=new Response(data,this.fields);}};
  await yemotIncoming(req,res,url.endsWith('pilot')?pilot:undefined);
  return result;
}
async function output(t){
  const root=await mkdtemp(join(tmpdir(),'ml-config-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  return join(root,'private');
}
for(const route of ['incoming','pilot']){
  test(route+' creates private file only after matching HTTP responses',async t=>{
    const dir=await output(t);
    await prepare(route,dir,env,request);
    const file=join(dir,'ext.ini');
    const data=await readFile(file,'utf8');
    assert.ok(data.includes('/api/yemot/'+route+'\napi_url_post=yes\n'));
    assert.ok(data.endsWith('BridgeToken='+env[route==='pilot'?'YEMOT_PILOT_TOKEN':'YEMOT_BRIDGE_TOKEN']+'\n'));
    if(process.platform!=='win32')assert.equal((await stat(file)).mode&0o777,0o600);
    await assert.rejects(prepare(route,dir,env,request),{code:'EEXIST'});
    assert.equal(await readFile(file,'utf8'),data);
  });
  test(route+' refuses old JSON server and leaves no output',async t=>{
    const dir=await output(t);
    await assert.rejects(prepare(route,dir,env,async()=>Response.json({ok:false},{status:400})),/format/);
    await assert.rejects(stat(dir),{code:'ENOENT'});
  });
}
test('private keys must be distinct',async t=>{
  await assert.rejects(prepare('pilot',await output(t),{...env,YEMOT_PILOT_TOKEN:env.YEMOT_BRIDGE_TOKEN},request),/shared/);
});
test('no secret needed for access-only check',async()=>{
  assert.match(await check('pilot',null,request),/access check only/);
});
test('reject masked route and wrong token',async()=>{
  await assert.rejects(check('../other',null,request),/unknown/);
  await assert.rejects(check('incoming','d'.repeat(64),request),/authenticated/);
});

test('no credentials written under a git working tree',async t=>{
  const dir=await output(t);
  await mkdir(join(dir,'.git'),{recursive:true});
  await writeFile(join(dir,'.git','HEAD'),'ref: refs/heads/main');
  await assert.rejects(prepare('incoming',join(dir,'private'),env,request),/repository/);
});
