// Disposable admission test. No network, credentials, audio or external providers.
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
import {createYemotLine} from '../../src/mirkam/yemot-line.js';

for(const key of Object.keys(process.env))if(!['PATH','HOME','TMPDIR','LANG'].includes(key))delete process.env[key];
const target=20000;
Object.assign(process.env,{YEMOT_MAX_ACTIVE_CALLS:String(target),YEMOT_MEMBER_MENU_ENABLED:'yes',YEMOT_MEMBER_MENU_TOKEN:randomBytes(32).toString('hex')});
const dir=mkdtempSync(join(tmpdir(),'line-load-'));
let store;
try{
  store=new Store(dir,randomBytes(32).toString('base64'));
  const line=createYemotLine(new Mirkam(store),{workflows:false,delivery:false});
  const enter=i=>line.handle('load-'+i,new URLSearchParams(),true);
  assert.equal(line.activity().limit,target);
  const start=performance.now();
  for(let i=0;i<target;i+=100){
    const replies=await Promise.all(Array.from({length:100},(_,j)=>enter(i+j)));
    for(const reply of replies)assert.match(reply,/ML[a-f0-9]{20},no,/);
  }
  const status=line.activity();
  assert.equal(status.active,target);
  assert.equal(status.stages.login,target);
  assert.equal(status.users,0);
  assert.equal(await enter(target),'go_to_folder=hangup');
  await line.handle('load-0',new URLSearchParams({hangup:'yes'}),true);
  assert.match(await enter(target+1),/ML[a-f0-9]{20},no,/);
  assert.equal(line.activity().active,target);
  assert.equal(line.activity().rejected,1);
  console.log(JSON.stringify({loginSessions:target,authenticated:0,rejected:1,slotReused:true,elapsedMs:Math.round(performance.now()-start),peakRSSKiB:process.resourceUsage().maxRSS}));
}finally{store?.close();rmSync(dir,{recursive:true,force:true});}
