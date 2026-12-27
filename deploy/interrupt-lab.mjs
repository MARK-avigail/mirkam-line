// Run in a temporary local Node 22.13+ workspace. Only the disposable child terminates itself.
import {Store,allocation} from './allocation-lab.mjs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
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
function first(db){
 const m=allocation(db), accept=workflow(db,m);
 m.importPool(['lab-0001','lab-0002','lab-0003']);
 const users=[1,2].map(i=>{
  const u=m.enroll('owner',entry(i),decision);m.update('owner',u.id,'verify');
  u.token=m.login(u.line,u.code,u.pin);return u
 });
 const [a,b]=users;
 check(accept(a.token,call(a,1))==='created');
 check(accept(b.token,fax(b,2,'fax-in'))==='created');
 rejects(()=>accept(b.token,call(b,3),true),'interrupted');
 rejects(()=>accept(b.token,fax(b,4,'fax-out'),true),'interrupted');
 check(m.providerBlock({kind:'blocked',member:a.id,line:a.line})==='blocked');
 return users
}
function second(db,[a,b]){
 const m=allocation(db), accept=workflow(db,m);
 check(db.get('lab-line',a.line).owner===a.id&&db.get('lab-line',b.line).owner===b.id);
 rejects(()=>m.login(a.line,a.code,a.pin));
 rejects(()=>m.permit(a.token,'standard'));
 check(m.providerBlock({kind:'blocked',member:a.id,line:a.line})==='duplicate');
 rejects(()=>m.importPool([a.line]),'RESERVED');
 const t=m.login(b.line,b.code,b.pin);
 check(accept(t,fax(b,2,'fax-in'))==='duplicate');
 for(const key of ['lab-call','lab-record','lab-result'])check(!db.get(key,'call-ref-3'));
 check(!db.get('lab-event','evt-3')&&!db.get('lab-event','evt-4')&&!db.get('lab-result','fax-out-ref-4'));
 for(const event of [call(b,3),fax(b,4,'fax-out')]){
  check(accept(t,event)==='created');check(accept(t,event)==='duplicate');
  check(accept(t,{...event,id:event.id+'0'})==='duplicate');
 }
 rejects(()=>accept(t,{...call(b,3),end:999}),'conflict');
 rejects(()=>accept(t,{...fax(b,4,'fax-out'),pages:1}),'conflict');
 rejects(()=>accept(t,call(a,1)),'foreign');
 rejects(()=>accept(t,call(b,1)),'conflict');
 rejects(()=>accept(t,{...call(b,5),notice:false}),'audio');
 rejects(()=>accept(t,{...fax(b,6,'fax-in'),status:'queued'}),'fax');
 check(db.list('lab-call',b.id).length===1&&db.list('lab-record',b.id).length===1);
 check(db.list('lab-result',b.id).length===3);
 rejects(()=>m.enroll('owner',entry(2),decision));
 check(m.enroll('owner',entry(3),decision).line==='lab-0003');
}
function interruptAt(db,method,phase,cut,fn){
 const real=db[method].bind(db);
 let writes=0;
 db[method]=(...args)=>{
  const result=real(...args);
  if(++writes===phase)cut();
  return result;
 };
 try{return fn()}finally{db[method]=real}
}
function interruptedEnrollment(db,cut){
 const m=allocation(db);
 interruptAt(db,'remove',1,cut,()=>m.enroll('owner',entry(1),decision));
}
function inspectEnrollment(db){
 for(const k of ['user','lab-line','lab-name','profile'])check(db.list(k).length===0,'partial enrollment');
 check(db.get('lab-free','lab-0001'),'lost line');
 const m=allocation(db);
 const a=m.enroll('owner',entry(1),decision);
 check(a.line==='lab-0001','wrong assignment');
 m.update('owner',a.id,'verify');
 return m.login(a.line,a.code,a.pin);
}
function interruptedCall(db,t,cut){
 const m=allocation(db);
 const u=m.permit(t,'standard');
 interruptAt(db,'create',3,cut,()=>workflow(db,m)(t,call({id:u},1)));
}
function inspectCall(db,t){
 for(const k of ['lab-event','lab-result','lab-record','lab-call'])check(db.list(k).length===0,'partial call');
 const m=allocation(db),a={id:m.permit(t,'standard')};
 check(workflow(db,m)(t,call(a,1))==='created');
}
function inspectCommitted(db,t){
 const m=allocation(db),a={id:m.permit(t,'standard')};
 check(workflow(db,m)(t,call(a,1))==='duplicate');
 for(const k of ['lab-event','lab-result','lab-record','lab-call'])check(db.list(k).length===1,'duplicate');
}

const self=fileURLToPath(import.meta.url);
if(process.argv[2]==='--fixture-child'){
 const {dir,step,t}=JSON.parse(fs.readFileSync(0,'utf8'));
 check(path.dirname(dir)===path.resolve(os.tmpdir())&&path.basename(dir).startsWith('mirkam-interrupt-'));
 check(fs.readFileSync(path.join(dir,'fixture'),'utf8')==='synthetic');
 const db=new Store(dir);
 const cut=()=>process.kill(process.pid,'SIGKILL');
 if(step===1)interruptedEnrollment(db,cut);
 if(step===2)interruptedCall(db,t,cut);
 if(step===3){inspectCall(db,t);cut()}
 throw Error('interruption point not reached');
}else{
 const dir=fs.mkdtempSync(path.join(path.resolve(os.tmpdir()),'mirkam-interrupt-'));
 let db;
 function restart(step,t){
  db.close();
  const child=spawnSync(process.execPath,[self,'--fixture-child'],{input:JSON.stringify({dir,step,t}),timeout:20000});
  check(!child.error&&child.signal==='SIGKILL','interruption failed '+step);
  db=new Store(dir);
  check(db.db.prepare('PRAGMA integrity_check').get().integrity_check==='ok','sqlite integrity');
 }
 try{
  fs.writeFileSync(path.join(dir,'fixture'),'synthetic',{mode:0o600});
  db=new Store(dir);
  allocation(db).importPool(['lab-0001']);
  restart(1);
  const t=inspectEnrollment(db);
  console.log('ENROLLMENT_ROLLBACK_OK');
  restart(2,t);
  restart(3,t);
  inspectCommitted(db,t);
  console.log('CALL_ROLLBACK_AND_COMMITTED_RETRY_OK');
  console.log('SQLITE_INTEGRITY_OK LAB_ONLY');
 }finally{db?.close();fs.rmSync(dir,{recursive:true,force:true})}
}
