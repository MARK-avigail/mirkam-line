import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {Readable} from 'node:stream';
import {createHmac} from 'node:crypto';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
import {createMirkamServer} from '../../src/mirkam/http.js';
import {validVoiceSignature} from '../../src/mirkam/voice.js';

const admin='a'.repeat(64);process.env.MIRKAM_ADMIN_TOKEN=admin;
function fixture(t){const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mirkam-http-')),store=new Store(dir),service=new Mirkam(store),server=createMirkamServer(service);t.after(()=>{store.close();server.close();fs.rmSync(dir,{recursive:true,force:true});});return {store,service,server};}
function enroll(service,identity='123456789'){return service.identity.register({name:'שם בדיקה',identity,prison:'בדיקה',prisonerNumber:'123'},'owner');}
function request(server,url,{method='GET',token,body,headers={}}={}){
  return new Promise((resolve,reject)=>{const req=Readable.from(body===undefined?[]:[typeof body==='string'?body:JSON.stringify(body)]);req.url=url;req.method=method;req.headers={host:'example.test',...(token?{authorization:'Bearer '+token}:{}),...headers};req.socket={remoteAddress:'127.0.0.1'};const response={status:200,headers:{},headersSent:false,setHeader(k,v){this.headers[k]=v;},writeHead(status,h={}){this.status=status;Object.assign(this.headers,h);this.headersSent=true;},end(data=''){const text=Buffer.isBuffer(data)?data.toString():String(data);let parsed;try{parsed=JSON.parse(text);}catch{}resolve({status:this.status,headers:this.headers,text,body:parsed});}};server.emit('request',req,response);req.on('error',reject);});
}
test('new home page is Mirkam Line with no legacy field counter',async t=>{const {server}=fixture(t),r=await request(server,'/');assert.equal(r.status,200);assert.match(r.text,/מרקם ליין/);assert.doesNotMatch(r.text,/17 שדות|קו עתירה/);});
test('health identifies Mirkam Line rather than the legacy app',async t=>{const {server}=fixture(t);assert.equal((await request(server,'/health')).body.service,'Mirkam Line');});
test('unknown static route is not a file-system traversal',async t=>{const {server}=fixture(t);assert.equal((await request(server,'/.env')).status,404);});
test('member APIs require an authenticated member',async t=>{const {server}=fixture(t);assert.equal((await request(server,'/api/home')).status,401);});
test('administrator APIs require the separate long admin secret',async t=>{const {server}=fixture(t);assert.equal((await request(server,'/api/admin/users')).status,401);});
test('cross-origin login request is blocked',async t=>{const {server}=fixture(t);assert.equal((await request(server,'/api/login',{method:'POST',headers:{origin:'https://foreign.test'},body:{}})).status,403);});
test('invalid JSON does not execute any enrollment action',async t=>{const {server,store}=fixture(t);const r=await request(server,'/api/admin/users',{method:'POST',token:admin,body:'bad json'});assert.equal(r.status,400);assert.equal(store.list('user').length,0);});
test('enroll login and five-branch home flow use the real HTTP handler',async t=>{const {server}=fixture(t);const enrolled=await request(server,'/api/admin/users',{method:'POST',token:admin,body:{verificationConfirmed:true,name:'שם',identity:'123456789',prison:'בדיקה',prisonerNumber:'123'}});assert.equal(enrolled.status,200);const login=await request(server,'/api/login',{method:'POST',body:{code:enrolled.body.user.code,pin:enrolled.body.pin}});assert.equal(login.status,200);const home=await request(server,'/api/home',{token:login.body.token});assert.equal(home.body.branches.length,5);});
test('member token cannot be used as an administrator token',async t=>{const {service,server}=fixture(t),u=enroll(service),l=service.identity.login(u.user.code,u.pin);assert.equal((await request(server,'/api/admin/users',{token:l.token})).status,401);});
test('HTTP draft creation requires explicit AI preference',async t=>{const {service,server}=fixture(t),u=enroll(service),l=service.identity.login(u.user.code,u.pin);assert.equal((await request(server,'/api/drafts',{method:'POST',token:l.token,body:{}})).status,400);});
test('HTTP listing only returns the authenticated accounts drafts',async t=>{const {service,server}=fixture(t),a=enroll(service),b=enroll(service,'987654321'),l=service.identity.login(a.user.code,a.pin);service.createDraft(a.user.id,false);service.createDraft(b.user.id,true);const r=await request(server,'/api/drafts',{token:l.token});assert.equal(r.body.items.length,1);assert.equal(r.body.items[0].owner,a.user.id);});
test('HTTP direct access to another accounts draft and package is denied',async t=>{const {service,server}=fixture(t),a=enroll(service),b=enroll(service,'987654321'),l=service.identity.login(a.user.code,a.pin),d=service.createDraft(b.user.id,true);for(const suffix of ['', '/package'])assert.equal((await request(server,'/api/drafts/'+d.id+suffix,{token:l.token})).status,400);});
test('HTTP logout invalidates the token for future home requests',async t=>{const {service,server}=fixture(t),u=enroll(service),l=service.identity.login(u.user.code,u.pin);await request(server,'/api/logout',{method:'POST',token:l.token,body:{}});assert.equal((await request(server,'/api/home',{token:l.token})).status,401);});
test('administrator status separates configured from live verified',async t=>{const {server}=fixture(t),r=await request(server,'/api/admin/status',{token:admin});assert.equal(r.body.liveVerified,false);assert.equal(r.body.paymentConfigured,false);assert.equal(r.body.faxConfigured,false);});
test('HTTP ticket belongs to authenticated member and is visible to owner staff',async t=>{const {service,server}=fixture(t),u=enroll(service),l=service.identity.login(u.user.code,u.pin);const r=await request(server,'/api/tickets',{method:'POST',token:l.token,body:{text:'פנייה לבדיקה'}});assert.equal(r.body.item.owner,u.user.id);assert.equal((await request(server,'/api/admin/tickets',{token:admin})).body.items.length,1);});
test('HTTP revision conflict is a 409 without losing existing profile confirmation',async t=>{const {service,server}=fixture(t),u=enroll(service),l=service.identity.login(u.user.code,u.pin),d=service.createDraft(u.user.id,false);service.confirmProfile(d.id,u.user.id,d.revision);const r=await request(server,'/api/drafts/'+d.id+'/edit',{method:'POST',token:l.token,body:{key:'facts',revision:d.revision}});assert.ok([400,409].includes(r.status));assert.equal(service.draft(d.id,u.user.id).stage,'court');});
test('HTTP unknown member action cannot call a prototype function',async t=>{const {service,server}=fixture(t),u=enroll(service),l=service.identity.login(u.user.code,u.pin),d=service.createDraft(u.user.id,false);assert.equal((await request(server,'/api/drafts/'+d.id+'/toString',{method:'POST',token:l.token,body:{}})).status,400);});
test('private responses have no-store and a restrictive CSP',async t=>{const {server}=fixture(t),r=await request(server,'/');assert.equal(r.headers['Cache-Control'],'no-store');assert.match(r.headers['Content-Security-Policy'],/frame-ancestors 'none'/);});
test('voice callback signatures cover exact URL and body',()=>{const url='https://example.test/voice/step',body={CallSid:'CA'+'a'.repeat(32),Digits:'123456'},secret='test-secret';const expected=createHmac('sha1',secret).update(url+Object.keys(body).sort().map(k=>k+body[k]).join('')).digest('base64');assert.equal(validVoiceSignature(url,body,expected,secret),true);assert.equal(validVoiceSignature(url,{...body,Digits:'999999'},expected,secret),false);});
test('unsigned voice callback cannot create a phone session',async t=>{const {server,store}=fixture(t),r=await request(server,'/voice/step',{method:'POST',body:'CallSid=CA'+'a'.repeat(32)});assert.equal(r.status,403);assert.equal(store.list('call').length,0);});
test('signed voice welcome uses six digits and never records PIN',async t=>{const {server}=fixture(t),oldBase=process.env.BASE_URL,oldSecret=process.env.TWILIO_AUTH_TOKEN;process.env.BASE_URL='https://example.test';process.env.TWILIO_AUTH_TOKEN='test-voice';const values={CallSid:'CA'+'a'.repeat(32)},url=process.env.BASE_URL+'/voice/step';const signature=createHmac('sha1','test-voice').update(url+'CallSid'+values.CallSid).digest('base64');try{const r=await request(server,'/voice/step',{method:'POST',body:new URLSearchParams(values).toString(),headers:{'x-twilio-signature':signature}});assert.equal(r.status,200);assert.match(r.text,/מרקם ליין/);assert.match(r.text,/numDigits="6"/);assert.doesNotMatch(r.text,/<Record/);}finally{if(oldBase===undefined)delete process.env.BASE_URL;else process.env.BASE_URL=oldBase;if(oldSecret===undefined)delete process.env.TWILIO_AUTH_TOKEN;else process.env.TWILIO_AUTH_TOKEN=oldSecret;}});
async function voice(server,route,data){const url='https://example.test'+route,secret='test-voice',signature=createHmac('sha1',secret).update(url+Object.keys(data).sort().map(k=>k+data[k]).join('')).digest('base64');return request(server,route,{method:'POST',body:new URLSearchParams(data).toString(),headers:{'x-twilio-signature':signature}});}
function voiceEnv(t){const oldBase=process.env.BASE_URL,oldSecret=process.env.TWILIO_AUTH_TOKEN;process.env.BASE_URL='https://example.test';process.env.TWILIO_AUTH_TOKEN='test-voice';t.after(()=>{if(oldBase===undefined)delete process.env.BASE_URL;else process.env.BASE_URL=oldBase;if(oldSecret===undefined)delete process.env.TWILIO_AUTH_TOKEN;else process.env.TWILIO_AUTH_TOKEN=oldSecret;});}
test('voice digits must belong to the current prompt nonce',async t=>{const {server,store}=fixture(t);voiceEnv(t);const call='CA'+'b'.repeat(32);await voice(server,'/voice/step',{CallSid:call});const r=await voice(server,'/voice/step?input=wrong',{CallSid:call,Digits:'123456'});assert.match(r.text,/אינה שייכת/);assert.equal(store.get('call',call).phase,'login-code');});
test('voice authenticates user code and PIN without storing the PIN',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),call='CA'+'c'.repeat(32);await voice(server,'/voice/step',{CallSid:call});let c=store.get('call',call);await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:u.user.code});c=store.get('call',call);const r=await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:u.pin});assert.equal(store.get('call',call).userId,u.user.id);assert.equal(store.get('call',call).pin,undefined);assert.doesNotMatch(r.text,/<Record/);});
test('late voice recording cannot attach to a new prompt',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),l=service.identity.login(u.user.code,u.pin),call='CA'+'d'.repeat(32);store.create('call','voice',{id:call,phase:'main',silence:0,token:l.token,recordNonce:'current'});const r=await voice(server,'/voice/step?record=old',{CallSid:call,RecordingUrl:'https://old.test/audio'});assert.match(r.text,/אינה שייכת/);assert.equal(store.list('voice-job').length,0);});
test('processing callbacks do not mistake provider wait for user silence',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),l=service.identity.login(u.user.code,u.pin),call='CA'+'e'.repeat(32);store.create('call','voice',{id:call,phase:'processing',silence:0,token:l.token});for(let i=0;i<8;i++){const r=await voice(server,'/voice/step',{CallSid:call});assert.match(r.text,/<Gather[^>]*timeout="1"/);assert.doesNotMatch(r.text,/Hangup/);}assert.equal(store.get('call',call).silence,0);});

