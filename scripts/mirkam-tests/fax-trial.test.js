import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {Store} from '../../src/mirkam/store.js';
import {faxTrial} from '../../src/mirkam/fax-trial.js';
import {createFaxInbox} from '../../src/mirkam/fax-inbox.js';

const env={ICTFAX_TRIAL_ENABLED:'yes',ICTFAX_TRIAL_ID:'sample01',ICTFAX_TRIAL_NUMBER:'+12025550100',ICTFAX_ACCOUNT_ID:'2',ICTFAX_API_URL:'https://test.invalid/api',ICTFAX_API_TOKEN:'private-token'};
const approve={number:env.ICTFAX_TRIAL_NUMBER,confirmed:true,trial:env.ICTFAX_TRIAL_ID};
const validate=()=>{};
function fixture(t){
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'trial-'));
 const service={store:new Store(dir)};
 t.after(()=>{service.store.close();fs.rmSync(dir,{recursive:true,force:true});});
 const calls=[];
 const tx={transmission_id:3,account_id:2,program_id:4,direction:'outbound',status:'completed'};
 const replies={'/documents':1,'/documents/1/media':1,'/programs/sendfax':4,'/transmissions':3,'/transmissions/3/send':5,
  '/transmissions/3':tx,'/transmissions/3/spools':[{transmission_id:3,spool_id:5}],
  '/transmissions/3/results':[{spool_id:5,type:'application',name:'fax_send',data:'success'},{spool_id:5,type:'info',name:'pages',data:1}]};
 const transport=async(url,options)=>{
  const route=url.split('/api')[1];calls.push([options.method,route]);
  assert.equal(options.headers.Authorization,'Bearer private-token');
  if(route==='/documents/7/media')return new Response('%PDF-sample',{headers:{'Content-Type':'application/pdf'}});
  if(!Object.hasOwn(replies,route))throw Error('timeout');
  return Response.json(replies[route]);
 };
 const trial=()=>faxTrial(service,env,transport);
 return {trial,calls,replies,service,restart(){service.store.close();service.store=new Store(dir);}};
}
test('no default transport, no court test number, no unconfirmed fax',async t=>{
 const {service,trial,calls}=fixture(t);
 assert.equal(faxTrial(service,{}),null);
 for(const n of ['0747937807','+972747937807'])assert.throws(()=>faxTrial(service,{...env,ICTFAX_TRIAL_NUMBER:n}));
 for(const data of [{},{...approve,number:'wrong'},{...approve,trial:'stale'}])await assert.rejects(trial().send(data,'owner',validate));
 assert.equal(calls.length,0);
});
test('one submission under contention, receipt survives restart and no further network activity after final delivery',async t=>{
 const {trial,calls,restart}=fixture(t);
 const send=()=>trial().send(approve,'owner',validate);
 const first=send();await assert.rejects(send());await first;
 restart();await assert.rejects(send());assert.equal(calls.filter(([,r])=>r.endsWith('/send')).length,1);
 assert.equal((await trial().refresh(validate)).status,'fax_delivered');
 const count=calls.length;await trial().refresh(validate);assert.equal(calls.length,count);
});
test('disconnect after dispatch persists ID, uses read-only reconciliation and refuses ambiguous attempts',async t=>{
 const {trial,calls,replies,restart}=fixture(t);
 delete replies['/transmissions/3/send'];
 await assert.rejects(trial().send(approve,'owner',validate));
 restart();const snapshot=trial().view();
 assert.equal(snapshot.status,'delivery_unknown');assert.equal(snapshot.providerId,'3');
 const count=calls.length;
 const attempts=replies['/transmissions/3/spools'];attempts.push({transmission_id:3,spool_id:6});
 await assert.rejects(trial().refresh(validate));attempts.pop();
 assert.equal((await trial().refresh(validate)).pages,1);
 assert.ok(calls.slice(count).every(([method])=>method==='GET'));
});
test('revoked owner permission before dispatch prevents sending',async t=>{
 const {trial,calls}=fixture(t);
 await assert.rejects(trial().send(approve,'owner',()=>{throw Error();}));
 assert.equal(trial().view().status,'not_sent');assert.ok(!calls.some(([,p])=>p.endsWith('/send')));
});
test('verified incoming test is archived once and remains unassigned',async t=>{
 const {trial,service,replies,restart}=fixture(t);
 replies['/transmissions/3'].direction='inbound';
 replies['/transmissions/3/results']=[{spool_id:5,type:'application',name:'fax_receive',data:'success'},{spool_id:5,type:'message',data:7}];
 await trial().receive('3',validate);restart();await trial().receive('3',validate);
 const archive=createFaxInbox(service);
 const {items}=archive.status();assert.equal(items.length,1);assert.equal(items[0].userId,null);
 assert.equal(archive.file(items[0].id).content.toString(),'%PDF-sample');archive.close();
});
test('account probe only reads the configured account and returns no details',async t=>{
 const {trial,calls,replies}=fixture(t);
 replies['/accounts/2']={account_id:3};
 await assert.rejects(trial().checkAccount());
 replies['/accounts/2']={account_id:2,private:'secret'};
 assert.equal(await trial().checkAccount(),undefined);
 assert.deepEqual(calls,[['GET','/accounts/2'],['GET','/accounts/2']]);
 assert.equal(trial().view().status,'ready');
});
