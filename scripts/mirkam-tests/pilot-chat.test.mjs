import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
import {inspectPilot,extend} from '../../deploy/check-pilot-chat.mjs';
function setup(t){
  const dir=mkdtempSync(join(tmpdir(),'test-trial-'));
  const s=new Store(dir),m=new Mirkam(s);
  t.after(()=>{s.close();rmSync(dir,{recursive:true});});
  const u=s.create('user','users',{code:'001111',membership:'trial',active:true,trialUntil:Date.now()-5000});
  const env={YEMOT_AUDIO_PILOT_CODE:u.code,YEMOT_MEMBER_MENU_ENABLED:'yes',YEMOT_MEMBER_WORKFLOWS:'yes',YEMOT_LINE_AUDIO_DIR:'/98'};
  s.create('call','voice',{id:'YM01',userId:u.id,branch:'3',phase:'ended'});
  return {s,m,u,env};
}
test('expired test trial prevents creation, explicit extension restores access once',t=>{
  const {s,m,u,env}=setup(t);
  const prior=inspectPilot(s,env);
  assert.equal(prior.eligible,true);
  assert.throws(()=>m.newConversation(u.id,'example'),/הניסיון הסתיימה/);
  assert.throws(()=>extend(s,env,prior,''));
  assert.deepEqual(s.get('user',u.id),u);
  extend(s,env,prior,'TEST24');
  assert.ok(m.newConversation(u.id,'example').id);
  assert.throws(()=>extend(s,env,prior,'TEST24'));
  assert.equal(s.list('payment').length,0);
  assert.equal(s.list('audit').length,1);
});
for(const mode of ['paid','wrong user','changed','no call','already created','error'])test(mode,t=>{
  const {s,u,env}=setup(t);
  const prior=inspectPilot(s,env);
  if(mode==='paid')s.create('payment',u.id,{});
  if(mode==='wrong user')env.YEMOT_AUDIO_PILOT_CODE='000002';
  if(mode==='changed')s.put('user',{...u,active:false});
  if(mode==='no call')s.remove('call','YM01');
  if(mode==='already created')s.put('call',{...s.get('call','YM01'),conversationId:'found'});
  if(mode==='error')s.audit=()=>{throw Error('rollback');};
  assert.throws(()=>extend(s,env,prior,'TEST24'));
  assert.equal(s.get('user',u.id).trialUntil,u.trialUntil);
  assert.equal(s.list('pilot-extension').length,0);
});
