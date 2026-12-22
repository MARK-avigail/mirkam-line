import test from 'node:test';
import assert from 'node:assert/strict';
import {ictRequest,ictTestPilot} from '../../src/mirkam/ictfax.js';
const options={accountId:2,testNumber:'+12025550100'};
const receipt={account:'2',providerId:'3',program:'4',spool:'5'};
const tx={transmission_id:3,program_id:4,account_id:2,direction:'outbound',status:'completed'};
const ok=[{spool_id:5,type:'application',name:'fax_send',data:'success'},{spool_id:5,type:'info',name:'pages',data:1}];
const pilot=(row,results)=>ictTestPilot(async(method,path)=>{
 assert.equal(method,'GET');
 return path.endsWith('/results')?results:row;
},options);
test('one synthetic PDF, one send, never retried by this pilot',async()=>{
 const calls=[],answers=[1,1,4,3,5];
 const p=ictTestPilot(async(...args)=>{calls.push(args);return answers.shift();},options);
 const first=p.sendSample();await assert.rejects(p.sendSample());
 assert.deepEqual(await first,{...receipt,status:'accepted_by_fax_provider'});
 assert.equal(calls[1][2].subarray(0,5).toString(),'%PDF-');
 assert.equal(calls[3][2].phone,options.testNumber);
 assert.equal(calls[3][2].try_allowed,1);
 assert.equal(calls[4][1],'/transmissions/3/send');
 await assert.rejects(p.sendSample());assert.equal(calls.length,5);
});
test('only a matching successful fax with exactly one page confirms sample delivery',async()=>{
 assert.equal((await pilot(tx,ok).status(receipt)).status,'fax_delivered');
 for(const change of [{direction:'inbound'},{account_id:8},{program_id:6},{transmission_id:9},{status:'done'}])
   await assert.rejects(pilot({...tx,...change},ok).status(receipt));
 for(const results of [[],[ok[0]],[ok[0],{...ok[1],data:2}],[...ok,{type:'error',spool_id:5}],[{...ok[0],spool_id:6},ok[1]]])
   await assert.rejects(pilot(tx,results).status(receipt));
 assert.equal((await pilot({...tx,status:'failed'}).status(receipt)).status,'fax_failed');
 assert.equal((await pilot({...tx,status:'pending_retry'}).status(receipt)).status,'accepted_by_fax_provider');
});
test('inbound fixture must match account, direction, result and file signature',async()=>{
 const msg={spool_id:9,type:'message',data:8};
 const rows=[msg,{spool_id:9,type:'application',name:'fax_receive',data:'success'}];
 const sample=(account_id,body)=>ictTestPilot(async(method,path)=>{
  assert.equal(method,'GET');
  if(path==='/transmissions/3')return {...tx,account_id,direction:'inbound'};
  if(path==='/transmissions/3/results')return rows;
  if(path==='/transmissions/3/spools')return [{transmission_id:3,spool_id:9}];
  assert.equal(path,'/documents/8/media');return {mime:'application/pdf',content:Buffer.from(body)};
 },options).readSample(3);
 assert.equal((await sample(2,'%PDF-fixture')).mime,'application/pdf');
 await assert.rejects(sample(2,'bad'));await assert.rejects(sample(7,'%PDF-fixture'));
 await assert.rejects(pilot(tx,rows).readSample(3));
});
test('requires HTTPS and refuses redirects and arbitrary paths',async()=>{
 assert.throws(()=>ictRequest('http://test.invalid','token'));
 const req=ictRequest('https://test.invalid/api','token',async(url,o)=>{
  assert.equal(url,'https://test.invalid/api/documents');assert.equal(o.redirect,'error');return new Response('1');
 });
 assert.equal(await req('POST','/documents',{}),1);
 await assert.rejects(req('GET','/../private'));
});
