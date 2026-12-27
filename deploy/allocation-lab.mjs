import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import path from 'node:path';
import { randomBytes, createCipheriv, createDecipheriv, randomUUID } from 'node:crypto';

export class Conflict extends Error { constructor() { super('הנתונים השתנו בחיבור אחר. טענו את הגרסה העדכנית לפני המשך.'); this.status = 409; } }
export class Store {
  constructor(dir, key) {
    this.dir = path.resolve(dir); fs.mkdirSync(this.dir,{recursive:true,mode:0o700});
    if(fs.lstatSync(this.dir).isSymbolicLink())throw Error('Invalid data directory');
    fs.chmodSync(this.dir,0o700);
    const keyFile=path.join(this.dir,'encryption.key');
    const file=path.join(this.dir,'mirkam.sqlite');
    if(key) { this.key=Buffer.from(key,'base64'); if(this.key.length!==32)throw Error('DATA_ENCRYPTION_KEY must be a base64 32-byte key'); }
    else {
      if(!fs.existsSync(keyFile)){
        if(fs.existsSync(file))throw Error('Existing database requires its original encryption key; restore the key before starting.');
        fs.writeFileSync(keyFile,randomBytes(32),{flag:'wx',mode:0o600});
      }
      if(!fs.lstatSync(keyFile).isFile())throw Error('Invalid encryption key file');
      this.key=fs.readFileSync(keyFile);if(this.key.length!==32)throw Error('Invalid encryption key');
    }
    if(fs.existsSync(file)&&!fs.lstatSync(file).isFile())throw Error('Invalid database file');
    this.db=new DatabaseSync(file);fs.chmodSync(file,0o600);
    this.db.exec('PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS records(kind TEXT NOT NULL,id TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL,updated INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(kind,id)); CREATE INDEX IF NOT EXISTS owner_records ON records(kind,owner,updated);');
    try { const existing=this.db.prepare('SELECT payload FROM records LIMIT 1').get();if(existing)this.decode(existing.payload); }
    catch { this.db.close();this.closed=true;throw Error('Database decryption failed; verify the original encryption key and database integrity.'); }
  }
  encode(record) { const iv=randomBytes(12),c=createCipheriv('aes-256-gcm',this.key,iv); const data=Buffer.concat([c.update(JSON.stringify(record),'utf8'),c.final()]);return Buffer.concat([iv,c.getAuthTag(),data]).toString('base64'); }
  decode(payload) { const b=Buffer.from(payload,'base64'),d=createDecipheriv('aes-256-gcm',this.key,b.subarray(0,12));d.setAuthTag(b.subarray(12,28));return JSON.parse(Buffer.concat([d.update(b.subarray(28)),d.final()]).toString('utf8')); }
  get(kind,id) { const r=this.db.prepare('SELECT payload FROM records WHERE kind=? AND id=?').get(kind,id);return r?this.decode(r.payload):null; }
  list(kind,owner) { const rows=owner===undefined?this.db.prepare('SELECT payload FROM records WHERE kind=? ORDER BY updated DESC,id').all(kind):this.db.prepare('SELECT payload FROM records WHERE kind=? AND owner=? ORDER BY updated DESC,id').all(kind,owner);return rows.map(r=>this.decode(r.payload)); }
  create(kind,owner,data) { const r={...data,id:data.id||randomUUID(),owner,revision:1,createdAt:Date.now(),updatedAt:Date.now()};this.db.prepare('INSERT INTO records VALUES(?,?,?,?,?,?)').run(kind,r.id,owner,1,r.updatedAt,this.encode(r));return r; }
  put(kind,record,expected=record.revision) {
    const r={...record,revision:expected+1,updatedAt:Date.now()};
    const result=this.db.prepare('UPDATE records SET revision=?,updated=?,payload=? WHERE kind=? AND id=? AND owner=? AND revision=?').run(r.revision,r.updatedAt,this.encode(r),kind,r.id,r.owner,expected);
    if(result.changes!==1)throw new Conflict();return r;
  }
  remove(kind,id) { this.db.prepare('DELETE FROM records WHERE kind=? AND id=?').run(kind,id); }
  atomic(fn) {
    const depth=this.transactionDepth||0,point='mirkam_atomic_'+depth;
    this.db.exec(depth?'SAVEPOINT '+point:'BEGIN IMMEDIATE');this.transactionDepth=depth+1;
    try{
      const result=fn();if(result&&typeof result.then==='function')throw Error('Transactions must not span async work');
      this.db.exec(depth?'RELEASE SAVEPOINT '+point:'COMMIT');return result;
    }catch(e){
      if(depth){this.db.exec('ROLLBACK TO SAVEPOINT '+point);this.db.exec('RELEASE SAVEPOINT '+point);}
      else this.db.exec('ROLLBACK');
      throw e;
    }finally{this.transactionDepth=depth;}
  }
  owned(kind,id,owner) { const r=this.get(kind,id);if(!r||r.owner!==owner)throw Error('הפריט לא נמצא.');return r; }
  audit(actor,event,target) { return this.create('audit','staff',{actor,event,target}); }
  backup(destination) {
    const target=path.resolve(destination);if(fs.existsSync(target))throw Error('Backup destination exists');
    this.db.prepare('VACUUM INTO ?').run(target);fs.chmodSync(target,0o600);return target;
  }
  close(){if(!this.closed){this.db.close();this.closed=true;}}
}
import { randomInt, createHash, scryptSync, timingSafeEqual, createHmac } from 'node:crypto';

