import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {Readable} from 'node:stream';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
import {createMirkamServer} from '../../src/mirkam/http.js';
const master='c'.repeat(64);process.env.MIRKAM_ADMIN_TOKEN=master;
function fixture(t){const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mirkam-access-')),store=new Store(dir),service=new Mirkam(store),server=createMirkamServer(service);t.after(()=>{server.close();store.close();fs.rmSync(dir,{recursive:true,force:true});});return {store,service,server};}
function request(server,route,method='GET',token='',body={}){return new Promise(resolve=>{const req=Readable.from(method==='GET'?[]:[JSON.stringify(body)]);req.url=route;req.method=method;req.headers={host:'example.test',authorization:'Bearer '+token};req.socket={remoteAddress:'127.0.0.1'};const res={status:200,headers:{},setHeader(k,v){this.headers[k]=v;},writeHead(s,h){this.status=s;Object.assign(this.headers,h);this.headersSent=true;},end(data=''){let body;try{body=JSON.parse(String(data));}catch{}resolve({status:this.status,body,headers:this.headers});}};server.emit('request',req,res);});}

import {ui,json} from './ui-harness.js';
function enrolled(service,identity){return service.identity.register({name:'בדיקה '+identity,identity,prison:'מקום',prisonerNumber:identity},'owner').user;}
for(const role of ['owner','support','billing','anonymous'])test(`user dossier scopes data and permissions for ${role}`,async t=>{
 const {server,service,store}=fixture(t);const a=enrolled(service,'123456789'),b=enrolled(service,'123456788');
 for(const kind of ['contact','ticket','draft','message','conversation','delivery']){store.create(kind,a.id,{name:'A',text:'A'});store.create(kind,b.id,{name:'B',text:'B'});}
 let token=role==='owner'?master:'';if(['support','billing'].includes(role)){const staff=service.staff.create('test',role,'owner');token=service.staff.login(staff.id,staff.password).token;}
 const r=await request(server,'/api/admin/users/'+a.id,'GET',token);
 if(['billing','anonymous'].includes(role)){assert.equal(r.status,role==='anonymous'?401:403);assert.equal(r.body.user,undefined);return;}
 assert.equal(r.status,200);assert.equal(r.body.user.id,a.id);for(const key of ['code','pin','pinSalt','pinHash'])assert.equal(r.body.user[key],undefined);
 for(const key of ['contacts','tickets']){assert.equal(r.body[key].length,1);assert.equal(r.body[key][0].owner,a.id);}
 for(const key of ['drafts','messages','conversations','deliveries']){if(role==='support')assert.equal(r.body[key],undefined);else{assert.equal(r.body[key].length,1);assert.equal(r.body[key][0].owner,a.id);}}
});
for(const role of ['owner','support','billing','anonymous'])test(`contact approval uses selected account path for ${role}`,async t=>{
 const {server,service,store}=fixture(t);const a=enrolled(service,'123456789'),b=enrolled(service,'123456788');let token=role==='owner'?master:'';
 if(['support','billing'].includes(role)){const staff=service.staff.create('test',role,'owner');token=service.staff.login(staff.id,staff.password).token;}
 const r=await request(server,'/api/admin/users/'+a.id+'/contacts','POST',token,{name:'contact',email:'contact@example.test',userId:b.id});
 assert.equal(r.status,role==='anonymous'?401:role==='billing'?403:200);assert.equal(store.list('contact',b.id).length,0);assert.equal(store.list('contact',a.id).length,['owner','support'].includes(role)?1:0);
});
test('unknown account dossier returns 404',async t=>{const {server}=fixture(t);assert.equal((await request(server,'/api/admin/users/11111111-1111-1111-1111-111111111111','GET',master)).status,404);});
const users=[{id:'a',name:'אלף',identity:'123456789',prisonerNumber:'101',prison:'מקום א',active:true},{id:'b',name:'בית',identity:'123456788',prisonerNumber:'202',prison:'מקום ב',active:true}];
async function client(extra={}){const calls=[];const u=ui(async(url,o)=>{calls.push({url,o});if(url==='/api/staff-login')return json({ok:true,token:'session',role:'owner'});if(url==='/api/admin/logout')return json({ok:true});if(url==='/api/admin/users')return json({ok:true,items:users});if(url.endsWith('/contacts'))return json({ok:true,item:{}});if(url==='/api/admin/users/a')return json({ok:true,user:users[0],phonebook:{revision:0,enabled:false,entries:[]},...extra,drafts:[],messages:[],conversations:[],contacts:[],tickets:[]});if(url==='/api/admin/line')return json({ok:true,branches:[]});throw Error('Unexpected '+url);});await u.submit('staff-login-form');return {u,calls};}
const find=(u,text)=>u.all.find(n=>n.tag==='button'&&n.textContent===text);
test('two module choices lead to their own workspace and keep drawer closed',async()=>{const {u}=await client();const choices=u.ids.get('admin-pane').children.find(n=>n.className==='module-picker');assert.equal(choices.children.length,2);await choices.children[0].onclick();assert.equal(u.ids.get('shell-title').textContent,'מערכת הקו');assert.equal(u.ids.get('suite-sidebar').hidden,true);await u.click('shell-home');const again=u.ids.get('admin-pane').children.find(n=>n.className==='module-picker');await again.children[1].onclick();assert.equal(u.ids.get('shell-title').textContent,'ניהול המערכת');assert.match(u.text('admin-pane'),/חיפוש/);});
test('drawer has accessible open and close state',async()=>{const {u}=await client();await u.click('admin-users');u.click('menu-toggle');assert.equal(u.ids.get('suite-sidebar').hidden,false);assert.equal(u.ids.get('menu-toggle').attrs['aria-expanded'],'true');u.click('menu-close');assert.equal(u.ids.get('suite-sidebar').hidden,true);assert.equal(u.ids.get('menu-toggle').attrs['aria-expanded'],'false');});
for(const query of ['אלף','101','123456789','מקום א'])test(`search filters selected user by ${query}`,async()=>{const {u}=await client();await u.click('admin-users');const search=u.all.find(n=>n.type==='search');search.value=query;search.oninput();const result=u.all.find(n=>n.className==='user-results');assert.equal(result.children.length,1);assert.equal(result.children[0].children[0].textContent,'אלף');});
test('opening user hides other accounts and contact form cannot ask for account ID',async()=>{const {u,calls}=await client();await u.click('admin-users');await u.all.find(n=>n.className==='user-row').onclick();assert.ok(!u.text('admin-pane').includes('מקום ב'));await find(u,'אנשי קשר').onclick();await find(u,'הוספת איש קשר ואישורו').onclick();assert.ok(!u.text('admin-pane').includes('מזהה החשבון'));const email=u.all.find(n=>n.type==='email');assert.equal(email.dir,'ltr');email.value='test@example.test';await find(u,'שמירה').onclick();assert.equal(calls.find(c=>c.o.method==='POST'&&c.url.includes('/contacts')).url,'/api/admin/users/a/contacts');});

test('logout clears landing layout so subsequent login errors are visible',async()=>{const {u}=await client();assert.equal(u.context.document.body.classList.contains('module-home'),true);await u.click('admin-logout');assert.equal(u.context.document.body.classList.contains('module-home'),false);assert.equal(u.ids.get('staff-gate').hidden,false);});
test('search reports no matches, submit works, and clearing restores users',async()=>{const {u}=await client();await u.click('admin-users');const search=u.all.find(n=>n.type==='search'),summary=u.all.find(n=>n.className==='search-summary'),form=u.all.find(n=>n.className==='user-search'),results=u.all.find(n=>n.className==='user-results');search.value='לא קיים';form.onsubmit({preventDefault(){}});assert.match(summary.textContent,/לא נמצאו משתמשים/);assert.equal(results.children.length,1);search.value='אלף';search.oninput();assert.match(summary.textContent,/נמצאו 1 תוצאות/);search.value='';search.onsearch();assert.equal(results.children.length,2);assert.match(summary.textContent,/מוצגים 2 משתמשים/);});
test('web update screen explains refresh without reinstalling',async()=>{const {u}=await client();await u.click('admin-users');await u.click('software-updates');assert.match(u.text('admin-pane'),/אין צורך להתקין מחדש/);assert.ok(find(u,'רענון לגרסה שבשרת'));});
test('owner mail workflow requires approval, stores receipt, prevents duplicate send',async t=>{
 const {server,service,store}=fixture(t);const u=enrolled(service,'123456789');const c=service.approveContact(u.id,{name:'בדיקה',email:'mail@example.test'},'owner');let sent=0;
 service.providers={supports:()=>true,familyMail:async args=>{sent++;assert.equal(args.to,c.email);return {status:'accepted_by_mail_server',messageId:'test',inboxVerified:false};}};
 const base='/api/admin/users/'+u.id+'/messages';let r=await request(server,base,'POST',master,{contactId:c.id,text:'test'});assert.equal(r.status,200);let m=r.body.item;assert.equal(m.status,'review');
 r=await request(server,base+'/'+m.id+'/send','POST',master,{revision:m.revision});assert.notEqual(r.status,200);assert.equal(sent,0);
 r=await request(server,base+'/'+m.id+'/approve','POST',master,{accept:true,revision:m.revision});assert.equal(r.status,200);m=r.body.item;
 r=await request(server,base+'/'+m.id+'/send','POST',master,{revision:m.revision});assert.equal(r.status,200);assert.equal(r.body.item.status,'accepted_by_mail_server');assert.equal(store.list('message',u.id).length,1);
 r=await request(server,base+'/'+m.id+'/send','POST',master,{revision:m.revision});assert.notEqual(r.status,200);assert.equal(sent,1);
});
for(const role of ['support','billing','anonymous'])test(`admin message actions denied for ${role}`,async t=>{const {server,service,store}=fixture(t);const u=enrolled(service,'123456789');let token='';if(role!=='anonymous'){const s=service.staff.create('test',role,'owner');token=service.staff.login(s.id,s.password).token;}for(const suffix of ['', '/11111111-1111-1111-1111-111111111111/approve','/11111111-1111-1111-1111-111111111111/send']){const r=await request(server,'/api/admin/users/'+u.id+'/messages'+suffix,'POST',token,{});assert.equal(r.status,role==='anonymous'?401:403);}assert.equal(store.list('message',u.id).length,0);});
test('admin message workflow cannot cross account boundaries or retry uncertain delivery',async t=>{const {server,service,store}=fixture(t);const u=enrolled(service,'123456789'),other=enrolled(service,'123456788'),c=service.approveContact(u.id,{name:'test',email:'mail@example.test'},'owner');const base='/api/admin/users/';let r=await request(server,base+other.id+'/messages','POST',master,{contactId:c.id,text:'test'});assert.notEqual(r.status,200);let m=service.compose(u.id,c.id,'test');r=await request(server,base+other.id+'/messages/'+m.id+'/approve','POST',master,{accept:true,revision:m.revision});assert.notEqual(r.status,200);m=service.approveMessage(m.id,u.id,true,m.revision);let sent=0;service.providers={supports:()=>true,familyMail:async()=>{sent++;throw Error('timeout');}};for(let i=0;i<2;i++){r=await request(server,base+u.id+'/messages/'+m.id+'/send','POST',master,{revision:m.revision});assert.notEqual(r.status,200);}assert.equal(sent,1);assert.equal(store.get('message',m.id).status,'delivery_unknown');});
test('admin mail review shows recipient and requires separate approval and send',async()=>{let status='review';const calls=[];const contact={id:'c',name:'contact',email:'mail@example.test',active:true,approved:true};const u=ui(async(url,o)=>{calls.push(url);if(url==='/api/staff-login')return json({ok:true,token:'s',role:'owner'});if(url==='/api/admin/users/a')return json({ok:true,user:users[0],contacts:[contact],messages:[]});if(url.endsWith('/approve'))status='approved';if(url.endsWith('/send'))status='accepted_by_mail_server';return json({ok:true,item:{id:'m',text:'test',status,revision:1}});});await u.submit('staff-login-form');await import('node:vm').then(vm=>vm.default.runInContext("openUser('a','messages')",u.context));await find(u,'כתיבת הודעה').onclick();const select=u.all.find(n=>n.tag==='select');select.value='c';u.all.find(n=>n.tag==='textarea').value='test';await find(u,'בדיקה לפני שליחה').onclick();assert.match(u.text('admin-pane'),/mail@example.test/);assert.equal(calls.some(x=>x.endsWith('/send')),false);await find(u,'אישור התוכן והנמען').onclick();assert.equal(calls.some(x=>x.endsWith('/send')),false);await find(u,'שליחת המייל').onclick();assert.match(u.text('admin-pane'),/הגעה לתיבה טרם אומתה/);});
test('blocking revokes sessions and preserves records, unblocking requires a new login',async t=>{const {server,service,store}=fixture(t);const registration=service.identity.register({name:'test',identity:'123456789',prisonerNumber:'1',prison:'test'},'owner'),u=registration.user;const token=service.identity.login(u.code,registration.pin).token;store.create('ticket',u.id,{text:'preserve'});const base='/api/admin/users/'+u.id;let r=await request(server,base+'/status','POST',master,{active:false});assert.equal(r.status,200);assert.throws(()=>service.identity.authenticate(token));assert.throws(()=>service.identity.login(u.code,registration.pin));assert.equal(store.list('ticket',u.id).length,1);r=await request(server,base+'/status','POST',master,{active:true});assert.equal(r.status,200);assert.throws(()=>service.identity.authenticate(token));assert.ok(service.identity.login(u.code,registration.pin).token);});
for(const role of ['owner','support','billing','anonymous'])test(`account code reveal permissions ${role}`,async t=>{const {server,service}=fixture(t);const u=enrolled(service,'123456789');let token=role==='owner'?master:'';if(['support','billing'].includes(role)){const s=service.staff.create('test',role,'owner');token=service.staff.login(s.id,s.password).token;}const r=await request(server,'/api/admin/users/'+u.id+'/code','GET',token);assert.equal(r.status,role==='anonymous'?401:role==='billing'?403:200);if(r.status===200){assert.equal(r.body.code,u.code);assert.deepEqual(Object.keys(r.body).sort(),['code','ok']);}});
test('block cancellation makes no status request and code reveal does not invent a PIN',async()=>{const {u,calls}=await client();await u.click('admin-users');await u.all.find(n=>n.className==='user-row').onclick();u.window.confirm=()=>false;await find(u,'חסימת משתמש').onclick();assert.equal(calls.some(c=>c.url.endsWith('/status')),false);await import('node:vm').then(vm=>vm.default.runInContext("showCredentials('test',{code:'000123'})",u.context));await find(u,'הצגת פרטי הכניסה').onclick();assert.match(u.text('admin-pane'),/000123/);assert.ok(!u.text('admin-pane').includes('undefined'));});

test('owner alone manages VIP per user, confirms destinations and can revoke',async t=>{
 const {server,service}=fixture(t),a=enrolled(service,'123456789'),b=enrolled(service,'123456788');
 const url='/api/admin/users/'+a.id,post=(body,token=master)=>request(server,url+'/phonebook','POST',token,body);
 const grant={action:'grant',confirm:true,revision:0};
 for(const role of ['support','billing']){
   const staff=service.staff.create('staff',role,'owner'),token=service.staff.login(staff.id,staff.password).token;
   assert.equal((await post(grant,token)).status,403);
   assert.equal((await request(server,url,'GET',token)).body.phonebook,undefined);
 }
 assert.notEqual((await post({...grant,confirm:false})).status,200);
 assert.equal((await post(grant)).status,200);
 const assign={action:'assign',confirm:true,digit:'1',name:'מאיה',phone:'050-000-0000',revision:1};
 for(const extra of [{digit:'7'},{digit:'8'},{phone:'0772618617'},{phone:'025364266'},{phone:'*123'},{name:'א&go_to_folder=1'},{confirm:false}]){
   assert.notEqual((await post({...assign,...extra})).status,200);
 }
 assert.equal((await post(assign)).status,200);
 assert.equal((await post(assign)).status,409);
 assert.equal((await request(server,url,'GET',master)).body.phonebook.entries[0].phone,'0500000000');
 assert.equal((await request(server,'/api/admin/users/'+b.id,'GET',master)).body.phonebook.enabled,false);
 assert.equal((await post({action:'revoke',revision:2})).body.phonebook.entries.length,0);
});
test('owner can reach phonebook from selected dossier',async()=>{
 const {u}=await client();await u.click('admin-users');await u.all.find(n=>n.className==='user-row').onclick();
 await find(u,'ספר טלפונים').onclick();
 assert.match(u.text('admin-pane'),/אישור VIP/);
});
test('owner confirms recurring calls without sending a caller-supplied number',async()=>{
 const {u,calls}=await client({canOfferDirect:true,phonebook:{revision:2,enabled:true,entries:[{digit:'3',name:'מאיה',phone:'0500000000'}]}});
 await u.click('admin-users');await u.all.find(n=>n.className==='user-row').onclick();
 await find(u,'ספר טלפונים').onclick();
 await find(u,'אישור חיוג קבוע').onclick();
 const post=calls.find(c=>c.url.endsWith('/phonebook'));
 assert.deepEqual(JSON.parse(post.o.body),{action:'allowRecurring',digit:'3',confirm:true,authorized:true,revision:2});
});
