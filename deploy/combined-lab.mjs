// Offline synthetic workflow checks. No network, real PINs, phone numbers, audio, documents or payments.
// In-memory fixtures by default. SQLite mode uses the local lab identity and store.
function ok(condition,msg='CHECK_FAILED'){if(!condition)throw Error(msg)}
const assert={ok};
function reject(fn,expected){
 try{fn()}catch(e){if(e.message===expected)return;throw e}
 throw Error('EXPECTED_REJECTION_'+expected)
}
class Memory{
 rows=new Map(); free=new Set();
 db={prepare:()=>({get:()=>({id:this.free.values().next().value})})};
 atomic(fn){
  if(this.undo)return fn();
  this.undo=[];
  try{return fn()}catch(e){for(const f of this.undo.reverse())f();throw e}finally{this.undo=null}
 }
 get(k,id){const v=this.rows.get(k+':'+id);return v?{...v}:null}
 write(k,id,v){
  const key=k+':'+id,old=this.rows.get(key);
  const set=x=>{
   if(x)this.rows.set(key,{...x});else this.rows.delete(key);
   if(k==='lab-free'){if(x)this.free.add(id);else this.free.delete(id)}
  };
  this.undo?.push(()=>set(old));set(v)
 }
 create(k,owner,x){ok(!this.get(k,x.id),'DUPLICATE');this.write(k,x.id,{...x,owner})}
 put(k,x){this.write(k,x.id,x)}
 remove(k,id){this.write(k,id,null)}
 audit(actor,event,target){const id='audit-'+(this.seq=(this.seq||0)+1);this.create('audit',target,{id,event,actor})}
 list(k,id){return [...this.rows].filter(([key,v])=>key.startsWith(k+':')&&(id===undefined||v.owner===id)).map(([,v])=>v)}
}
class Identity{
 constructor(db){this.db=db}
 register(data){
  const id=data.identity;const user={id,code:'fixture-'+id,active:true,membership:'free'};
  this.db.create('user',id,user);return {user,pin:'dummy-'+id}
 }
 user(id){const u=this.db.get('user',id);ok(u?.active,'SUSPENDED');return u}
 login(code,pin,line,cb){
  const user=this.user(code.slice(8));ok(pin==='dummy-'+user.id,'BAD_PIN');cb({user});const key='fixture-session-'+(this.db.serial=(this.db.serial||0)+1);this.db.create('token',user.id,{id:key});return {token:key}
 }
 authenticate(token){const t=this.db.get('token',token);requireRule(t);return {user:this.user(t.owner)}}
 revoke(id){for(const t of this.db.list('token',id))this.db.remove('token',t.id)}
 suspend(id){this.revoke(id);this.db.put('user',{...this.user(id),active:false})}
}
function requireRule(ok){if(!ok)throw Error('Access denied')}
function allocation(store,Backend=Identity){
 const companyLine='lab-0000',identity=new Backend(store);
 function bound(p,id){return p?.owner===id&&p.id===id&&p.line!==companyLine&&store.get('lab-line',p.line)?.owner===id&&!store.get('lab-free',p.line)&&!store.get('lab-block',p.line)&&store.get('lab-name',p.username)?.owner===id}
 function review(staff,entry,decision){
  requireRule(staff==='owner' && decision.identityChecked===true && decision.eligible===true && decision.currentPrisoner===true);
  const {username,line}=entry;
  requireRule(typeof username==='string' && /^[a-z0-9_-]{3,32}$/.test(username));
  requireRule(typeof line==='string' && /^lab-[0-9]{4,5}$/.test(line) && line!==companyLine);
  return store.atomic(()=>{
   requireRule(store.get('lab-free',line)&&!store.get('lab-line',line)&&!store.get('lab-name',username));
   const {name,identity:id,prison,prisonerNumber}=entry;
   const {user,pin}=identity.register({name,identity:id,prison,prisonerNumber},staff);
   store.create('lab-line',user.id,{id:line});
   store.create('lab-name',user.id,{id:username});
   store.create('profile',user.id,{id:user.id,line,username,category:decision.category,full:false,premium:false});
   return {id:user.id,username,line,code:user.code,pin};
  });
 }
 function update(staff,id,action){
  return store.atomic(()=>{
   identity.user(id);
   const p=store.get('profile',id);
   requireRule(bound(p,id) && (staff==='owner'||(staff==='reviewer'&&action==='recommend')));
   if(action==='freeze'||action==='resume'){
    requireRule(p.full && !store.get('lab-block',p.line));
    const frozen=action==='freeze';
    if(Boolean(p.frozen)===frozen)return 'unchanged';
    p.frozen=frozen;
    identity.revoke(id);
   }else if(action==='verify')p.full=true;
   else if(action==='block'){
    identity.suspend(id,false,staff);
    p.premium=false;
   }else if(action==='revoke')p.premium=false;
   else if(action==='approve'||action==='recommend'){
    requireRule(p.full && !p.frozen && ['family','exception'].includes(p.category));
    if(action==='approve')p.premium=true;
    else p.recommended=true;
   }else throw Error('Unknown decision');
   store.put('profile',p);
   store.audit(staff,'lab.'+action,id);
  });
 }
 function login(line,code,pin){
  requireRule(typeof line==='string'&&line!==companyLine);
  const binding=store.get('lab-line',line);
  requireRule(binding && !store.get('lab-block',line) && !store.get('lab-free',line));
  return identity.login(code,pin,line,({user})=>{
   requireRule(user.id===binding.owner);
   const p=store.get('profile',user.id);
   requireRule(bound(p,user.id) && p.full && !p.frozen && p.line===line);
  }).token;
 }
 function permit(token,action){
  const {user}=identity.authenticate(token);
  const p=store.get('profile',user.id);
  requireRule(bound(p,user.id) && p.full && !p.frozen && (user.membership==='free'||(user.membership==='trial'&&user.trialUntil>Date.now())));
  requireRule(action==='standard'||(action==='premium'&&p.premium===true));
  return user.id;
 }
 function history(token){
  const id=permit(token,'standard');
  return store.list('lab-call',id).map(c=>({id:c.id,recorded:c.recorded===true}));
 }
 // Test adapter. Accepts only a verified block event, never a request to release a line.
 function providerBlock(event){
  requireRule(event?.kind==='blocked' && typeof event.line==='string' && event.line!==companyLine);
  return store.atomic(()=>{
   const binding=store.get('lab-line',event.line);
   requireRule(binding && binding.owner===event.member);
   const profile=store.get('profile',binding.owner);
   requireRule(profile?.line===event.line);
   if(store.get('lab-block',event.line))return 'duplicate';
   identity.suspend(binding.owner,false,'provider');
   store.put('profile',{...profile,premium:false});
   store.create('lab-block',binding.owner,{id:event.line});
   store.audit('provider','lab.line-blocked',binding.owner);
   return 'blocked';
  });
 }
 const next=store.db.prepare("SELECT id FROM records WHERE kind='lab-free' ORDER BY id LIMIT 1");
 function importPool(lines){
  return store.atomic(()=>{
   for(const id of lines){
    assert.ok(typeof id==='string' && /^lab-[0-9]{4}$/.test(id) && id!=='lab-0000','INVALID_LABEL');
    assert.ok(!store.get('lab-line',id)&&!store.get('lab-block',id),'RESERVED');
    store.create('lab-free','inventory',{id});
   }
  });
 }
 function enroll(staff,entry,decision){
  requireRule(staff==='owner' && decision.identityChecked===true && decision.currentPrisoner===true && decision.eligible===true && !Object.hasOwn(entry,'line'));
  return store.atomic(()=>{
   const line=next.get()?.id;
   if(!line)throw Error('NO_CAPACITY');
   requireRule(!store.get('lab-block',line));
   const result=review(staff,{...entry,line},decision);
   store.remove('lab-free',line);
   store.audit(staff,'lab.line-assigned',result.id);
   return result;
  });
 }
 return {update,login,permit,history,providerBlock,importPool,enroll};
}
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