const digest=x=>createHash('sha256').update(String(x)).digest('hex');
const hashPin=(pin,salt)=>scryptSync(pin,salt,32).toString('hex');
const clean=(s,max=150)=>{if(typeof s!=='string'||!s.trim()||s.length>max)throw Error('פרטים חסרים או לא תקינים.');return s.trim();};
export const safeUser=u=>{const {pinHash,pinSalt,...safe}=u;return safe;};
export function totp(secret, now=Date.now()) {
  const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';let bits='';
  for(const c of String(secret).toUpperCase().replace(/=+$/,'')){const n=alphabet.indexOf(c);if(n<0)throw Error('Invalid MFA secret');bits+=n.toString(2).padStart(5,'0');}
  const key=Buffer.from((bits.match(/.{8}/g)||[]).map(x=>parseInt(x,2)));if(key.length<16)throw Error('MFA secret too short');
  const counter=Buffer.alloc(8);counter.writeBigUInt64BE(BigInt(Math.floor(now/30000)));
  const h=createHmac('sha1',key).update(counter).digest(),o=h[19]&15;return String((h.readUInt32BE(o)&0x7fffffff)%1000000).padStart(6,'0');
}
export class Identity {
  constructor(store){this.store=store;}
  register(data,actor) {
    return this.store.atomic(()=>{
    const identity=clean(data.identity,9);if(!/^\d{9}$/.test(identity))throw Error('מספר זהות צריך להכיל תשע ספרות.');
    if(this.store.list('user').some(u=>u.identity===identity))throw Error('כבר קיים חשבון למספר זהות זה.');
    const users=this.store.list('user');let code;do{code=String(randomInt(1000000)).padStart(6,'0');}while(users.some(u=>u.code===code));
    const pin=String(randomInt(1000000)).padStart(6,'0'),pinSalt=randomBytes(16).toString('hex');
    const user=this.store.create('user','users',{code,name:clean(data.name),identity,prisonerNumber:clean(data.prisonerNumber),prison:clean(data.prison),wing:String(data.wing||'').slice(0,100),verifiedBy:clean(actor),verifiedAt:Date.now(),active:true,pinSalt,pinHash:hashPin(pin,pinSalt),trialUntil:Date.now()+14*86400000,membership:data.freeMembership===true?'free':'trial',renewalConsent:false,priceAgorot:4990});
    this.store.audit(actor,'user.enrolled',user.id);return {user:safeUser(user),pin};
    });
  }
  user(id){const u=this.store.get('user',id);if(!u||!u.active)throw Error('החשבון אינו זמין.');return u;}
  login(code,pin,source='unknown',onAuthenticated) {
    // Rejections are returned from the transaction so their counters commit.
    // Storage faults throw inside it, rolling back all related writes.
    const outcome=this.store.atomic(()=>{
      const now=Date.now(),key=digest('code:'+String(code)),sourceKey=digest('source:'+source);
      const failures=[key,sourceKey].map(id=>this.store.get('failure',id));
      if(failures.some((f,i)=>f&&f.until>now&&f.count>=(i?20:3)))return {rejected:{message:'ניסיונות הכניסה הוגבלו זמנית. אפשר לפנות למשרד.',code:'AUTH_LIMITED'}};
      const u=this.store.list('user').find(u=>u.code===code);
      const candidate=hashPin(typeof pin==='string'&&/^\d{6}$/.test(pin)?pin:'invalid',u?.pinSalt||'unknown-account-salt');
      if(!u?.active||typeof code!=='string'||!/^\d{6}$/.test(code)||typeof pin!=='string'||!/^\d{6}$/.test(pin)||!timingSafeEqual(Buffer.from(candidate,'hex'),Buffer.from(u.pinHash,'hex'))) {
        for(const id of [key,sourceKey]){const f=this.store.get('failure',id);if(f)this.store.put('failure',{...f,count:f.until>now?f.count+1:1,until:f.until>now?f.until:now+900000});else this.store.create('failure','auth',{id,count:1,until:now+900000});}
        return {rejected:{message:'פרטי הכניסה לא זוהו.',code:'AUTH_INVALID'}};
      }
      this.store.remove('failure',key);
      const token=randomBytes(32).toString('hex');this.store.create('token',u.id,{id:digest(token),expiresAt:now+3600000,role:'member'});
      const login={token,user:safeUser(u)};
      if(onAuthenticated){const result=onAuthenticated(login);if(result&&typeof result.then==='function')throw Error('Login completion must be synchronous');}
      return {login};
    });
    if(outcome.rejected)throw Object.assign(Error(outcome.rejected.message),{code:outcome.rejected.code});
    return outcome.login;
  }