test('member credentials cannot create an owner profile',async t=>{const {server,service}=fixture(t),u=enroll(service),login=service.identity.login(u.user.code,u.pin,'owner-test');const res=await request(server,'/api/admin/owner-profile',{method:'POST',token:login.token,body:{username:'owner.test',name:'שם'}});assert.equal(res.status,401);assert.equal(service.store.list('staff').length,0);});
test('bootstrap creates owner but authenticated owner session cannot bootstrap another',async t=>{const {server,service}=fixture(t),res=await request(server,'/api/admin/owner-profile',{method:'POST',token:admin,body:{username:'owner.test',name:'שם'}});assert.equal(res.status,200);assert.equal(res.body.result.role,'owner');const again=await request(server,'/api/admin/owner-profile',{method:'POST',token:admin,body:{username:'owner.two',name:'שם'}});assert.equal(again.status,400);assert.equal(service.store.list('staff').length,1);});
test('telephone menu exposes oversight only to explicitly authorized user',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),l=service.identity.login(u.user.code,u.pin),call='CA'+'f'.repeat(32);store.create('call','voice',{id:call,phase:'main',silence:0,token:l.token});let r=await voice(server,'/voice/step',{CallSid:call});assert.doesNotMatch(r.text,/לפיקוח/);service.oversight.grant(u.user.id,'owner');r=await voice(server,'/voice/step',{CallSid:call});assert.match(r.text,/לפיקוח/);const c=store.get('call',call);await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:'6'});assert.equal(store.get('call',call).phase,'oversight');});
test('oversight login cannot approve a contact through admin routes',async t=>{const {server,service}=fixture(t),u=enroll(service);service.oversight.grant(u.user.id,'owner');const l=service.identity.login(u.user.code,u.pin);const r=await request(server,'/api/admin/contacts',{method:'POST',token:l.token,body:{userId:u.user.id,name:'שם',email:'test@example.test'}});assert.equal(r.status,401);});
test('oversight HTTP blocking requires explicit confirmation',async t=>{const {server,service}=fixture(t),a=enroll(service),b=enroll(service,'987654321');service.oversight.grant(a.user.id,'owner');const l=service.identity.login(a.user.code,a.pin);const r=await request(server,'/api/oversight/status',{method:'POST',token:l.token,body:{code:b.user.code,active:false}});assert.equal(r.status,400);assert.equal(service.identity.user(b.user.id).active,true);});
test('installable manifest and both PNG icons are served with correct types',async t=>{const {server}=fixture(t),r=await request(server,'/manifest.webmanifest');assert.equal(r.status,200);assert.match(r.headers['Content-Type'],/manifest\+json/);assert.equal(r.body.display,'standalone');assert.equal(r.body.start_url,'/');for(const icon of r.body.icons){const response=await request(server,icon.src);assert.equal(response.status,200);assert.equal(response.headers['Content-Type'],'image/png');}});
test('home advertises install manifest and public offline shell',async t=>{const {server}=fixture(t),home=await request(server,'/'),sw=await request(server,'/sw.js'),logo=await request(server,'/brand-logo.png');assert.match(home.text,/rel="manifest"/);assert.match(home.text,/offline-ready/);assert.equal(sw.status,200);assert.match(sw.text,/SHELL_FILES/);assert.doesNotMatch(sw.text,/localStorage/);assert.equal(logo.status,200);});

