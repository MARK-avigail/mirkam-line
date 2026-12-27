// Offline synthetic workflow checks. No network, real PINs, phone numbers, audio, documents or payments.
// Policy and allocation functions copied from allocation-lab.mjs at 7171e685. Identity and storage are test doubles.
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
 audit(){}
 list(k,id){const v=this.get(k,id);return v&&v.owner===id?[v]:[]}
}
class Identity{
 constructor(db){this.db=db}
 register(data){
  const id=data.identity;const user={id,code:'fixture-'+id,active:true,membership:'free'};
  this.db.create('user',id,user);return {user,pin:'dummy-'+id}
 }
 user(id){const u=this.db.get('user',id);ok(u?.active,'SUSPENDED');return u}
 login(code,pin,line,cb){
  const user=this.user(code.slice(8));ok(pin==='dummy-'+user.id,'BAD_PIN');cb({user});return {token:user.id}
 }
 authenticate(token){return {user:this.user(token)}}
 suspend(id){this.db.put('user',{...this.user(id),active:false})}
}
function requireRule(ok){if(!ok)throw Error('Access denied')}
function lab(store,companyLine){
 const identity=new Identity(store);
 function review(staff,entry,decision){
  requireRule(staff==='owner' && decision.identityChecked===true && decision.eligible===true && decision.currentPrisoner===true);
  const {username,line}=entry;
  requireRule(typeof username==='string' && /^[a-z0-9_-]{3,32}$/.test(username));
  requireRule(typeof line==='string' && /^lab-[0-9]{4,5}$/.test(line) && line!==companyLine);
  return store.atomic(()=>{
   requireRule(!store.get('lab-line',line)&&!store.get('lab-name',username));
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
   requireRule(p && (staff==='owner'||(staff==='reviewer'&&action==='recommend')));
   if(action==='verify')p.full=true;
   else if(action==='block'){
    identity.suspend(id,false,staff);
    p.premium=false;
   }else if(action==='revoke')p.premium=false;
   else if(action==='approve'||action==='recommend'){
    requireRule(p.full && ['family','exception'].includes(p.category));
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
  requireRule(binding && !store.get('lab-block',line) && identity.user(binding.owner).code===code);
  return identity.login(code,pin,line,({user})=>{
   requireRule(user.id===binding.owner);
   const p=store.get('profile',user.id);
   requireRule(p?.full && p.line===line);
  }).token;
 }
 function permit(token,action){
  const {user}=identity.authenticate(token);
  const p=store.get('profile',user.id);
  requireRule(p?.full && !store.get('lab-block',p.line) && (user.membership==='free'||(user.membership==='trial'&&user.trialUntil>Date.now())));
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
 return {review,update,login,permit,history,providerBlock};
}
function allocation(store){
 const policy=lab(store,'lab-0000');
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
   const result=policy.review(staff,{...entry,line},decision);
   store.remove('lab-free',line);
   store.audit(staff,'lab.line-assigned',result.id);
   return result;
  });
 }
 return {...policy,importPool,enroll};
}

function stage(n){
 const db=new Memory(), api=allocation(db), users=[];
 const line=i=>'lab-'+String(i+1).padStart(4,'0');
 api.importPool(Array.from({length:n},(_,i)=>line(i)));
 const verified={eligible:true,currentPrisoner:true,identityChecked:true,category:'ordinary'};
 const data=i=>({identity:'person'+i,username:'sample'+i});
 reject(()=>api.enroll('reviewer',data(0),verified),'Access denied');
 reject(()=>api.enroll('owner',data(0),{...verified,currentPrisoner:false}),'Access denied');
 for(let i=0;i<n;i++){
  const u=api.enroll('owner',data(i),verified);
  ok(u.line===line(i)); api.update('owner',u.id,'verify');
  u.token=api.login(u.line,u.code,u.pin);users.push(u)
 }
 reject(()=>api.enroll('owner',data(n),verified),'NO_CAPACITY');
 const notice='השיחה מוקלטת לצורך שיפור השירות';
 function capture(token,events){
  const id=api.permit(token,'standard');
  const [first,second,begin,end]=events;
  ok(first?.text===notice&&second?.text===notice&&first.side==='caller'&&second.side==='recipient','NOTICE');
  ok(first.t<=begin.t&&second.t<=begin.t&&end.t-begin.t===30,'TIME');
  ok(end.left&&end.right,'MISSING_SIDE');
  db.atomic(()=>{
   db.create('lab-record',id,{id,channels:2});
   db.create('lab-call',id,{id,recorded:true,start:begin.t,end:end.t,destination:'fixture-'+id})
  });
 }
 function artifact(token,kind,id){
  const owner=api.permit(token,'standard'), row=db.get(kind,id);
  ok(row&&row.owner===owner,'PRIVATE');return row
 }
 function fax(token,direction,receipt){
  const id=api.permit(token,'standard');
  ok(['in','out'].includes(direction)&&receipt.member===id&&receipt.direction===direction,'MISMATCH');
  ok(receipt.status==='completed'&&receipt.pages===1&&receipt.readable===true,'NOT_PROVEN');
  db.create('lab-fax-'+direction,id,{id,pages:1})
 }
 const events=[{side:'caller',text:notice,t:0},{side:'recipient',text:notice,t:2},{t:3},{t:33,left:true,right:true}];
 const t=users[0].token;
 reject(()=>capture(t,[events[0],null,...events.slice(2)]),'NOTICE');
 reject(()=>capture(t,[...events.slice(0,3),{...events[3],left:false}]),'MISSING_SIDE');
 reject(()=>fax(t,'out',{member:t,direction:'out',status:'queued'}),'NOT_PROVEN');
 reject(()=>fax(t,'in',{member:users[1].id,direction:'in'}),'MISMATCH');
 ok(!db.get('lab-record',t)&&!db.get('lab-fax-out',t));
 const counts={allocated:users.length,call:0,record:0,journal:0,faxOut:0,faxIn:0};
 for(const [i,u] of users.entries()){
  const other=users[(i+1)%n];
  reject(()=>api.login(other.line,u.code,u.pin),'Access denied');
  reject(()=>api.permit(u.token,'premium'),'Access denied');
  capture(u.token,events);counts.call++;
  ok(artifact(u.token,'lab-record',u.id).channels===2);counts.record++;
  const log=artifact(u.token,'lab-call',u.id);
  ok(log.end-log.start===30&&api.history(u.token)[0].recorded);counts.journal++;
  for(const direction of ['out','in']){
   fax(u.token,direction,{member:u.id,direction,status:'completed',pages:1,readable:true});
   ok(artifact(u.token,'lab-fax-'+direction,u.id).pages===1);
   counts[direction==='out'?'faxOut':'faxIn']++;
  }
  for(const k of ['lab-call','lab-record','lab-fax-in','lab-fax-out'])
   reject(()=>artifact(other.token,k,u.id),'PRIVATE');
 }
 const event={kind:'blocked',line:users[0].line,member:users[0].id};
 ok(api.providerBlock(event)==='blocked'&&api.providerBlock(event)==='duplicate');
 reject(()=>api.history(t),'SUSPENDED');
 reject(()=>api.importPool([users[0].line]),'RESERVED');
 for(const u of users.slice(1))ok(api.history(u.token).length===1);
 ok(Object.values(counts).every(v=>v===n));
 return counts
}
for(const n of [10,100,1000])console.log('SIMULATION_ONLY',stage(n));
console.log('LIVE_UNVERIFIED PUBLICATION_HOLD');