  authenticate(token){if(typeof token!=='string'||!/^[a-f0-9]{64}$/.test(token))throw Error('נדרשת כניסה.');const t=this.store.get('token',digest(token));if(!t||t.expiresAt<Date.now())throw Error('נדרשת כניסה מחדש.');return {user:safeUser(this.user(t.owner)),tokenId:t.id};}
  logout(token){this.store.remove('token',digest(token));}
  revoke(id){for(const t of this.store.list('token',id))this.store.remove('token',t.id);}
  reset(id,actor){return this.store.atomic(()=>{const u=this.store.get('user',id);if(!u)throw Error('החשבון לא נמצא.');let pin;do{pin=String(randomInt(1000000)).padStart(6,'0');}while(hashPin(pin,u.pinSalt)===u.pinHash);const salt=randomBytes(16).toString('hex');this.store.put('user',{...u,pinSalt:salt,pinHash:hashPin(pin,salt)});this.revoke(id);this.store.remove('failure',digest('code:'+u.code));this.store.audit(actor,'user.pin-reset',id);return {pin};});}
  suspend(id,active,actor){return this.store.atomic(()=>{const u=this.store.get('user',id);if(!u||typeof active!=='boolean')throw Error('החשבון או המצב לא תקינים.');const r=this.store.put('user',{...u,active});this.revoke(id);this.store.audit(actor,'user.status',id);return safeUser(r);});}
}
// Offline policy model. Roles, eligibility and called line come from trusted adapters only.
// No network transport, live numbers, or production registration endpoint.
function requireRule(ok){if(!ok)throw Error('Access denied')}
export function lab(store,companyLine){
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
import os from 'node:os';
import assert from 'node:assert/strict';
// Isolated acceptance test. Only synthetic labels are permitted. No provider, network or live numbers.
export function allocation(store){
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
import {isMainThread} from "node:worker_threads";
import {pathToFileURL} from "node:url";
if(isMainThread && process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'allocation-test-'));
let store=new Store(dir);
try{
 let m=allocation(store);
 const entry=i=>({username:'demo_'+i,name:'synthetic',identity:String(i).padStart(9,'0'),prison:'fixture',prisonerNumber:String(i)});
 const yes={identityChecked:true,currentPrisoner:true,eligible:true,category:'ordinary'};
 const labels=Array.from({length:1000},(_,i)=>'lab-'+String(i+1).padStart(4,'0'));
 assert.throws(()=>m.importPool(['lab-0000']));
 assert.throws(()=>m.importPool([labels[0],labels[0]]));
 assert.equal(store.list('lab-free').length,0);
 m.importPool(labels);
 assert.throws(()=>m.enroll('reviewer',entry(1),yes));
 assert.throws(()=>m.enroll('owner',entry(1),{...yes,currentPrisoner:false}));
 assert.throws(()=>m.enroll('owner',{...entry(1),line:labels[1]},yes));
 const audit=store.audit;
 store.audit=function(actor,event,id){
  if(event==='lab.line-assigned')throw Error('SIMULATED_FAILURE');
  return audit.call(this,actor,event,id);
 };
 assert.throws(()=>m.enroll('owner',entry(1),yes),/SIMULATED_FAILURE/);
 store.audit=audit;
 assert.equal(store.list('user').length,0);
 assert.equal(store.list('lab-free').length,1000);
 const users=[];
 for(let i=1;i<=1000;i++){
  const member=m.enroll('owner',entry(i),yes);
  users.push(member);
  assert.equal(member.line,labels[i-1]);
  m.update('owner',member.id,'verify');
  if(i===1)assert.throws(()=>m.enroll('owner',{...entry(1),username:'different'},yes));
  if(![10,100,1000].includes(i))continue;
  store.close();store=new Store(dir);m=allocation(store);
  assert.equal(store.list('lab-line').length,i);
  assert.equal(store.list('user').length,i);
  assert.equal(store.list('lab-free').length,1000-i);
  for(const u of users){
   assert.equal(store.get('lab-line',u.line).owner,u.id);
   assert.equal(store.get('profile',u.id).line,u.line);
   assert.equal(store.get('lab-free',u.line),null);
  }
  const token=m.login(member.line,member.code,member.pin);
  assert.equal(m.permit(token,'standard'),member.id);
  console.log('LOCAL_ALLOCATIONS_VERIFIED',i);
 }
 const a=users[0], b=users[1];
 const token=m.login(b.line,b.code,b.pin);
 assert.equal(m.providerBlock({kind:'blocked',line:a.line,member:a.id}),'blocked');
 assert.throws(()=>m.importPool([a.line]));
 assert.throws(()=>m.login(a.line,a.code,a.pin));
 assert.equal(m.permit(token,'standard'),b.id);
 assert.throws(()=>m.enroll('owner',entry(1001),yes),/NO_CAPACITY/);
 assert.equal(store.list('user').length,1000);
 console.log('BLOCK_ISOLATION_AND_CAPACITY_OK');
 console.log('LIVE_PROVIDER_CALL_RECORDING_JOURNAL_FAX_UNVERIFIED');
 console.log('PUBLICATION_HOLD');
}finally{store.close();fs.rmSync(dir,{recursive:true,force:true});}
}
