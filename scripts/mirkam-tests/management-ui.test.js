import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {ui,json} from './ui-harness.js';
import {BRANCHES} from '../../src/mirkam/workflow.js';
const pages={owner:['admin-users','admin-status','admin-tickets','suite-line','suite-chats','suite-documents','suite-family'],support:['admin-users','admin-status','admin-tickets'],billing:['admin-status']};
const text=n=>[n.textContent,...n.children.map(text)].join(' ');
const cases=['empty','populated','unauthorized','forbidden','server-error','non-json','network','expired-inflight'];
for(const [role,ids] of Object.entries(pages))for(const id of ids)for(const scenario of cases)test(`${role} ${id}: ${scenario}`,async()=>{
 const waiting=[];let calls=0;
 const payload={ok:true,items:scenario==='populated'?[{id:'test',name:'fixture',text:'fixture',status:'open',answers:{subject:'fixture'},messages:[{text:'fixture'}]}]:[],branches:BRANCHES,aiConfigured:scenario==='populated',emailConfigured:scenario==='populated',voiceConfigured:scenario==='populated',faxConfigured:false,paymentConfigured:false,liveVerified:false};
 const u=ui(async(url,options)=>{
  if(url==='/api/staff-login')return json({ok:true,token:'session',role});
  calls++;assert.equal(options.headers.Authorization,'Bearer session');assert.equal(options.method,'GET');assert.match(url,/^\/api\/admin\//);
  if(scenario==='expired-inflight')return new Promise(r=>{waiting.push(r);});
  if(scenario==='network')throw new TypeError('network');
  if(scenario==='non-json')return new Response('<html>proxy error</html>',{status:502,headers:{'content-type':'text/html'}});
  const status={unauthorized:401,forbidden:403,'server-error':500}[scenario];
  return status?json({ok:false,error:'test failure'},status):json(payload);
 });
 await u.submit('staff-login-form');const pending=u.click(id);
 if(scenario==='expired-inflight'){vm.runInContext('lockManagement()',u.context);for(const resolve of waiting)resolve(json(payload));}
 await pending;assert.equal(calls,id==='suite-family'?2:1);assert.equal(u.ids.get('login').hidden,true);assert.equal(u.ids.get('workspace').hidden,true);
 const content=text(u.ids.get('admin-pane'));
 if(['unauthorized','expired-inflight'].includes(scenario)){
  assert.equal(u.ids.get('admin').hidden,true);assert.equal(u.ids.get('staff-gate').hidden,false);assert.equal(u.ids.get('admin-pane').children.length,0);
 }else if(['forbidden','server-error','non-json','network'].includes(scenario)){
  assert.ok(u.ids.get('status').textContent);assert.ok(!content.includes('fixture'));assert.ok(!u.ids.get('status').textContent.includes('Codespaces'));
 }else{
  assert.equal(u.ids.get('admin').hidden,false);assert.ok(content.length>0);
  if(id==='admin-status'){assert.match(content,/AI/);assert.match(content,/פקס/);assert.match(content,/אינה בדיקת/);assert.match(content,scenario==='populated'?/הגדרות קיימות/:/לא מוגדר/);}
  else if(id==='suite-line'){for(const branch of BRANCHES)assert.ok(content.includes(branch.title));assert.match(content,/ללא צורך|אינו מחייב/);}
  else if(scenario==='populated')assert.match(content,/fixture/);
  else assert.match(content,/אין|עדיין/);
 }
 assert.equal(u.ids.get('staff-password').value,'');
});
for(const role of ['support','billing'])for(const id of ['suite-line','suite-chats','suite-documents','suite-family','admin-destinations','admin-announcement'])test(`${role} cannot invoke hidden owner control ${id}`,async()=>{
 let calls=0;const u=ui(async url=>{if(url==='/api/staff-login')return json({ok:true,token:'session',role});calls++;return json({ok:true,items:[]});});
 await u.submit('staff-login-form');await u.click(id);assert.equal(calls,0);assert.match(u.ids.get('status').textContent,/אין הרשאה/);
});
test('login offers exactly two workspaces and hides the navigation drawer',async()=>{
 const u=ui(async()=>json({ok:true,token:'session',role:'owner'}));await u.submit('staff-login-form');const cards=u.ids.get('admin-pane').children.find(n=>n.className==='module-picker');assert.equal(cards.children.length,2);assert.deepEqual(cards.children.map(n=>n.textContent),['מערכת הקו','ניהול המערכת']);assert.equal(u.ids.get('suite-sidebar').hidden,true);
});

test('owner can inspect recent disconnects from management without opening a terminal',async()=>{
 const u=ui(async url=>url==='/api/staff-login'?json({ok:true,token:'session',role:'owner'}):url==='/api/admin/voice-health'?json({ok:true,recent:[{durationSeconds:303,reason:'remote-disconnect',stage:'speech-play',generalCause:16,gcCause:0,dropError:0,scheduledDropSeconds:300}]}):json({ok:true}));
 await u.submit('staff-login-form');await u.click('admin-status');
 const button=u.ids.get('admin-pane').children.find(n=>n.textContent==='בדיקת ניתוקים אחרונים');assert.ok(button);await button.onclick();
 const content=text(u.ids.get('admin-pane'));assert.match(content,/5 דקות ו־3 שניות/);assert.match(content,/השמעה/);assert.match(content,/300 שניות/);
});

test('owner can enable and revoke family email for one dossier only',async()=>{
 const user={id:'abc',name:'משתמש',prison:'בדיקה',active:true};
 let enabled=false,revision=0;
 const u=ui(async(url,options)=>{
  if(url==='/api/staff-login')return json({ok:true,token:'session',role:'owner'});
  if(url==='/api/admin/users')return json({ok:true,items:[user]});
  if(url==='/api/admin/users/abc')return json({ok:true,user,memberMail:{enabled,reason:'',revision}});
  assert.equal(url,'/api/admin/line-access');
  assert.deepEqual(JSON.parse(options.body),{key:'memberMail',userId:user.id,enable:!enabled,confirmed:true,revision});
  enabled=!enabled;revision++;return json({ok:true});
 });
 await u.submit('staff-login-form');await u.click('admin-users');
 await u.all.find(x=>x.className==='user-row').onclick();
 await u.all.find(x=>x.textContent==='אישור מייל משפחתי').onclick();
 assert.ok(enabled);await u.all.find(x=>x.textContent==='ביטול הרשאת מייל משפחתי').onclick();
 assert.equal(enabled,false);assert.equal(revision,2);
});

test('owner sees oversight warning and can return the account to ordinary service',async()=>{
 const user={id:'abc',name:'בדיקה',prison:'בדיקה',active:true,oversight:true,revision:4};
 const u=ui(async(url,options)=>{
  if(url==='/api/staff-login')return json({ok:true,token:'session',role:'owner'});
  if(url==='/api/admin/users')return json({ok:true,items:[user]});
  if(url==='/api/admin/users/abc')return json({ok:true,user});
  assert.equal(url,'/api/admin/oversight/revoke');
  assert.deepEqual(JSON.parse(options.body),{userId:user.id,confirmed:true,revision:4});
  user.oversight=false;return json({ok:true});
 });
 await u.submit('staff-login-form');await u.click('admin-users');
 await u.all.find(x=>x.className==='user-row').onclick();
 assert.match(u.text('admin-pane'),/הכניסה לקו המנויים חסומה/);
 await u.all.find(x=>x.textContent==='ביטול פיקוח טלפוני').onclick();
 assert.equal(user.oversight,false);assert.doesNotMatch(u.text('admin-pane'),/הכניסה לקו המנויים חסומה/);
});

test('owner opts in to joined permissions without losing existing oversight',async()=>{
 const user={id:'abc',name:'בדיקה',prison:'בדיקה',active:true,oversight:true,revision:4};
 const u=ui(async(url,options)=>{
  if(url==='/api/staff-login')return json({ok:true,token:'session',role:'owner'});
  if(url==='/api/admin/users')return json({ok:true,items:[user]});
  if(url==='/api/admin/users/abc')return json({ok:true,user});
  assert.equal(url,'/api/admin/oversight/member');
  assert.deepEqual(JSON.parse(options.body),{userId:user.id,confirmed:true,enable:true,revision:4});
  user.combinedLine=true;return json({ok:true});
 });
 await u.submit('staff-login-form');await u.click('admin-users');
 await u.all.find(x=>x.className==='user-row').onclick();
 await u.all.find(x=>x.textContent==='שילוב מנוי ופיקוח בקו').onclick();
 assert.equal(user.combinedLine,true);assert.equal(user.oversight,true);
 assert.match(u.text('admin-pane'),/מקש 9 לפיקוח/);
});

test('line activity shortcut, refresh, stale data and navigation',async()=>{
 let pending,requests=0;
 const activity={lastExit:{reason:'transferRequested',at:Date.now()},active:2,users:1,admitted:5,rejected:1,limit:4,startedAt:Date.now(),stages:{login:1,mail:1}};
 const u=ui(async url=>{
  if(url==='/api/staff-login')return json({ok:true,token:'session',role:'owner'});
  if(url==='/api/admin/status')return json({ok:true,lineAccess:{policy:{},activity}});
  if(url==='/api/admin/line-history')return json({ok:true,items:[{number:'0500000000',entered:Date.now(),reason:'active',signedIn:false}]});
  assert.equal(url,'/api/admin/line-activity');
  requests++;
  return requests===1?json({ok:true,activity:{...activity,active:1,stages:{chat:1}}}):requests===2?json({ok:true,activity:{...activity,active:0,users:0,stages:{}}}):json({ok:false},503);
 });
 await u.submit('staff-login-form');
 const oldTimer=u.context.setTimeout;
 u.context.setTimeout=(fn,ms)=>{if(ms===5000){pending=fn;return;}return oldTimer(fn,ms);};
 const el=u.context.document.createElement;
 u.context.document.createElement=tag=>Object.assign(el(tag),{isConnected:true});
 await u.all.find(e=>e.className==='line-shortcut').onclick();
 assert.match(u.text('admin-pane'),/דואר משפחתי · 1/);
 assert.match(u.text('admin-pane'),/2 \/ 4/);
 const button=u.all.find(e=>e.textContent==='הצגת יומן שיחות פרטי');
 await button.onclick();
 assert.match(u.text('admin-pane'),/0500000000/);
 await button.onclick();
 assert.doesNotMatch(u.text('admin-pane'),/0500000000/);
 await pending();
 assert.match(u.text('admin-pane'),/שיחה עם סיוון · 1/);
 assert.match(u.text('admin-pane'),/התבקשה העברה/);
 await pending();
 assert.match(u.text('admin-pane'),/קווי המרכזייה עדיין/);
 await pending();
 assert.match(u.text('admin-pane'),/אין כרגע נתונים עדכניים/);
 u.all.find(e=>e.className==='line-monitor').isConnected=false;
 await pending();assert.equal(requests,3);
});