test('private Codespaces manifest discovery includes authentication credentials',async t=>{const {server}=fixture(t),page=await request(server,'/');const tag=page.text.match(/<link\b[^>]*rel="manifest"[^>]*>/)?.[0];assert.ok(tag);assert.match(tag,/crossorigin="use-credentials"/);const href=tag.match(/href="([^"]+)"/)[1];const manifest=await request(server,href);assert.equal(manifest.status,200);assert.equal(manifest.body.scope,'/');assert.equal(manifest.body.display,'standalone');assert.equal((await request(server,manifest.body.start_url)).status,200);});
test('browser tab icon points at a served application PNG instead of a default host icon',async t=>{const {server}=fixture(t),page=await request(server,'/');const tag=page.text.match(/<link\b[^>]*rel="icon"[^>]*>/)?.[0];assert.ok(tag);const href=tag.match(/href="([^"]+)"/)[1],icon=await request(server,href);assert.equal(icon.status,200);assert.equal(icon.headers['Content-Type'],'image/png');assert.match(icon.text,/PNG/);});
test('voice lists paginate beyond six entries without assigning command digits to items',async t=>{const {server,service,store}=fixture(t);voiceEnv(t);const u=enroll(service),session=service.identity.login(u.user.code,u.pin),call='CA'+'f'.repeat(32);for(let i=0;i<8;i++)service.newConversation(u.user.id,'שיחה '+i);store.create('call','voice',{id:call,phase:'conversation-list',token:session.token,userId:u.user.id,silence:0});let r=await voice(server,'/voice/step',{CallSid:call});assert.match(r.text,/עמוד 1 מתוך 2/);assert.doesNotMatch(r.text,/שיחה [^<]*, הקישו [789]/);let c=store.get('call',call);r=await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:'0'});assert.match(r.text,/עמוד 2 מתוך 2/);c=store.get('call',call);const expected=store.list('conversation',u.user.id)[6];await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:'1'});assert.equal(store.get('call',call).conversationId,expected.id);});
test('voice save and exit remains available while listing items',async t=>{const {server,service,store}=fixture(t);voiceEnv(t);const u=enroll(service),session=service.identity.login(u.user.code,u.pin),call='CA'+'e'.repeat(32);for(let i=0;i<8;i++)service.newConversation(u.user.id,'שיחה '+i);store.create('call','voice',{id:call,phase:'conversation-list',token:session.token,userId:u.user.id,silence:0});await voice(server,'/voice/step',{CallSid:call});const c=store.get('call',call),r=await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:'7'});assert.match(r.text,/<Hangup\/>/);assert.equal(store.list('conversation',u.user.id).length,8);});
test('court selection page does not collide with exit and return commands',async t=>{const {server,service,store}=fixture(t);voiceEnv(t);const u=enroll(service),session=service.identity.login(u.user.code,u.pin),call='CA'+'d'.repeat(32);let draft=service.createDraft(u.user.id,false);draft=service.confirmProfile(draft.id,u.user.id,draft.revision);for(let i=0;i<8;i++)service.setDestination({name:'יעד בדיקה '+i,prisons:['בדיקה'],email:'test'+i+'@example.test',verifiedSource:'מקור בדיקה בלבד'},'owner');store.create('call','voice',{id:call,phase:'draft',draftId:draft.id,token:session.token,userId:u.user.id,silence:0});let r=await voice(server,'/voice/step',{CallSid:call});assert.match(r.text,/עמוד 1 מתוך 2/);let c=store.get('call',call);r=await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:'0'});assert.match(r.text,/עמוד 2 מתוך 2/);c=store.get('call',call);const expected=service.destinations().filter(t=>t.prisons.includes('בדיקה'))[6];await voice(server,'/voice/step?input='+c.inputNonce,{CallSid:call,Digits:'1'});assert.equal(service.draft(draft.id,u.user.id).court.id,expected.id);});
test('telephone-created draft persists across new authenticated call and appears in management',async t=>{const {server,service,store}=fixture(t);voiceEnv(t);const u=enroll(service);async function press(call,digit){const c=store.get('call',call);return voice(server,'/voice/step'+(digit?'?input='+c.inputNonce:''),{CallSid:call,...(digit?{Digits:digit}:{})});}async function login(call){await press(call);await press(call,u.user.code);await press(call,u.pin);await press(call);}const first='CA'+'1'.repeat(32);await login(first);await press(first,'1');await press(first);await press(first,'2');const draftId=store.get('call',first).draftId;assert.ok(draftId);await press(first);await press(first,'7');const second='CA'+'2'.repeat(32);await login(second);await press(second,'2');await press(second);await press(second,'1');await press(second);await press(second,'1');assert.equal(store.get('call',second).draftId,draftId);const management=await request(server,'/api/admin/drafts',{token:admin});assert.equal(management.status,200);assert.ok(management.body.items.some(d=>d.id===draftId));});