function exercise(open,log,Backend){
 let db=open(), api=allocation(db,Backend), accept=workflow(db,api);
 const users=[],receipts=new Map();
 let sends=0;
 function reopen(){db=open(db);api=allocation(db,Backend);accept=workflow(db,api)}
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
function safeguards(open,Backend,log){
 let d=open(),m=allocation(d,Backend);
 const reload=()=>{d=open(d);m=allocation(d,Backend)};
 m.importPool(['lab-0001','lab-0002','lab-0003']);
 check(m.review===undefined);
 rejects(()=>m.enroll('owner',{...entry(1),line:'lab-9999'},decision),'Access denied');
 const [a,b]=[1,2].map(i=>{
  const u=m.enroll('owner',entry(i),decision);
  m.update('owner',u.id,'verify');return u
 });
 const login=u=>m.login(u.line,u.code,u.pin);
 const t=login(a),other=login(b);
 // Roll back each simulated data inconsistency after checking refusal.
 for(const corrupt of [
   ()=>d.remove('lab-line',a.line),
   ()=>d.create('lab-free','inventory',{id:a.line}),
   ()=>d.put('profile',{...d.get('profile',a.id),line:b.line}),
   ()=>{d.remove('lab-line',a.line);d.create('lab-line',b.id,{id:a.line})}
 ]){
  rejects(()=>d.atomic(()=>{
   corrupt();
   rejects(()=>m.permit(t,'standard'),'Access denied');
   check(m.permit(other,'standard')===b.id);
   throw Error('restore');
  }),'restore');
  check(m.permit(t,'standard')===a.id);
 }
 m.update('owner',a.id,'freeze');
 reload();
 rejects(()=>login(a));
 rejects(()=>m.update('reviewer',a.id,'resume'),'Access denied');
 m.update('owner',a.id,'resume');
 rejects(()=>m.permit(t,'standard'));
 check(m.permit(login(a),'standard')===a.id);
 m.update('owner',a.id,'freeze');
 const event={kind:'blocked',line:a.line,member:a.id};
 check(m.providerBlock(event)==='blocked');
 reload();
 rejects(()=>m.update('owner',a.id,'resume'));
 rejects(()=>login(a));
 rejects(()=>m.importPool([a.line]),'RESERVED');
 check(m.providerBlock(event)==='duplicate');
 check(m.permit(other,'standard')===b.id);
 check(m.enroll('owner',entry(3),decision).line==='lab-0003');
 log('BINDING_FREEZE_RELOAD_AND_BLOCK_OK');
}
function memoryOpen(old){
 const d=new Memory();
 if(old){d.rows=new Map(JSON.parse(JSON.stringify([...old.rows])));d.free=new Set(old.free);d.seq=old.seq;d.serial=old.serial}
 return d;
}
function complete(open,Backend,log){
 safeguards(open,Backend,log);
 exercise(open,log,Backend);
}

if(process.argv.includes('--sqlite')){
 const {Store,Identity:DiskIdentity}=await import('./allocation-lab.mjs');
 const fs=await import('node:fs'),os=await import('node:os'),path=await import('node:path');
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'offline-accept-'));
 let current,dir;
 function open(old){
  current?.close();
  if(!old)dir=fs.mkdtempSync(path.join(root,'test-'));
  current=new Store(dir);
  check(current.db.prepare('PRAGMA integrity_check').get().integrity_check==='ok');
  return current;
 }
 try{
  complete(open,DiskIdentity,console.log);
  console.log('SQLITE_ACCEPTANCE_OK LAB_ONLY');
 }finally{current?.close();fs.rmSync(root,{recursive:true,force:true})}
}else{
 complete(memoryOpen,Identity,console.log);
 console.log('MEMORY_ONLY');
}
console.log('NO_LIVE_SERVICE_TESTED PUBLICATION_HOLD');
