import {Store,allocation} from './allocation-lab.mjs';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
// Offline only. Synthetic events, no provider or payments.
function check(v,msg='failed'){if(!v)throw Error(msg)}
function rejects(fn,reason){
 try{fn()}catch(e){if(!reason||reason===e.message)return;throw e}
 throw Error('expected rejection')
}
function workflow(db,api){
 function accept(token,event,fail=false){
  return db.atomic(()=>{
   const owner=api.permit(token,'standard');
   const {id,member,kind,ref}=event;
   check(owner===member,'foreign');
   check(/^evt-[0-9]+$/.test(id)&&/^ref-[0-9]+$/.test(ref),'format');
   check(['call','fax-in','fax-out'].includes(kind),'kind');
   const key=kind+'-'+ref;
   const payload=kind==='call'?[event.start,event.end,event.notice,event.channels]:[event.pages,event.status];
   if(kind==='call')check(Number.isSafeInteger(event.start)&&Number.isSafeInteger(event.end)&&event.end>event.start&&event.notice===true&&event.channels===2,'audio');
   else check(Number.isSafeInteger(event.pages)&&event.pages>0&&event.status==='completed','fax');
   const value=JSON.stringify([key,...payload]);
   const prev=db.get('lab-event',id), item=db.get('lab-result',key);
   for(const row of [prev,item])if(row)check(row.owner===owner&&row.value===value,'conflict');
   if(prev){check(item,'missing result');return 'duplicate'}
   db.create('lab-event',owner,{id,value});
   if(item)return 'duplicate';
   db.create('lab-result',owner,{id:key,value});
   if(kind==='call'){
    db.create('lab-call',owner,{id:key,recorded:true,start:event.start,end:event.end});
    db.create('lab-record',owner,{id:key,channels:event.channels});
   }
   if(fail)throw Error('interrupted');
   db.audit(owner,'lab.'+kind,key);
   return 'created'
  })
 }
 return accept
}
const decision={identityChecked:true,currentPrisoner:true,eligible:true,category:'ordinary'};
const entry=i=>({name:'fixture',identity:String(i).padStart(9,'0'),username:'demo'+i,prison:'fixture',prisonerNumber:String(i)});
const call=(a,i)=>({id:'evt-'+i,ref:'ref-'+i,kind:'call',member:a.id,start:100,end:130,notice:true,channels:2});
const fax=(a,i,dir)=>({id:'evt-'+i,ref:'ref-'+i,kind:dir,member:a.id,status:'completed',pages:10});

function exercise(open,log){
 let db=open(), api=allocation(db), accept=workflow(db,api);
 const users=[],receipts=new Map();
 let sends=0;
 function reopen(){db=open(db);api=allocation(db);accept=workflow(db,api)}
 function submit(u,i){
  const id='job-'+i;
  const reserved=db.atomic(()=>{
   const owner=api.permit(u.token,'standard');
   check(u.id===owner,'foreign');
   const prior=db.get('lab-outbox',id);
   if(prior){check(prior.owner===owner,'foreign');return false}
   db.create('lab-outbox',owner,{id,state:'unknown',ref:'ref-'+(3*i+2)});
   return true;
  });
  if(!reserved)return 'held';
  // Provider double accepts the fax, then the transport loses the reply.
  sends++;
  receipts.set(id,fax(u,3*i+2,'fax-out'));
  throw Error('simulated_disconnect');
 }
 function reconcile(u,i,receipt){
  return db.atomic(()=>{
   const job=db.get('lab-outbox','job-'+i);
   check(job.owner===u.id&&job.ref===receipt.ref&&receipt.kind==='fax-out','wrong_job');
   check(receipt.pages===10,'short_fax');
   const result=accept(u.token,receipt);
   if(job.state!=='verified')db.put('lab-outbox',{...job,state:'verified'});
   return result;
  })
 }
 api.importPool(Array.from({length:1000},(_,i)=>'lab-'+String(i+1).padStart(4,'0')));
 for(const n of [10,100,1000]){
  const start=users.length;
  for(let i=start;i<n;i++){
   const u=api.enroll('owner',entry(i+1),decision);
   api.update('owner',u.id,'verify');
   u.token=api.login(u.line,u.code,u.pin);
   users.push(u);
   check(accept(u.token,call(u,3*i))==='created');
   check(accept(u.token,fax(u,3*i+1,'fax-in'))==='created');
   rejects(()=>submit(u,i),'simulated_disconnect');
   if((i+1)%100===0)log('LOCAL_PROGRESS',i+1);
  }
  reopen();
  for(let i=start;i<n;i++){
   const u=users[i],receipt=receipts.get('job-'+i);
   check(db.get('lab-outbox','job-'+i).state==='unknown');
   check(!db.get('lab-result','fax-out-'+receipt.ref));
   check(submit(u,i)==='held');
   rejects(()=>reconcile(u,i,{...receipt,pages:9}),'short_fax');
   rejects(()=>reconcile(u,i,{...receipt,status:'queued'}),'fax');
   rejects(()=>reconcile(users[(i+1)%n],i,receipt),'wrong_job');
   check(reconcile(u,i,receipt)==='created');
   check(reconcile(u,i,receipt)==='duplicate');
  }
  reopen();
  check(sends===n&&db.list('lab-outbox').length===n);
  check(db.list('lab-call').length===n&&db.list('lab-record').length===n&&db.list('lab-result').length===3*n);
  for(let i=0;i<n;i++){
   const u=users[i];
   check(db.get('lab-line',u.line).owner===u.id);
   check(db.get('lab-outbox','job-'+i).state==='verified'&&submit(u,i)==='held');
   const history=api.history(u.token);
   check(history.length===1&&history[0].recorded&&history[0].id==='call-ref-'+(3*i));
   check(db.get('lab-record',history[0].id).owner===u.id);
   check(db.get('lab-result','fax-in-ref-'+(3*i+1)).owner===u.id);
   check(db.get('lab-result','fax-out-ref-'+(3*i+2)).owner===u.id);
  }
  check(sends===n);
  log('SIMULATED_MEMBERS',n,'MOCK_SENDS',sends,'DUPLICATES',sends-n);
 }
 // A separate case: the provider never returns a verifiable receipt.
 const index=users.length, u=users[0];
 rejects(()=>submit(u,index),'simulated_disconnect');
 receipts.delete('job-'+index);
 reopen();
 check(submit(u,index)==='held');
 rejects(()=>submit(users[1],index),'foreign');
 check(db.get('lab-outbox','job-'+index).state==='unknown');
 check(!db.get('lab-result','fax-out-ref-'+(3*index+2)));
 check(sends===index+1);
 log('UNCONFIRMED_HELD_NO_RESEND');
 return db;
}

const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mirkam-scale-'));
let current;
try{
 exercise(old=>{
  old?.close();
  current=new Store(dir);
  check(current.db.prepare('PRAGMA integrity_check').get().integrity_check==='ok');
  return current;
 },console.log);
 console.log('SQLITE_SCALE_OK LAB_ONLY');
}finally{current?.close();fs.rmSync(dir,{recursive:true,force:true})}