test('voice announces queued completion once before main menu',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),l=service.identity.login(u.user.code,u.pin),call='CA'+'1'.repeat(32);store.create('call','voice',{id:call,phase:'main',silence:0,token:l.token,speech:'הפנייה נשמרה למשרד.'});let r=await voice(server,'/voice/step',{CallSid:call});assert.match(r.text,/הפנייה נשמרה למשרד/);r=await voice(server,'/voice/step',{CallSid:call});assert.doesNotMatch(r.text,/הפנייה נשמרה למשרד/);});
test('revoked voice session exits rather than offering unusable menu',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),l=service.identity.login(u.user.code,u.pin),call='CA'+'2'.repeat(32);store.create('call','voice',{id:call,phase:'main',silence:0,token:l.token});service.identity.suspend(u.user.id,false,'owner');const r=await voice(server,'/voice/step',{CallSid:call});assert.match(r.text,/<Hangup/);assert.doesNotMatch(r.text,/<Gather/);});
test('approved family message can resume after provider was unavailable without reapproval',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const u=enroll(service),l=service.identity.login(u.user.code,u.pin),call='CA'+'3'.repeat(32),contact=service.approveContact(u.user.id,{name:'contact',email:'test@example.test'},'owner');let m=service.compose(u.user.id,contact.id,'בדיקה');m=service.approveMessage(m.id,u.user.id,true,m.revision);let sent=0;service.providers={supports:()=>true,familyMail:async()=>{sent++;return {status:'accepted_by_mail_server'};}};store.create('call','voice',{id:call,phase:'family-review',silence:0,token:l.token,messageId:m.id,contactId:contact.id,messagePresented:m.id,inputNonce:'retry'});await voice(server,'/voice/step?input=retry',{CallSid:call,Digits:'1'});assert.equal(sent,0);const replay=store.get('call',call);assert.equal(replay.messagePresented,m.id+'@'+m.revision);await voice(server,'/voice/step?input='+replay.inputNonce,{CallSid:call,Digits:'1'});await new Promise(resolve=>setImmediate(resolve));assert.equal(sent,1);assert.equal(store.get('message',m.id).status,'accepted_by_mail_server');});
test('late transcription cannot answer a different draft question',async t=>{const {server,store,service}=fixture(t);voiceEnv(t);const saved={fetch:global.fetch,key:process.env.OPENAI_API_KEY,sid:process.env.TWILIO_ACCOUNT_SID};t.after(()=>{global.fetch=saved.fetch;for(const [k,v] of [['OPENAI_API_KEY',saved.key],['TWILIO_ACCOUNT_SID',saved.sid]])if(v===undefined)delete process.env[k];else process.env[k]=v;});process.env.OPENAI_API_KEY='test-only';process.env.TWILIO_ACCOUNT_SID='AC'+'a'.repeat(32);let complete;global.fetch=async url=>String(url).includes('api.twilio.com')?new Response(new Uint8Array([1,2,3])):new Promise(resolve=>{complete=()=>resolve(new Response(JSON.stringify({text:'תשובה לשאלה הישנה'})));});const u=enroll(service),l=service.identity.login(u.user.code,u.pin);let d=service.createDraft(u.user.id,false);d=service.confirmProfile(d.id,u.user.id,d.revision);const target=service.setDestination({name:'test',prisons:['בדיקה'],email:'x@example.test',verifiedSource:'test'},'owner');d=service.chooseCourt(d.id,u.user.id,target.id,d.revision);const call='CA'+'4'.repeat(32);store.create('call','voice',{id:call,phase:'draft',silence:0,token:l.token,draftId:d.id,recordNonce:'record'});await voice(server,'/voice/step?record=record',{CallSid:call,RecordingSid:'RE'+'b'.repeat(32),RecordingUrl:'https://api.twilio.com/2010-04-01/Accounts/'+process.env.TWILIO_ACCOUNT_SID+'/Recordings/RE'+'b'.repeat(32)});for(let i=0;i<20&&!complete;i++)await new Promise(resolve=>setImmediate(resolve));assert.ok(complete);d=service.answer(d.id,u.user.id,'תשובה שאושרה במקביל',d.revision);d=service.confirmAnswer(d.id,u.user.id,true,d.revision);complete();for(let i=0;i<20&&store.get('call',call).phase==='processing';i++)await new Promise(resolve=>setImmediate(resolve));assert.equal(store.get('draft',d.id).pending,null);assert.equal(store.get('draft',d.id).revision,d.revision);});
test('court directory is owner-only, opt-in, and binds the saved number to its source',async t=>{
 const {server,service}=fixture(t),url='/api/admin/court-faxes';
 assert.notEqual((await request(server,url)).status,200);
 const staff=service.staff.create('test','support','owner');
 const {token}=service.staff.login(staff.id,staff.password);
 assert.equal((await request(server,url,{token})).status,403);
 const {items}= (await request(server,url,{token:admin})).body;
 assert.equal(items.length,134);
 assert.equal(new Set(items.map(x=>x.source)).size,134);
 assert.ok(items.every(x=>/^074\d{7}$/.test(x.fax)&&x.source.startsWith('https://www.gov.il/he/government-service-branches/')));
 assert.equal(items.filter(x=>x.name.includes('מחוזי')).length,6);
 const {name,source}=items.find(x=>x.name.includes('מחוזי')&&x.name.includes('חיפה'));
 const save=body=>request(server,'/api/admin/destinations',{method:'POST',token:admin,body});
 const prisons=['בדיקה'];
 for(const body of [{source,prisons},{source,confirmed:true,prisons:[]},{source:'invalid',confirmed:true,prisons}])
  assert.equal((await save(body)).status,400);
 assert.equal(service.destinations().length,0);
 const {item}= (await save({source,confirmed:true,prisons,fax:'0000000000',name:'wrong'})).body;
 assert.equal(item.name,name);assert.equal(item.fax,'0747937807');assert.equal(item.verifiedSource,source);
 assert.equal(service.destinations().length,1);
});
test('only owner sees the enabled fax trial and credentials stay on server',async t=>{
 const {server,service}=fixture(t);
 const keys={ICTFAX_TRIAL_ENABLED:'yes',ICTFAX_TRIAL_ID:'testcase',ICTFAX_TRIAL_NUMBER:'+12025550100',ICTFAX_API_URL:'https://test.invalid/api',ICTFAX_ACCOUNT_ID:'2',ICTFAX_API_TOKEN:'test-secret-only'};
 for(const key of Object.keys(keys)){
  const before=process.env[key];
  t.after(()=>{if(before===undefined)delete process.env[key];else process.env[key]=before;});
 }
 const url='/api/admin/fax-trial';
 process.env.ICTFAX_TRIAL_ENABLED='no';
 assert.equal((await request(server,url,{token:admin})).status,409);
 Object.assign(process.env,keys);
 const support=service.staff.create('test','support','owner');
 const {token}=service.staff.login(support.id,support.password);
 assert.equal((await request(server,url,{token})).status,403);
 const trial=await request(server,url,{token:admin});
 assert.equal(trial.body.status,'ready');assert.doesNotMatch(trial.text,/test-secret-only|test\.invalid/);
 assert.equal((await request(server,url+'/send',{method:'POST',token:admin,body:{confirmed:true}})).status,400);
 assert.equal(service.store.list('fax-trial').length,0);
});
test('owner can grant one active regular caller a revocable one day voice test',async t=>{
 const {service,server,store}=fixture(t),p=enroll(service),u=enroll(service,'987654321'),v=enroll(service,'123456780');
 const old=process.env.YEMOT_AUDIO_PILOT_CODE;
 t.after(()=>{if(old===undefined)delete process.env.YEMOT_AUDIO_PILOT_CODE;else process.env.YEMOT_AUDIO_PILOT_CODE=old;});
 process.env.YEMOT_AUDIO_PILOT_CODE=p.user.code;
 const set=(a,body,token=admin)=>request(server,'/api/admin/users/'+a.user.id+'/voice-test',{method:'POST',token,body});
 const grant={enable:true,confirmed:true};
 const support=service.staff.create('test','support','owner');
 assert.equal((await set(u,grant,service.staff.login(support.id,support.password).token)).status,403);
 assert.equal((await set(p,grant)).status,400);
 assert.equal((await set(u,{enable:true})).status,400);
 const now=Date.now();
 assert.equal((await set(u,grant)).status,200);
 const profile=(await request(server,'/api/admin/users/'+u.user.id,{token:admin})).body;
 assert.ok(profile.voiceTest.until>=now+86400000&&profile.voiceTest.until<=Date.now()+86400000);
 assert.equal(profile.voiceTest.pilot,undefined);
 assert.equal((await set(v,grant)).status,400);
 assert.equal((await set(u,{enable:false,confirmed:true,revision:profile.voiceTest.revision})).status,200);
 const account=store.get('user',v.user.id);store.put('user',{...account,trialUntil:1});
 assert.equal((await set(v,grant)).status,400);
});
test('consolidated readiness rejects non-owner, missing prerequisites and caller overrides',async t=>{
 const {server,service,store}=fixture(t);
 const staff=service.staff.create('test','support','owner');
 const {token}=service.staff.login(staff.id,staff.password);
 const route='/api/admin/line-access';
 for(const method of ['POST','GET'])assert.equal((await request(server,route,{method,token})).status,403);
 const response=await request(server,route,{token:admin});
 assert.equal(response.status,200);
 assert.equal(response.body.regular,0);
 for(const key of ['members','mail','fax','pilot']){
  const body={key,enable:true,confirmed:true,revision:0};
  assert.equal((await request(server,route,{token:admin,method:'POST',body})).status,400);
 }
 assert.equal(store.list('line-access').length,0);
});
test('owner readiness includes court coverage without leaking it to staff or duplicating a destination',async t=>{
 const {service,server}=fixture(t);
 const {user}=enroll(service);
 const owner=path=>request(server,'/api/admin/'+path,{token:admin});
 const account='users/'+user.id;
 assert.deepEqual((await owner(account)).body.courtNames,[]);
 const {source,name}=(await owner('court-faxes')).body.items[0];
 const save=()=>request(server,'/api/admin/destinations',{token:admin,method:'POST',body:{source,prisons:[user.prison],confirmed:true}});
 assert.equal((await save()).status,200);assert.equal((await save()).status,409);
 assert.deepEqual((await owner(account)).body.courtNames,[name]);
 assert.equal((await owner('status')).body.lineAccess.missingCourt,0);
 const staff=service.staff.create('test','support','owner');
 const {token}=service.staff.login(staff.id,staff.password);
 assert.equal((await request(server,'/api/admin/status',{token})).body.lineAccess,undefined);
});

