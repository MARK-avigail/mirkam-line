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
   if(action==='freeze'||action==='resume'){
    requireRule(p.full && !store.get('lab-block',p.line));
    const frozen=action==='freeze';
    if(Boolean(p.frozen)===frozen)return 'unchanged';
    p.frozen=frozen;
    p.epoch=(p.epoch||0)+1;
   }else if(action==='verify')p.full=true;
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
  const raw=identity.login(code,pin,line,({user})=>{
   requireRule(user.id===binding.owner);
   const p=store.get('profile',user.id);
   requireRule(p?.full && !p.frozen && p.line===line);
  }).token;
  const key='session-'+(store.serial=(store.serial||0)+1);
  store.create('session',binding.owner,{id:key,raw,epoch:store.get('profile',binding.owner).epoch||0});
  return key;
 }
 function permit(token,action){
  const s=store.get('session',token);
  requireRule(s);
  const {user}=identity.authenticate(s.raw);
  requireRule(user.id===s.owner);
  const p=store.get('profile',user.id);
  requireRule(p?.full && !p.frozen && s.epoch===(p.epoch||0) && !store.get('lab-block',p.line) && (user.membership==='free'||(user.membership==='trial'&&user.trialUntil>Date.now())));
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

function issues(db,expected){
 const counts={missing:0,duplicate:0,wrongOwner:0,availableWhileAssigned:0,orphan:0};
 const used=new Set();
 for(const {id,line} of expected){
  const p=db.get('profile',id),b=db.get('lab-line',line);
  if(!p||!b)counts.missing++;
  if(used.has(p?.line))counts.duplicate++;
  used.add(p?.line);
  if(b?.owner!==id||p?.line!==line||p?.owner!==id)counts.wrongOwner++;
  if(db.free.has(line))counts.availableWhileAssigned++;
 }
 for(const b of db.list('lab-line'))if(db.get('profile',b.owner)?.line!==b.id)counts.orphan++;
 return counts
}
function run(n){
 const db=new Memory(),m=allocation(db);
 const line=i=>'lab-'+String(i+1).padStart(4,'0');
 const input=i=>({username:'demo_'+i,identity:'fixture-'+i});
 const decision={identityChecked:true,eligible:true,currentPrisoner:true,category:'ordinary'};
 const login=u=>m.login(u.line,u.code,u.pin);
 const denied=fn=>reject(fn,'Access denied');
 m.importPool(Array.from({length:n},(_,i)=>line(i)));
 reject(()=>m.importPool([line(0)]),'DUPLICATE');
 denied(()=>m.enroll('reviewer',input(0),decision));
 denied(()=>m.enroll('owner',input(0),{...decision,currentPrisoner:false}));
 const users=[];
 for(let i=0;i<n;i++){
  const u=m.enroll('owner',input(i),decision);
  ok(u.line===line(i));
  m.update('owner',u.id,'verify');
  u.token=login(u);users.push(u);
  db.create('lab-call',u.id,{id:u.id,recorded:false});
 }
 const [a,b]=users;
 denied(()=>m.update('reviewer',a.id,'freeze'));
 for(let i=0;i<n;i++){
  const u=users[i],other=users[(i+1)%n];
  const old=u.token;
  denied(()=>m.login(other.line,u.code,u.pin));
  m.update('owner',u.id,'freeze');
  ok(m.update('owner',u.id,'freeze')==='unchanged');
  denied(()=>login(u));denied(()=>m.history(old));
  denied(()=>m.update('reviewer',u.id,'resume'));
  ok(m.permit(other.token,'standard')===other.id);
  reject(()=>m.importPool([u.line]),'RESERVED');
  m.update('owner',u.id,'resume');
  denied(()=>m.history(old));
  ok(db.get('profile',u.id).line===u.line);
  u.token=login(u);
  ok(m.permit(u.token,'standard')===u.id);
 }
 reject(()=>m.enroll('owner',input(n),decision),'NO_CAPACITY');
 const incident={kind:'blocked',member:a.id,line:a.line};
 ok(m.providerBlock(incident)==='blocked');
 reject(()=>m.update('owner',a.id,'resume'),'SUSPENDED');
 reject(()=>m.importPool([a.line]),'RESERVED');
 for(const u of users.slice(1)){
  const h=m.history(u.token);
  ok(h.length===1&&h[0].id===u.id);
 }
 ok(db.list('audit').filter(x=>['lab.freeze','lab.resume'].includes(x.event)).length===2*n);
 const clean=issues(db,users);ok(Object.values(clean).every(x=>x===0));
 // Deliberately damage a throwaway copy, then verify detection.
 const bad=new Memory();bad.rows=new Map(db.rows);
 bad.free.add(b.line);
 bad.put('profile',{...bad.get('profile',b.id),line:a.line});
 bad.remove('lab-line',a.line);
 const detected=issues(bad,users);ok(Object.values(detected).every(x=>x>0));
 return {n,freezeResume:n,otherActive:n-1,exceptions:clean,detected};
}
for(const n of [10,100,1000])console.log(run(n));
console.log('IN_MEMORY_ONLY NO_PUBLIC_NUMBERS NO_PROVIDER NO_FREESWITCH PUBLICATION_HOLD');
