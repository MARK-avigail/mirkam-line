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

const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mirkam-recovery-'));
let db;
try{
 db=new Store(dir);
 const users=first(db);
 db.close();
 db=new Store(dir);
 second(db,users);
 db.close();
 db=new Store(dir);
 check(db.list('lab-result').length===4);
 check(db.list('lab-call').length===2&&db.list('lab-record').length===2);
 check(db.list('lab-line').length===3&&db.list('lab-block').length===1);
 console.log('SQLITE_REOPEN_AND_RETRY_OK');
 console.log('LAB_ONLY_LIVE_UNVERIFIED');
}finally{db?.close();fs.rmSync(dir,{recursive:true,force:true})}