test('personal mail grant is owner only and cannot be activated without speech',async t=>{
 const before=process.env.YEMOT_AUDIO_PILOT_CODE;
 t.after(()=>{if(before===undefined)delete process.env.YEMOT_AUDIO_PILOT_CODE;else process.env.YEMOT_AUDIO_PILOT_CODE=before;});
 process.env.YEMOT_AUDIO_PILOT_CODE='000000';
 const {server,service,store}=fixture(t);
 const {user}=enroll(service);
 const staff=service.staff.create('test','support','owner');
 const {token}=service.staff.login(staff.id,staff.password);
 const body={key:'memberMail',userId:user.id,revision:0,confirmed:true,enable:true};
 const post=token=>request(server,'/api/admin/line-access',{method:'POST',body,token});
 assert.equal((await post(token)).status,403);
 assert.equal((await post(admin)).status,400);
 assert.equal(store.list('member-mail').length,0);
 const profile=await request(server,'/api/admin/users/'+user.id,{token:admin});
 assert.equal(profile.body.memberMail.enabled,false);
 assert.match(profile.body.memberMail.reason,/דיבור/);
});

test('owner can correct oversight without losing free membership or the voice grant',async t=>{
 const old=process.env.YEMOT_AUDIO_PILOT_CODE;
 t.after(()=>{if(old===undefined)delete process.env.YEMOT_AUDIO_PILOT_CODE;else process.env.YEMOT_AUDIO_PILOT_CODE=old;});
 process.env.YEMOT_AUDIO_PILOT_CODE='000000';
 const {server,store,service}=fixture(t),{user,pin}=enroll(service),id=user.id;
 const profile=async()=> (await request(server,'/api/admin/users/'+id,{token:admin})).body;
 store.create('voice-test','staff',{id:'single',userId:id,pilot:'000000',until:Date.now()+60000});
 service.oversight.grant(id,'owner');
 const login=service.identity.login(user.code,pin);
 const p=await profile();
 assert.equal(p.subscription,'free');assert.match(p.memberMail.reason,/פיקוח/);
 const staff=service.staff.create('test','support','owner');
 const post=(token,over={})=>request(server,'/api/admin/oversight/revoke',{token,method:'POST',body:{userId:id,revision:p.user.revision,confirmed:true,...over}});
 assert.equal((await post(service.staff.login(staff.id,staff.password).token)).status,403);
 assert.equal((await post(admin,{confirmed:false})).status,400);
 assert.equal((await post(admin,{revision:p.user.revision-1})).status,400);
 assert.ok(service.identity.authenticate(login.token).user.oversight);
 assert.equal((await post(admin)).status,200);
 assert.throws(()=>service.identity.authenticate(login.token));
 assert.throws(()=>service.oversight.summary(id));
 const after=await profile();
 assert.equal(after.subscription,'free');assert.equal(after.user.oversight,false);
 assert.ok(after.voiceTest.until>Date.now());assert.doesNotMatch(after.memberMail.reason,/פיקוח|מינוי פעיל/);
 assert.equal((await post(admin)).status,400);
});

test('combined line requires owner, current oversight, fresh revision and explicit confirmation',async t=>{
 const {server,service,store}=fixture(t),{user,pin}=enroll(service);
 const staff=service.staff.create('test','support','owner');
 const post=(token,enable,revision,confirmed=true)=>request(server,'/api/admin/oversight/member',{token,method:'POST',body:{userId:user.id,revision,enable,confirmed}});
 assert.equal((await post(admin,true,1)).status,400);
 service.oversight.grant(user.id,'owner');
 const session=service.identity.login(user.code,pin);
 assert.equal((await post(service.staff.login(staff.id,staff.password).token,true,2)).status,403);
 assert.equal((await post(admin,true,2,false)).status,400);
 assert.equal((await post(admin,true,1)).status,400);
 assert.equal((await post(admin,true,2)).status,200);
 assert.throws(()=>service.identity.authenticate(session.token));
 assert.equal(store.get('user',user.id).combinedLine,true);
 assert.equal((await post(admin,false,3)).status,200);
 assert.equal(store.get('user',user.id).combinedLine,false);
 assert.equal(store.get('user',user.id).oversight,true);
});

test('line activity is owner only and never renews a staff session',async t=>{
 const {server,service,store}=fixture(t);
 const route='/api/admin/line-activity';
 const journal='/api/admin/line-history';
 store.create('line-journal','owner',{entered:Date.now(),number:'0500000000',signedIn:false});
 assert.equal((await request(server,journal,{token:admin})).body.items[0].number,'0500000000');
 assert.equal((await request(server,journal,{token:admin,method:'POST',body:{}})).status,405);
 const response=await request(server,route,{token:admin});
 assert.equal(response.status,200);
 assert.equal(response.body.activity.active,0);
 assert.equal(response.body.activity.users,0);
 assert.equal((await request(server,route,{method:'POST',token:admin,body:{}})).status,405);
 const support=service.staff.create('support','support','owner');
 const {token}=service.staff.login(support.id,support.password);
 const session=store.list('staff-token')[0];
 const expiresAt=Date.now()+60000;
 store.put('staff-token',{...session,expiresAt});
 assert.equal((await request(server,route,{token})).status,403);
 assert.equal(store.get('staff-token',session.id).expiresAt,expiresAt);
 assert.equal((await request(server,journal,{token})).status,403);
});
