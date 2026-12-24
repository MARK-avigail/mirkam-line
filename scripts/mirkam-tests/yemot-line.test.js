import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {fileURLToPath} from 'node:url';
import {createFamilyInbox} from '../../src/mirkam/family-inbox.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {Readable} from 'node:stream';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
import {createMirkamServer} from '../../src/mirkam/http.js';
import {createYemotLine} from '../../src/mirkam/yemot-line.js';
import {BRANCHES} from '../../src/mirkam/workflow.js';

const token='c'.repeat(64), end='go_to_folder=hangup';
const field=text=>{const m=text.match(/=(ML[a-f0-9]{20}),no,/);assert.ok(m,text);return m[1];};
function setup(t){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ym-line-'));
  const store=new Store(dir), service=new Mirkam(store), server=createMirkamServer(service);
  const {user,pin}=service.identity.register({name:'בדיקה',identity:'123456789',prison:'בדיקה',prisonerNumber:'123'},'owner');
  const before={...process.env};
  for(const k of Object.keys(process.env))if(k.startsWith('YEMOT_')||k==='MIRKAM_ENTRY_PROMPT')delete process.env[k];
  Object.assign(process.env,{YEMOT_LINE_TOKEN:token,YEMOT_LINE_TEST_ENABLED:'yes',YEMOT_LINE_TEST_USER_ID:user.id});
  t.after(()=>{server.close();store.close();fs.rmSync(dir,{recursive:true,force:true});process.env=before;});
  function post(id,fields={},expected=200){
    return new Promise((resolve,reject)=>{
      const req=Readable.from([Buffer.from(new URLSearchParams({ApiCallId:id,BridgeToken:token,...fields}).toString())]);
      Object.assign(req,{url:'/api/yemot/line',method:'POST',headers:{'content-type':'application/x-www-form-urlencoded'}});
      server.emit('request',req,{setHeader(){},writeHead(status,h){this.status=status;this.h=h;},end(text){
        try{assert.equal(this.status,expected);assert.match(this.h['Content-Type'],/^text\/plain/);resolve(text);}catch(e){reject(e);}
      }});
    });
  }
  return {post,store,service,user,pin};
}
async function login(f,id='test'){
  const form={};
  let text=await f.post(id);
  async function press(digit){
    form[field(text)]=digit;
    return text=await f.post(id,form);
  }
  assert.match(text,process.env.YEMOT_MEMBER_MENU_ENABLED==='yes'?/,6,1,10,No,no,no,,,1,Ok,EMPTY,$/:/,6,6,30,No$/);
  assert.match(await press(f.user.code),/הקוד האישי/);
  assert.match(await press(f.pin),/המסמכים והעתירות שלי/);
  return {press,form,menu:text};
}

test('HTTP to original engine, all five branches, navigation and logout',async t=>{
  const f=setup(t), {press,menu}=await login(f);
  for(const b of BRANCHES){
    assert.ok(menu.includes(b.title));
    const prompt=await press(b.digit);
    for(const child of b.children)assert.ok(prompt.includes(child.title),prompt);
    assert.match(await press('8'),/מדברים עם ליין/);
  }
  assert.match(await press('0'),/כותבים עתירה/);
  assert.match(await press('*'),/דילוג/);
  assert.match(await press('7'),/go_to_folder=hangup$/);
  assert.equal(f.store.list('token').length,0);
  assert.equal(await f.post('test'),end);
});
test('isolated credential and disabled route',async t=>{
  const f=setup(t);
  await f.post('a',{BridgeToken:'a'.repeat(64)},403);
  process.env.YEMOT_BRIDGE_TOKEN=token;
  await f.post('a',{},503);
  delete process.env.YEMOT_BRIDGE_TOKEN;
  delete process.env.YEMOT_LINE_TEST_ENABLED;
  await f.post('a',{},503);
  assert.equal(f.store.list('call').length,0);
});
test('separate calls, stale callback and duplicate draft creation',async t=>{
  const f=setup(t), a=await login(f,'a'), b=await login(f,'b');
  assert.notEqual(field(a.menu),field(b.menu));
  assert.equal(await f.post('b',{[field(a.menu)]:'3'}),b.menu);
  await a.press('1');
  const out=await a.press('2');
  assert.equal(await f.post('a',a.form),out);
  assert.equal(f.store.list('draft').length,1);
  assert.equal(await f.post('a',{hangup:'yes'}),'');
  assert.equal(f.store.list('token').length,1);
  assert.match(await b.press('5'),/הודעות החברה/);
});
test('wrong account refused and abandoned call expires',async t=>{
  const f=setup(t);
  let now=0;
  const line=createYemotLine(f.service,{now:()=>now});
  const first=await line.handle('a',new URLSearchParams());
  const code=f.user.code==='111111'?'222222':'111111';
  assert.match(await line.handle('a',new URLSearchParams({[field(first)]:code})),/hangup$/);
  await line.handle('b',new URLSearchParams());
  now=901000;line.purge();
  assert.ok(f.store.list('call').every(c=>c.phase==='ended'&&!c.code&&!c.token));
});

test('recording for a generated path only, retained once, original chat and safe speech',async t=>{
  const f=setup(t);
  process.env.YEMOT_LINE_AUDIO_DIR='/98';
  process.env.YEMOT_LINE_AUDIO_TOKEN='test-'+'z'.repeat(32);
  let fetches=0, chats=0;
  f.service.providers.transcribe=async()=> 'שלום לבדיקה';
  f.service.providers.chat=async()=>{chats++;return 'תשובה &go_to_folder=/0';};
  const line=createYemotLine(f.service,{getAudio:async path=>{
    fetches++;
    assert.match(path,/^ivr2:\/98\/ML[a-f0-9]{20}\.wav$/);
    const wav=Buffer.alloc(100);wav.write('RIFF');wav.write('WAVE',8);return wav;
  }});
  for(const id of ['bad','good']){
    const form=new URLSearchParams();
    let text=await line.handle(id,form);
    for(const digit of [f.user.code,f.pin,'3','1','1']){
      form.set(field(text),digit);
      text=await line.handle(id,form);
    }
    const file=text.match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
    form.set(field(text),id==='bad'?'ivr2:/private.wav':'ivr2:/98/'+file+'.wav');
    text=await line.handle(id,form);
    if(id==='bad'){
      assert.match(text,/hangup$/);assert.equal(fetches,0);continue;
    }
    assert.equal(await line.handle(id,form),text);
    await new Promise(r=>setImmediate(r));
    if(text.includes('עוד רגע, להמשך')){
      form.set(field(text),'1');text=await line.handle(id,form);
    }
    assert.match(text,/תשובה/);
    assert.ok(!text.includes('&'));
    assert.equal(chats,1);assert.equal(fetches,1);
    assert.equal(f.store.list('audio',f.user.id).length,1);
    assert.equal(f.store.list('conversation',f.user.id).flatMap(c=>c.messages).length,2);
  }
  line.clear();
});

test('zero remains a digit, no recording without setup, revocation suppresses prompt replay',async t=>{
  const f=setup(t);
  const original=f.service.identity.user(f.user.id);
  f.store.put('user',{...original,code:'000012'});
  const {press,form}=await login({...f,user:{...f.user,code:'000012'}});
  await press('3');
  assert.match(await press('1'),/ההקלטה אינה זמינה/);
  assert.match(await press('1'),/אינה זמינה/);
  assert.match(await press('8'),/כותבים עתירה/);
  f.store.put('user',{...f.service.identity.user(f.user.id),active:false});
  assert.equal(await f.post('test',form),end);
  assert.equal(f.store.list('token').length,0);
});

test('blocked delivery, family and oversight controls never reach external destinations',async t=>{
  const f=setup(t);
  const {press}=await login(f);
  assert.doesNotMatch(await press('6'),/לפיקוח/);
  for(const phase of ['delivery-channel','delivery-confirm','family-review']){
    f.store.put('call',{...f.store.list('call')[0],phase});
    assert.match(await press('1'),/השליחה אינה זמינה כרגע/);
    assert.equal(f.store.list('delivery').length,0);
  }
});

test('direct entry uses Mirkam from the first prompt with no provider extension selection',async t=>{
  const f=setup(t);
  const form={};
  const send=async()=> {
    const answer=await f.post('direct',form);
    assert.doesNotMatch(answer,/go_to_folder=|admin_login|confbridge|playfile/);
    return answer;
  };
  let prompt=await send();
  assert.match(prompt,/^read=t-ברוכים הבאים למרקם ליין\.t-הקישו קוד משתמש בן שש ספרות=/);
  form[field(prompt)]=f.user.code;
  prompt=await send();
  assert.match(prompt,/הקוד האישי/);
  form[field(prompt)]=f.pin;
  const menu=await send();
  assert.deepEqual(BRANCHES.map(b=>b.digit),['1','2','3','4','5']);
  const checkMenu=text=>{
    assert.doesNotMatch(text,/פיקוח|ניהול/);
    for(const b of BRANCHES)assert.ok(text.includes(b.title+', הקישו '+b.digit),text);
  };
  checkMenu(menu);
  assert.equal(menu.split('.t-').length,5);
  prompt=menu;
  for(const key of ['0','6','8','9']){
    form[field(prompt)]=key;
    prompt=await send();
    checkMenu(prompt);
  }
  form[field(prompt)]='7';
  assert.match(await f.post('direct',form),/go_to_folder=hangup$/);
  assert.equal(f.store.list('token').length,0);
});

test('unanswered root retries stop per prompt without ending another call',async t=>{
  const f=setup(t), a=await login(f,'loop'), b=await login(f,'other');
  for(let n=0;n<2;n++)assert.equal(await f.post('loop',a.form),a.menu);
  const next=await a.press('1');
  for(let n=0;n<2;n++)assert.equal(await f.post('loop',a.form),next);
  assert.equal(await f.post('loop',a.form),end);
  assert.equal(await f.post('loop'),end);
  assert.equal(f.store.list('token').length,1);
  assert.match(await b.press('2'),/המשך טיוטה/);
  assert.equal(await f.post('other',{hangup:'yes'}),'');
  assert.equal(await f.post('other'),end);
  assert.equal(f.store.list('token').length,0);
});

test('repeating a bare root request cannot restart identification indefinitely',async t=>{
  const f=setup(t);
  const first=await f.post('bare');
  assert.match(first,/קוד משתמש/);
  for(let n=0;n<2;n++)assert.equal(await f.post('bare'),first);
  assert.equal(await f.post('bare'),end);
  assert.equal(await f.post('bare'),end);
  assert.equal(f.store.list('call').length,1);
  assert.equal(f.store.list('call')[0].phase,'ended');
});

function enableMemberMenu(){
  delete process.env.YEMOT_LINE_TEST_USER_ID;
  delete process.env.YEMOT_LINE_TEST_ENABLED;
  delete process.env.YEMOT_LINE_TOKEN;
  process.env.YEMOT_MEMBER_MENU_ENABLED='yes';
  process.env.YEMOT_MEMBER_MENU_TOKEN=token;
}

test('member menu authenticates concurrent users independently and exposes only read-only actions',async t=>{
  const f=setup(t);
  enableMemberMenu();
  const other=f.service.identity.register({name:'שנייה',identity:'987654321',prison:'בדיקה',prisonerNumber:'456',freeMembership:true},'owner');
  const a=await login(f,'first'),b=await login({...f,...other},'second');
  assert.match(a.menu,/טוב שאתם כאן/);
  assert.match(b.menu,/טוב שאתם כאן/);
  assert.doesNotMatch(a.menu,/מוקלט|שנייה|בדיקת הקו/);
  await a.press('5');await b.press('5');
  assert.match(await a.press('2'),/תקופת ניסיון/);
  assert.match(await b.press('2'),/ללא חיוב/);
  for(const digit of ['1','2','3','4','5']){
    await a.press('8');await a.press(digit);
    assert.match(await a.press(digit==='5'?'3':'1'),/עדיין לא זמינה/);
  }
  for(const kind of ['draft','conversation','delivery','ticket'])assert.equal(f.store.list(kind).length,0);
  f.store.put('user',{...f.service.identity.user(f.user.id),active:false});
  assert.equal(await f.post('first',a.form),end);
  assert.match(await b.press('8'),/המסמכים והעתירות שלי/);
  await b.press('7');
  assert.equal(f.store.list('token').length,0);
});

test('member menu rejects shared secrets, mixed configuration and revoked oversight privileges',async t=>{
  const f=setup(t);
  process.env.YEMOT_MEMBER_MENU_ENABLED='yes';
  process.env.YEMOT_MEMBER_MENU_TOKEN=token;
  await f.post('mixed',{},503);
  enableMemberMenu();
  process.env.YEMOT_LINE_TOKEN=token;
  await f.post('same',{},503);
  delete process.env.YEMOT_LINE_TOKEN;
  await f.post('wrong',{BridgeToken:'f'.repeat(64)},403);
  assert.equal(f.store.list('call').length,0);
  const a=await login(f);
  f.store.put('user',{...f.service.identity.user(f.user.id),oversight:true});
  assert.equal(await a.press('6'),end);
  assert.equal(f.store.list('token').length,0);
});

test('member code alone never grants access and three wrong PINs close the call',async t=>{
  const f=setup(t);enableMemberMenu();
  let text=await f.post('pin');
  assert.match(text,/להצטרפות/);
  assert.doesNotMatch(text,/דמה/);
  for(let i=0;i<3;i++){
    text=await f.post('pin',{[field(text)]:f.user.code});
    assert.match(text,/הקוד האישי/);
    text=await f.post('pin',{[field(text)]:f.pin==='000000'?'111111':'000000'});
    assert.doesNotMatch(text,/כותבים עתירה/);
  }
  assert.ok(text.endsWith(end));
  assert.equal(f.store.list('token').length,0);
});

test('member retries silence and partial DTMF at the right step without accepting an incomplete credential',async t=>{
  const f=setup(t);enableMemberMenu();
  const form={};
  let text=await f.post('dtmf');
  const press=async value=>{
    assert.match(text,/,6,1,10,No,no,no,,,1,Ok,EMPTY,$/);
    form[field(text)]=value;
    return text=await f.post('dtmf',form);
  };
  assert.match(await press('EMPTY'),/לא התקבלו הקשות.*קוד המשתמש/);
  assert.match(await press('00001'),/חלק מהספרות.*קוד המשתמש/);
  assert.match(await press(f.user.code),/הקוד האישי/);
  assert.match(await press('0'),/חלק מהספרות.*הקוד האישי/);
  assert.match(await press('EMPTY'),/לא התקבלו הקשות.*הקוד האישי/);
  assert.equal(f.store.list('token').length,0);
  assert.match(await press(f.pin),/המסמכים והעתירות שלי/);
});
test('member empty callbacks stop after three attempts and never sign in',async t=>{
  const f=setup(t);enableMemberMenu();
  let text=await f.post('silent');
  for(const value of ['EMPTY','','123'])text=await f.post('silent',{[field(text)]:value});
  assert.ok(text.endsWith(end));
  assert.equal(f.store.list('token').length,0);
});

test('member family menu reads only own approved contacts and incoming replies',async t=>{
  const f=setup(t);enableMemberMenu();
  const other=f.service.identity.register({name:'שנייה',identity:'987654321',prison:'בדיקה',prisonerNumber:'456'},'owner');
  const add=(uid,name,email,text)=>{
    const c=f.service.approveContact(uid,{name,email},'owner');
    const m=f.service.compose(uid,c.id,'טיוטה פרטית');
    f.service.receiveReply(m.id,email,text,c.id,'staff');
  };
  add(f.user.id,'רחל','a@example.test','איחולים מהבית');
  add(other.user.id,'מרים','b@example.test','מידע נפרד');
  const {press}=await login(f);
  await press('4');
  const names=await press('3');
  assert.match(names,/רחל/);
  assert.doesNotMatch(names,/מרים|example/);
  await press('8');await press('4');
  for(const key of ['2','3','1','2']){
    const msg=await press(key);
    assert.match(msg,/איחולים מהבית/);
    assert.doesNotMatch(msg,/טיוטה פרטית|מידע נפרד|מרים|example/);
  }
  assert.match(await press('8'),/המסמכים והעתירות שלי/);
  await press('4');
  assert.match(await press('1'),/עדיין לא זמינה/);
  assert.equal(f.store.list('message',f.user.id).length,2);
});
test('empty family inbox returns to menu and rejects revoked sessions',async t=>{
  const f=setup(t);enableMemberMenu();
  const {press}=await login(f);
  await press('4');
  assert.match(await press('3'),/אין אנשי קשר מאושרים/);
  assert.match(await press('2'),/אין תשובות חדשות/);
  assert.match(await press('8'),/המסמכים והעתירות שלי/);
  await press('4');await press('2');
  f.service.identity.reset(f.user.id,'owner');
  assert.equal(await press('3'),end);
});

test('member hears only available choices with original numbering',async t=>{
  const f=setup(t);enableMemberMenu();
  const {press,menu}=await login(f);
  const names=['','אחת','שתיים','שלוש','ארבע','חמש'];
  const digits=prompt=>[...prompt.matchAll(/הקישו (אחת|שתיים|שלוש|ארבע|חמש)/g)].map(m=>names.indexOf(m[1])).join('');
  assert.doesNotMatch(menu,/ AI|הקישו [0-9]/);
  assert.match(menu,/הקישו שתיים[.]t-.*הקישו ארבע[.]t-.*הקישו חמש[.]t-לסיום, הקישו שבע/);
  assert.equal(digits(menu),'245');
  for(const [key,options] of [['1',''],['2','23'],['3',''],['4','23'],['5','12']]){
    const prompt=await press(key);
    assert.equal(digits(prompt),options);
    assert.equal(digits(await press('8')),'245');
  }
});

async function memberFlow(t,f,delivery=false,download,session='member-flow'){
  enableMemberMenu();
  process.env.YEMOT_LINE_AUDIO_DIR='/98';
  process.env.YEMOT_LINE_AUDIO_TOKEN='test-'+'z'.repeat(32);
  f.service.providers.transcribe=async()=> 'שאלה לדוגמה';
  const line=createYemotLine(f.service,{workflows:true,delivery,getAudio:download|| (async()=>{
    const wav=Buffer.alloc(100);wav.write('RIFF');wav.write('WAVE',8);return wav;
  })});
  const form=new URLSearchParams();
  const call=()=>line.handle(session,form,true);
  let text=await call();
  const press=async digit=>{
    form.set(field(text),digit);
    text=await call();
    assert.doesNotMatch(text,/go_to_folder=hangup/);
    return text;
  };
  await press(f.user.code);
  assert.match(await press(f.pin),/מדברים עם ליין/);
  return {press,activity:line.activity,call:async()=>{text=await call();return text;},settle:async()=>{
    for(let i=0;i<6&&text.includes('Ok,WAIT');i++){
      await new Promise(r=>setImmediate(r));
      await press('WAIT');
    }
    return text;
  }};
}

test('member question uses one recording and a status poll cannot select the next action',async t=>{
  const f=setup(t);
  let chats=0;
  f.service.providers.chat=async()=>{chats++;return 'שלום מהעוזרת';};
  const {press,settle}=await memberFlow(t,f);
  for(const k of ['3','1'])await press(k);
  const prompt=await press('1');
  const file=prompt.match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  const answer=await press('ivr2:/98/'+file+'.wav');
  assert.doesNotMatch(answer,/Ok,WAIT|רק רגע/);
  assert.match(answer,/שלום מהעוזרת/);
  assert.equal(chats,1);
  assert.match(await press('8'),/כותבים עתירה/);
});

for(const channel of ['email','fax','disabled'])test('edited petition stays connected after review '+channel,async t=>{
  const f=setup(t),s=f.service,u=f.user.id;
  const {TOPICS}=await import('../../src/mirkam/workflow.js');
  const target=s.setDestination({name:'בית משפט לדוגמה',prisons:['בדיקה'],email:'court@example.test',fax:'+97212345678',verifiedSource:'מקור לבדיקה'},'owner');
  let d=s.createDraft(u,false);
  d=s.confirmProfile(d.id,u,d.revision);
  d=s.chooseCourt(d.id,u,target.id,d.revision);
  for(const topic of TOPICS){
    if(!topic.required)d=s.skip(d.id,u,d.revision);
    else{
      d=s.answer(d.id,u,'ערך לבדיקה',d.revision);
      d=s.confirmAnswer(d.id,u,true,d.revision);
    }
  }
  d=s.edit(d.id,u,'subject',d.revision);
  d=s.answer(d.id,u,'נושא מתוקן',d.revision);
  d=s.confirmAnswer(d.id,u,true,d.revision);
  const sent=[];
  s.providers.supports=()=>true;
  s.providers.deliver=async payload=>{
    sent.push(payload);
    return {status:channel==='fax'?'accepted_by_fax_provider':'accepted_by_mail_server'};
  };
  const {press,settle,call}=await memberFlow(t,f,channel!=='disabled');
  await press('2');await press('1');
  let heard='';
  for(let i=0;i<30;i++){
    const prompt=await press('1');heard+=prompt;
    if(prompt.includes('העתירה שמורה'))break;
  }
  assert.match(heard,/נושא מתוקן/);
  assert.match(heard,/העתירה שמורה/);
  assert.equal(sent.length,0);
  if(channel==='disabled'){
    assert.match(await press('1'),/אינו זמין/);
    assert.match(await press('8'),/כותבים עתירה/);
    assert.equal(sent.length,0);return;
  }
  const confirm=await press(channel==='fax'?'2':'1');
  assert.match(confirm,/לאישור ושליחה/);
  assert.match(await press('9'),/לתיקון פרט/);
  assert.match(await press('2'),/נושא העתירה/);
  // Another session updates the draft while the caller is choosing a field.
  d=s.draft(d.id,u);
  d=s.edit(d.id,u,'facts',d.revision);
  d=s.answer(d.id,u,'גרסה מקבילה',d.revision);
  d=s.confirmAnswer(d.id,u,true,d.revision);
  let updated=await press('1');
  assert.equal(s.draft(d.id,u).stage,'review');
  assert.match(updated,/לתיקון פרט/);
  let heardUpdated=updated;
  for(let i=0;i<30&&!updated.includes('העתירה שמורה');i++){
    updated=await press('1');heardUpdated+=updated;
  }
  assert.match(heardUpdated,/גרסה מקבילה/);
  assert.match(await press(channel==='fax'?'2':'1'),/לאישור ושליחה/);
  assert.equal(sent.length,0);
  await press('1');
  const result=await settle();
  assert.match(result,/כותבים עתירה/);
  assert.match(result,/קיבל את המסמכים/);
  await call();
  assert.equal(sent.length,1);
  assert.equal(sent[0].channel,channel);
  assert.ok(sent[0].documents.some(doc=>doc.text.includes('נושא מתוקן')));
  assert.match(await press('5'),/המינוי/);
});

test('pilot can dictate, correct and finish a petition by phone without hanging up',async t=>{
  const f=setup(t);
  process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  const {TOPICS}=await import('../../src/mirkam/workflow.js');
  f.service.setDestination({name:'מחוזי לדוגמה',prisons:['בדיקה'],email:'court@example.test',verifiedSource:'מקור לבדיקה'},'owner');
  const {press,settle}=await memberFlow(t,f);
  for(const key of ['1','2','1','1'])await press(key);
  const dictate=async text=>{
    f.service.providers.transcribe=async()=>text;
    const prompt=await press('1');
    const file=prompt.match(/,record,\/98,(ML[a-f0-9]{20}),no/);
    assert.ok(file,prompt);
    await press('ivr2:/98/'+file[1]+'.wav');
    assert.match(await settle(),/לאישור/);
  };
  let result;
  for(const topic of TOPICS){
    if(!topic.required){result=await press('0');continue;}
    if(topic.key==='subject'){
      await dictate('טקסט ישן');
      await press('2');
    }
    await dictate('טקסט מתוקן');
    result=await press('1');
  }
  assert.match(result,/טקסט מתוקן/);
  assert.doesNotMatch(result,/טקסט ישן/);
  assert.match(await press('2'),/נושא העתירה/);
  assert.match(await press('0'),/מסמכים תומכים/);
  assert.match(await press('9'),/טקסט מתוקן/);
  await press('2');
  assert.match(await press('1'),/לביטול התיקון/);
  await dictate('תיקון מבוטל');
  assert.match(await press('0'),/טקסט מתוקן/);
  await press('2');await press('1');
  await dictate('בקשה דחופה חדשה');
  result=await press('1');
  assert.match(result,/בקשה דחופה חדשה/);
  assert.doesNotMatch(result,/תיקון מבוטל/);
  const draft=f.store.list('draft',f.user.id)[0];
  assert.equal(draft.answers.subject,'בקשה דחופה חדשה');
  assert.equal(draft.answers.facts,'טקסט מתוקן');
  assert.equal(draft.approval,null);
  assert.match(await press('1'),/לקטע הקודם/);
  assert.match(await press('4'),/בקשה דחופה חדשה/);
  for(let i=0;i<30&&!result.includes('העתירה שמורה');i++)result=await press('1');
  assert.match(result,/העתירה שמורה/);
  assert.match(await press('9'),/לתיקון פרט/);
  assert.match(await press('8'),/כותבים עתירה/);
  assert.equal(f.store.list('delivery').length,0);
});

test('slow reply opens only one fresh turn after processing',async t=>{
  const f=setup(t);
  const {press}=await memberFlow(t,f);
  let done;
  const reply=new Promise(resolve=>{done=resolve;});
  f.service.providers.chat=()=>reply;
  await press('3');await press('1');
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  const wait=await press('ivr2:/98/'+file+'.wav');
  assert.match(wait,/^read=t-לתפריט, שמונה=.*Ok,WAIT/);
  assert.doesNotMatch(wait,/אני איתך|רק רגע|noop/);
  done('תשובה שהגיעה עכשיו');
  await new Promise(resolve=>setImmediate(resolve));
  const answer=await press('1');
  assert.match(answer,/תשובה שהגיעה עכשיו/);
  assert.match(answer,/,record,/);
  assert.match(await press('8'),/כותבים עתירה/);
});

test('membership reads the daily balance and updated paid status without charging',async t=>{
  const f=setup(t);
  process.env.MIRKAM_AI_REQUESTS_PER_DAY='12';
  f.service.reserveAI(f.user.id);
  const {press}=await memberFlow(t,f);
  await press('5');
  assert.match(await press('2'),/11 מתוך 12/);
  assert.equal(f.store.list('payment',f.user.id).length,0);
  f.service.paymentVerified(f.user.id,{currency:'ILS',amountAgorot:4990,id:'fixture'},'fixture');
  await press('8');await press('5');
  assert.match(await press('2'),/המינוי פעיל עד/);
  assert.equal(f.store.list('payment',f.user.id).length,1);
});

test('rejected transcription returns to the menu and restores only its reservation',async t=>{
  const f=setup(t),u=f.user.id;
  const {press,settle}=await memberFlow(t,f);
  f.service.reserveAI(u);
  const balance=f.service.remainingAI(u);
  f.service.providers.transcribe=async()=>{throw Object.assign(Error('private'),{providerStatus:401});};
  await press('3');await press('1');
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  await press('ivr2:/98/'+file+'.wav');
  const response=await settle();
  assert.match(response,/שירות העוזר אינו זמין/);
  assert.match(response,/כותבים עתירה/);
  assert.doesNotMatch(response,/private|401/);
  assert.deepEqual(f.service.remainingAI(u),balance);
});

test('real provider adapters preserve 401 without leaking details or losing concurrent usage',async t=>{
  const f=setup(t),s=f.service,u=f.user.id;
  const {liveProviders}=await import('../../src/mirkam/providers.js');
  process.env.OPENAI_API_KEY='sk-test-fixture';
  const original=globalThis.fetch;
  t.after(()=>{globalThis.fetch=original;});
  globalThis.fetch=async()=>new Response('private',{status:401});
  const adapter=liveProviders();
  s.providers.chat=adapter.chat;
  const c=s.newConversation(u,'בדיקה');
  const initial=s.remainingAI(u).remaining;
  const calls=[s.chat(c.id,u,'בדיקה',c.revision),s.withAIUsage(u,()=>adapter.transcribe(Buffer.alloc(50),'audio/wav'))];
  s.reserveAI(u);
  for(const result of await Promise.allSettled(calls)){
    assert.equal(result.reason.providerStatus,401);
    assert.doesNotMatch(result.reason.message,/private/);
  }
  assert.equal(s.remainingAI(u).remaining,initial-1);
  await assert.rejects(s.withAIUsage(u,async()=>{throw Error('timeout');}),/timeout/);
  assert.equal(s.remainingAI(u).remaining,initial-2);
});

test('pilot supports assisted petitions and new chat, while keeping delivery disabled',async t=>{
  const f=setup(t);
  process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  const {press}=await memberFlow(t,f,true);
  assert.match(await press('1'),/הכנת עתירה עם.*הכנת עתירה ללא/);
  assert.match(await press('1'),/לאישור הפרטים/);
  const d=f.store.list('draft',f.user.id)[0];
  assert.equal(d.aiEnabled,true);
  await press('8');await press('2');await press('1');
  assert.match(await press('1'),/לאישור הפרטים/);
  assert.equal(f.store.list('draft',f.user.id).length,1);
  await press('8');await press('4');
  assert.match(await press('1'),/אין אנשי קשר מאושרים/);
  await press('8');await press('3');
  const opening=await press('1');
  assert.match(opening,/להקלטה הקישו אחת/);
  assert.doesNotMatch(opening,/ימות המשיח|בעלת המערכת|עותק|OpenAI|API/);
  assert.doesNotMatch(opening,/בדיקה|ניסיון|דוגמה|כבויה|תפריט מידע/);
  assert.match(await press('1'),/,record,\/98,/);
});

test('a different authenticated user cannot open the audio pilot by pressing hidden keys',async t=>{
  const f=setup(t);
  enableMemberMenu();
  process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code==='123456'?'654321':'123456';
  process.env.YEMOT_LINE_AUDIO_DIR='/98';
  process.env.YEMOT_LINE_AUDIO_TOKEN='test-'+'z'.repeat(32);
  f.service.providers.transcribe=async()=>{throw Error('unexpected');};
  const line=createYemotLine(f.service,{workflows:true});
  const form=new URLSearchParams();
  const call=()=>line.handle('pilot-control',form,true);
  let response=await call();
  for(const entry of [f.user.code,f.pin,'1','1','8','2','1','8','3','1']){
    form.set(field(response),entry);
    response=await call();
    assert.doesNotMatch(response,/מוקלט|,record,|hangup/);
  }
  assert.match(response,/עדיין לא זמינה/);
  assert.equal(f.store.list('conversation').length,0);
  assert.equal(f.store.list('draft').length,0);
});

test('a provider completing during the first callback skips the waiting announcement',async t=>{
  const f=setup(t);
  const {press}=await memberFlow(t,f);
  f.service.providers.chat=()=>new Promise(resolve=>setTimeout(()=>resolve('תשובה קצרה'),75));
  await press('3');await press('1');
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  const out=await press('ivr2:/98/'+file+'.wav');
  assert.match(out,/תשובה קצרה/);
  assert.doesNotMatch(out,/Ok,WAIT|רק רגע/);
  assert.equal(f.store.list('voice-job').length,1);
});

for(const mode of ['late','cancel','failed'])test('recording download '+mode+' is bounded and never duplicated',async t=>{
  const f=setup(t);
  let complete,downloads=0,chats=0;
  const {press}=await memberFlow(t,f,false,async()=>{
    downloads++;
    if(mode==='failed')throw Error('private');
    return new Promise(resolve=>{complete=resolve;});
  });
  f.service.providers.chat=async()=>{chats++;return 'תשובה אחת';};
  await press('3');await press('1');
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  const out=await press('ivr2:/98/'+file+'.wav');
  if(mode==='failed'){
    assert.match(out,/ההקלטה לא התקבלה/);
    assert.doesNotMatch(out,/private/);
    assert.match(await press('8'),/כותבים עתירה/);
  }else{
    assert.match(out,/^read=t-לתפריט, שמונה=.*Ok,WAIT/);
    assert.doesNotMatch(out,/רק רגע/);
    if(mode==='cancel')assert.match(await press('8'),/כותבים עתירה/);
    const wav=Buffer.alloc(100);wav.write('RIFF');wav.write('WAVE',8);complete(wav);
    if(mode==='late')assert.match(await press('WAIT'),/תשובה אחת/);
  }
  assert.equal(downloads,1);
  assert.equal(chats,mode==='late'?1:0);
});

test('guest help before authentication preserves login and never grants access',async t=>{
  const f=setup(t);enableMemberMenu();
  let prompt=await f.post('guest');
  assert.match(prompt,/ברוכים הבאים למרקם ליין.*שש הספרות.*תשע וסולמית/);
  const press=async input=>prompt=await f.post('guest',{[field(prompt)]:input});
  for(let n=0;n<2;n++){
    const guidance=await press('9');
    assert.match(guidance,/לפתיחת חשבון.*לאחר זיהוי/);
    assert.doesNotMatch(guidance,/בדיקה|ניסיון|מידע בלבד|שלוחה|מדברים עם ליין|0772618617|025364266/);
    assert.equal(f.store.list('token').length,0);
  }
  assert.match(await press(f.user.code),/הקוד האישי/);
  assert.match(await press(f.pin),/טוב שאתם כאן/);
  assert.doesNotMatch(prompt,/בדיקה|ניסיון|מוקלט/);
});

test('a full user code starting with nine is never interpreted as guest help',async t=>{
  const f=setup(t);enableMemberMenu();
  const prompt=await f.post('nine');
  assert.match(await f.post('nine',{[field(prompt)]:'900001'}),/הקוד האישי/);
});

test('a system exception is never spoken to the caller',async t=>{
  const f=setup(t);
  const {press}=await memberFlow(t,f);
  f.service.newConversation=()=>{throw Error('INTERNAL DEBUG PRIVATE');};
  await press('3');
  const result=await press('1');
  assert.doesNotMatch(result,/INTERNAL|DEBUG|PRIVATE/);
  assert.match(result,/לא הצלחנו להשלים/);
});

test('expired trial explains why 3 then 1 cannot open chat and allows return',async t=>{
  const f=setup(t);
  const {press}=await memberFlow(t,f);
  const u=f.store.get('user',f.user.id);
  f.store.put('user',{...u,trialUntil:Date.now()-1000});
  await press('3');
  const reply=await press('1');
  assert.match(reply,/המינוי אינו פעיל/);
  assert.doesNotMatch(reply,/record,|לא הצלחנו להשלים/);
  assert.equal(f.store.list('conversation').length,0);
  assert.match(await press('8'),/מדברים עם ליין/);
});

async function pilotMail(t,enabled=true){
  const f=setup(t),sent=[];
  process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  if(enabled)process.env.YEMOT_PILOT_FAMILY_MAIL='yes';
  const contact=f.service.approveContact(f.user.id,{name:'רחל',email:'family@example.test'},'owner');
  f.service.providers.supports=channel=>channel==='email';
  f.service.providers.familyMail=async msg=>{sent.push(msg);return {status:'accepted_by_mail_server'};};
  const flow=await memberFlow(t,f);
  const {press}=flow;
  async function dictate(text){
    f.service.providers.transcribe=async()=>text;
    const prompt=await press('1');
    const file=prompt.match(/,record,\/98,(ML[a-f0-9]{20}),no/);
    assert.ok(file,prompt);
    return press('ivr2:/98/'+file[1]+'.wav');
  }
  return {...flow,f,sent,contact,dictate};
}
test('all thirteen choices are announced for the pilot with original numbering',async t=>{
  const {press}=await pilotMail(t);
  const names=['','אחת','שתיים','שלוש','ארבע','חמש'];
  for(const b of BRANCHES){
    const text=await press(b.digit);
    const announced=Array.from(text.matchAll(/הקישו (אחת|שתיים|שלוש|ארבע|חמש)/g),m=>String(names.indexOf(m[1])));
    assert.deepEqual(announced,b.children.map(x=>x.digit),text);
    await press('8');
  }
});
test('4 1 records, corrects, saves, reopens and sends only the confirmed family email once',async t=>{
  const {press,call,sent,dictate,f}=await pilotMail(t);
  assert.match(await press('4'),/לכתיבת מייל/);
  assert.match(await press('1'),/רחל/);
  assert.match(await press('1'),/להקלטה/);
  assert.match(await dictate('טיוטה ראשונה'),/רחל.*טיוטה ראשונה.*לאישור ושליחה אל רחל הקישו אחת/);
  assert.match(await press('3'),/טיוטה ראשונה/);
  await press('2');
  assert.match(await dictate('הודעה מתוקנת'),/הודעה מתוקנת/);
  await press('8');await press('4');await press('1');
  assert.match(await press('1'),/הודעה מתוקנת/);
  assert.equal(sent.length,0);
  assert.match(await press('1'),/שרת המייל קיבל.*כותבים עתירה/);
  await call();
  assert.equal(sent.length,1);
  assert.equal(sent[0].to,'family@example.test');
  assert.equal(sent[0].text,'הודעה מתוקנת');
  assert.equal(f.store.list('message',f.user.id).filter(m=>m.status==='review').length,0);
  assert.equal(f.store.list('delivery').length,0);
});
test('pilot has no automatic delivery permission and cannot send a draft by pressing 1',async t=>{
  const {press,dictate,sent}=await pilotMail(t,false);
  await press('4');await press('1');await press('1');
  const r=await dictate('טיוטה שמורה');
  assert.match(r,/הטיוטה נשמרה/);
  assert.doesNotMatch(r,/לאישור ושליחה/);
  await press('1');await press('8');assert.equal(sent.length,0);
});
test('reject changed contact order before recording and revoked recipient before send',async t=>{
  const {press,f,contact,sent,dictate}=await pilotMail(t);
  await press('4');await press('1');
  f.store.put('contact',{...contact,name:'רות'});
  assert.match(await press('1'),/הרשימה השתנתה/);
  await press('1');
  assert.match(await dictate('הודעה'),/רות/);
  f.store.put('contact',{...f.store.get('contact',contact.id),active:false});
  assert.match(await press('1'),/לא בוצעה שליחה/);
  assert.equal(sent.length,0);
});
test('5 3 reviews tickets and 3 2 resumes the saved chat',async t=>{
  const {f,press,dictate,call}=await pilotMail(t);
  await press('5');await press('3');
  assert.match(await dictate('בקשה ראשונה'),/לאישור הקישו/);
  await press('2');await dictate('בקשה שנייה');
  assert.equal(f.store.list('ticket').length,0);
  assert.match(await press('1'),/הפנייה נשמרה/);await call();
  assert.deepEqual(f.store.list('ticket').map(x=>x.text),['בקשה שנייה']);
  const conv=f.service.newConversation(f.user.id,'שיחה לשמירה');
  f.service.providers.chat=async()=> 'שלום שוב';
  await press('3');assert.match(await press('2'),/שיחה לשמירה/);
  await press('1');assert.match(await dictate('עוד שאלה'),/שלום שוב/);
  assert.equal(f.store.get('conversation',conv.id).messages.length,2);
});
test('long family mail requires separate confirmation after the last section',async t=>{
  const {press,dictate,sent}=await pilotMail(t);
  await press('4');await press('1');await press('1');
  const text='מילה '.repeat(155)+'סיום';
  assert.match(await dictate(text),/להמשך הקישו/);
  assert.match(await press('1'),/סיום.*לאישור ושליחה אל רחל הקישו אחת/);
  assert.equal(sent.length,0);
  await press('1');assert.equal(sent[0].text,text);
});
test('uncertain family mail receipt never triggers another attempt',async t=>{
  const {press,dictate,f}=await pilotMail(t);let attempts=0;
  f.service.providers.familyMail=async()=>{attempts++;throw Error('private');};
  await press('4');await press('1');await press('1');await dictate('מייל');
  assert.match(await press('1'),/לפני שליחה נוספת/);
  await press('1');await press('8');
  assert.equal(attempts,1);
  assert.equal(f.store.list('message',f.user.id)[0].status,'delivery_unknown');
});
test('member chat automatically records the next turn, preserves context and exits by exact speech only',async t=>{
  const f=setup(t);
  const {press,call}=await memberFlow(t,f);
  const questions=['שלום','איך אומרים חזרה לתפריט?','חזרה לתפריט.'];
  f.service.providers.transcribe=async()=>questions.shift();
  const history=[];
  f.service.providers.chat=async input=>{history.push(input);return 'תשובה '+history.length+' &go_to_folder=/0';};
  await press('3');
  assert.match(await press('1'),/להקלטה.*חזרה לתפריט/);
  let next=await press('1');
  const files=new Set();
  for(let i=1;i<=3;i++){
    const file=next.match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
    assert.ok(!files.has(file));files.add(file);
    next=await press('ivr2:/98/'+file+'.wav');
    if(i<3){
      assert.match(next,new RegExp('תשובה '+i));
      assert.doesNotMatch(next,/להקלטה הקישו|מוקלט|&|=go_to_folder/);
      assert.equal(await call(),next);
    }
  }
  assert.match(next,/כותבים עתירה/);
  assert.doesNotMatch(next,/,record,/);
  assert.equal(history.length,2);
  assert.equal(history[1].length,3);
  assert.equal(f.store.list('audio',f.user.id).length,3);
  await press('3');await press('2');
  const resume=await press('1');
  assert.match(resume,/להקלטה הקישו אחת/);
  assert.doesNotMatch(resume,/מוקלט|חודשים|ימות המשיח/);
  assert.doesNotMatch(resume,/,record,/);
});
test('a fast chat answer skips waiting and reports only numeric timings',async t=>{
  const f=setup(t),{press}=await memberFlow(t,f);
  const timings=[];
  const original=console.info;
  console.info=(label,json)=>{if(label==='LINE_CHAT_MS')timings.push(JSON.parse(json));};
  t.after(()=>{console.info=original;});
  f.service.providers.chat=()=>new Promise(resolve=>setTimeout(()=>resolve('דיבור טבעי'),300));
  await press('3');await press('1');
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  const reply=await press('ivr2:/98/'+file+'.wav');
  assert.match(reply,/דיבור טבעי.*record,/);
  assert.doesNotMatch(reply,/רק רגע|WAIT/);
  assert.equal(timings.length,1);
  assert.deepEqual(Object.keys(timings[0]),['download','transcription','answerAndSave','total']);
  assert.ok(Object.values(timings[0]).every(n=>Number.isInteger(n)&&n>=0));
  assert.ok(timings[0].total>=250);
});
test('missing wait field after slow member chat recovers the answer instead of disconnecting',async t=>{
  const f=setup(t),{press,call}=await memberFlow(t,f);
  let done,calls=0;
  f.service.providers.chat=()=>{calls++;return new Promise(resolve=>{done=resolve;});};
  await press('3');await press('1');
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  assert.match(await press('ivr2:/98/'+file+'.wav'),/Ok,WAIT/);
  done('הנה התשובה');
  await new Promise(resolve=>setImmediate(resolve));
  const answer=await call();
  await call();
  assert.doesNotMatch(await call(),/hangup/);
  assert.match(answer,/הנה התשובה.*record,/);
  assert.equal(calls,1);
});
test('repeated missing chat recording offers retry and a working menu without starting AI',async t=>{
  const f=setup(t),{press,call}=await memberFlow(t,f);
  await press('3');await press('1');await press('1');
  await call();await call();
  assert.match(await call(),/לניסיון נוסף/);
  assert.match(await press('8'),/כותבים עתירה/);
  assert.equal(f.store.list('voice-job').length,0);
});
for(const [branch,key] of [['3','1'],['4','1'],['5','3']])test('explicit recording choice without a separate announcement in '+branch,async t=>{
  const {press}=await pilotMail(t);
  await press(branch);
  let output=await press(key);
  if(branch==='4')output=await press('1');
  assert.match(output,/להקלטה הקישו אחת/);
  assert.doesNotMatch(output,/מוקלט|חודשים|טיפול ובקרה|ימות המשיח|בעלת המערכת|עותק|OpenAI|API|,record,/);
  await press('8');await press('3');
  assert.doesNotMatch(await press('1'),/מוקלט|חודשים|ימות המשיח/);
});
test('pilot chat offers hash recording only, even for an old key 2 selection',async t=>{
  const f=setup(t);process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  const {press}=await memberFlow(t,f);
  await press('3');
  for(const digit of ['1','2']){
    const prompt=await press(digit);
    assert.match(prompt,/להקלטה הקישו אחת.*סולמית/);
    assert.doesNotMatch(prompt,/,voice,|,record,|ללא סולמית|הקישו שתיים/);
  }
  assert.match(await press('1'),/,record,\/98,/);
  assert.match(await press('8'),/כותבים עתירה/);
  assert.equal(f.store.list('voice-job').length,0);
});
test('old choice can return to main menu without recording',async t=>{
  const f=setup(t);process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  const {press}=await memberFlow(t,f);
  await press('3');await press('1');await press('2');
  assert.match(await press('8'),/כותבים עתירה/);
  assert.equal(f.store.list('audio',f.user.id).length,0);
});
test('member form permits accumulated Hebrew turns but still bounds oversized submissions',async t=>{
  const f=setup(t);enableMemberMenu();
  const old='שיחה קודמת '.repeat(300);
  assert.match(await f.post('longmember',{old}),/ברוכים הבאים/);
  await f.post('tooLarge',{old:old.repeat(12)},413);
});
test('spoken title survives another authenticated call, preserves history and stays out of the model',async t=>{
  const f=setup(t);process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  const turns=[];
  f.service.providers.chat=async messages=>{turns.push(messages);return 'תשובה טובה';};
  const {press}=await memberFlow(t,f);
  let out;
  async function say(key,text){
    const file=out.match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
    f.service.providers.transcribe=async()=>text;
    out=await key('ivr2:/98/'+file+'.wav');
    return out;
  }
  await press('3');await press('1');out=await press('1');
  await say(press,'איך אומרים בוקר טוב באנגלית');
  assert.match(await say(press,'קרא לשיחה הזאת לימודי אנגלית.'),/נשמרה בשם לימודי אנגלית/);
  const [conv]=f.store.list('conversation',f.user.id);
  assert.equal(conv.name,'לימודי אנגלית');assert.equal(turns.length,1);
  assert.equal(conv.messages.length,2);
  await say(press,'חזרה לתפריט');
  const {press:next}=await memberFlow(t,f,false,undefined,'second-call');
  await next('3');assert.match(await next('2'),/לימודי אנגלית/);
  assert.match(await next('1'),/להקלטה הקישו אחת/);
  out=await next('1');await say(next,'ומה עם לילה טוב');
  assert.match(out,/תשובה טובה.*record,/);
  assert.doesNotMatch(out,/,voice,|הקישו אחת/);
  assert.equal(turns[1].length,3);assert.equal(turns[1][0].text,'איך אומרים בוקר טוב באנגלית');
  assert.equal(f.store.list('conversation',f.user.id).length,1);
});
test('named recording mode rejects duplicate or invalid titles without overwriting a saved chat',async t=>{
  const {f,press,dictate}=await pilotMail(t);
  f.service.newConversation(f.user.id,'לימוד');
  await press('3');await press('1');
  let out=await dictate('שמור בשם לימוד');
  assert.match(out,/כבר יש לכם/);
  async function speak(text){
    f.service.providers.transcribe=async()=>text;
    const file=out.match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
    out=await press('ivr2:/98/'+file+'.wav');
  }
  await speak('שמור בשם שם &go_to_folder=hangup');
  assert.match(out,/בחרו שם קצר/);
  await speak('שמור בשם לימוד עברית');
  assert.match(out,/נשמרה בשם לימוד עברית/);
  assert.deepEqual(f.store.list('conversation',f.user.id).map(x=>x.name).sort(),['לימוד','לימוד עברית']);
});
test('caller hears caution before approving their own unverified legal reference',async t=>{
  const f=setup(t);
  process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
  f.service.setDestination({name:'מחוזי לדוגמה',prisons:['בדיקה'],email:'court@example.test',verifiedSource:'מקור לבדיקה'},'owner');
  const {press,settle}=await memberFlow(t,f);
  const {liveProviders}=await import('../../src/mirkam/providers.js');
  f.service.providers.coach=liveProviders().coach;
  for(const key of ['1','1','1','1'])await press(key);
  f.service.providers.transcribe=async()=> 'לפי סעיף 999 יש לי זכות';
  const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/)[1];
  await press('ivr2:/98/'+file+'.wav');
  const out=await settle();
  assert.match(out,/ההפניה המשפטית לא נבדקה.*999.*לאישור/);
  const [d]=f.store.list('draft',f.user.id);
  assert.equal(d.pending.aiProposal,false);
  assert.equal(d.answers.subject,undefined);
  assert.equal(d.pending.text,d.pending.original);
});

test('one HASH call crosses 3, 1, 2, 4, 5 and reopens chat without sending or charging',async t=>{
 const {f,press,dictate,settle,sent}=await pilotMail(t,false);
 const id=f.user.id;
 f.service.setDestination({name:'מחוזי לדוגמה',prisons:['בדיקה'],email:'court@example.test',verifiedSource:'מקור לבדיקה'},'owner');
 f.service.providers.chat=async history=>'תשובה מספר '+history.length;
 f.service.providers.coach=async()=>({text:'',draft:''});
 const home=out=>assert.match(out,/כותבים עתירה.*מדברים עם ליין/);
 const keys=async seq=>{let out;for(const key of seq)out=await press(key);return out;};
 const speak=async (out,text)=>{
   f.service.providers.transcribe=async()=>text;
   const file=out.match(/,record,\/98,(ML[a-f0-9]{20}),no/);
   assert.ok(file,out);
   await press('ivr2:/98/'+file[1]+'.wav');return settle();
 };
 await keys('31');
 let out=await dictate('איך לייזר עובד');
 assert.match(out,/תשובה מספר 1/);
 out=await speak(out,'תסביר יותר פשוט');
 assert.match(out,/תשובה מספר 3/);
 out=await speak(out,'שמור את השיחה בשם בדיקה');
 assert.match(out,/נשמרה בשם בדיקה/);
 home(await speak(out,'חזרה לתפריט'));
 await keys('1111');
 assert.match(await dictate('נושא לדוגמה'),/לאישור/);
 await press('1');home(await press('8'));
 assert.match(await keys('21'),/נושא לדוגמה/);
 assert.match(await press('1'),/להקלטה/);
 home(await press('8'));
 await keys('411');assert.match(await dictate('הודעה ראשונה'),/הודעה ראשונה/);
 await press('2');assert.match(await dictate('נוסח שני'),/נוסח שני/);
 home(await press('8'));
 assert.match(await keys('411'),/נוסח שני/);home(await press('8'));
 assert.match(await keys('52'),/המינוי|ניסיון/);home(await press('8'));
 assert.match(await keys('32'),/בדיקה/);
 await press('1');out=await dictate('ועוד הסבר');
 assert.match(out,/תשובה מספר 5/);
 home(await speak(out,'חזרה לתפריט'));
 assert.equal(sent.length,0);assert.equal(f.store.list('payment',id).length,0);
 assert.equal(f.store.list('delivery',id).length,0);
 assert.equal(f.store.list('draft',id)[0].answers.subject,'נושא לדוגמה');
});
test('approved unsent mail can resume with an explicit send after review',async t=>{
 const {f,press,contact,sent,call}=await pilotMail(t);
 const id=f.user.id,m=f.service.compose(id,contact.id,'הודעה שהמתינה');
 f.service.approveMessage(m.id,id,true,m.revision);
 await press('4');await press('1');
 assert.match(await press('1'),/הודעה שהמתינה.*לשליחת ההודעה שאושרה/);
 assert.equal(sent.length,0);
 await press('1');await call();
 assert.equal(sent.length,1);
 assert.equal(f.store.get('message',m.id).status,'accepted_by_mail_server');
});
test('empty recording has a retry and a menu exit without spending or disconnecting',async t=>{
 const {f,press}=await pilotMail(t);
 await press('3');await press('1');
 for(const key of ['', 'EMPTY','timeout','NO_RECORD']){
   assert.match(await press('1'),/,record,/);
   assert.match(await press(key),/לא התקבלה הקלטה/);
 }
 assert.match(await press('8'),/כותבים עתירה/);
 assert.equal(f.store.list('usage',f.user.id).length,0);
 assert.equal(f.store.list('audio',f.user.id).length,0);
});

test('ordinary and pilot callers on one active menu retain distinct permissions on every return',async t=>{
 const f=setup(t);enableMemberMenu();
 const other=f.service.identity.register({name:'חשבון רגיל',identity:'987654321',prison:'בדיקה',prisonerNumber:'456',freeMembership:true},'owner');
 process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
 process.env.YEMOT_LINE_AUDIO_DIR='/98';
 process.env.YEMOT_LINE_AUDIO_TOKEN='z'.repeat(45);
 f.service.providers.transcribe=async()=>{throw Error('unexpected audio');};
 const line=createYemotLine(f.service,{workflows:true,delivery:false});
 async function caller(key,person){
  const form=new URLSearchParams();
  const call=()=>line.handle(key,form,true);
  let reply=await call();
  const press=async d=>{
   form.set(field(reply),d);reply=await call();
   assert.doesNotMatch(reply,/hangup|,record,/);return reply;
  };
  await press(person.user.code);const menu=await press(person.pin);
  return {press,menu};
 }
 const ordinary=await caller('regular',other),pilot=await caller('test-owner',f);
 const ordinaryHome=r=>{assert.doesNotMatch(r,/כותבים עתירה|מדברים עם ליין/);assert.match(r,/המסמכים והעתירות שלי.*הדואר הקולי.*עדכונים/);};
 ordinaryHome(ordinary.menu);
 for(const [branch,child,pattern] of [['2','2',/אין פריטים/],['2','3',/אין פריטים/],['4','2',/אין|עדיין/],['4','3',/אין אנשי קשר/],['5','1',/אין הודעות/],['5','2',/ללא חיוב/]]){
  await ordinary.press(branch);assert.match(await ordinary.press(child),pattern);
  ordinaryHome(await ordinary.press('8'));
 }
 for(const b of BRANCHES){
  await ordinary.press(b.digit);
  assert.match(await ordinary.press(b.digit==='5'?'3':'1'),/עדיין לא זמינה/);
  ordinaryHome(await ordinary.press('8'));
  const pilotBranch=await pilot.press(b.digit);
  if(b.digit==='4')assert.match(pilotBranch,/טיוטה/);
  if(b.digit==='1')assert.match(pilotBranch,/שיוך|התאמ/);
  assert.match(await pilot.press('8'),/כותבים עתירה.*מדברים עם ליין/);
 }
 assert.equal(f.store.list('draft').length,0);
 assert.equal(f.store.list('conversation').length,0);
 assert.equal(f.store.list('delivery').length,0);
});
test('regular subscriber outside pilot mode can use all five branches without sending',async t=>{
 const f=setup(t);
 const regular=f.service.identity.register({name:'משתמש רגיל',identity:'987654321',prison:'בדיקה',prisonerNumber:'456',freeMembership:true},'owner');
 const uid=regular.user.id;
 f.service.setDestination({name:'בית משפט לדוגמה',prisons:['בדיקה'],fax:'031234567',verifiedSource:'בדיקה'},'owner');
 f.service.approveContact(uid,{name:'איש קשר',email:'recipient@example.test'},'owner');
 f.service.providers.chat=async()=> 'תשובה למשתמש';
 const {press,settle}=await memberFlow(t,{...f,...regular},false,undefined,'regular-active');
 const keys=async seq=>{let r;for(const d of seq)r=await press(d);return r;};
 assert.match(await keys('121'),/בית משפט לדוגמה/);
 assert.match(await keys('821'),/טיוטה|עתירה|הקישו אחת/);
 const recording=await keys('8311');
 const file=recording.match(/,record,\/98,(ML[a-f0-9]{20}),no/);
 assert.ok(file,recording);
 await press('ivr2:/98/'+file[1]+'.wav');
 assert.match(await settle(),/תשובה למשתמש/);
 const again=(await settle()).match(/,record,\/98,(ML[a-f0-9]{20}),no/);
 assert.ok(again);
 f.service.providers.transcribe=async()=> 'חזרה לתפריט';
 await press('ivr2:/98/'+again[1]+'.wav');await settle();
 assert.match(await keys('41'),/איש קשר/);
 assert.match(await keys('852'),/ללא חיוב/);
 assert.equal(f.store.list('draft',uid).length,1);
 assert.equal(f.store.list('conversation',uid).length,1);
 assert.equal(f.store.list('conversation',f.user.id).length,0);
 assert.equal(f.store.list('delivery').length,0);
});
test('temporary subscriber grant allows voice but keeps pilot mail private and expires during a call',async t=>{
 const f=setup(t);
 const regular=f.service.identity.register({name:'מנוי',identity:'987654321',prison:'בדיקה',prisonerNumber:'456'},'owner');
 process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;process.env.YEMOT_PILOT_FAMILY_MAIL='yes';
 const grant=f.store.create('voice-test','staff',{id:'single',userId:regular.user.id,pilot:f.user.code,until:Date.now()+86400000});
 f.service.providers.supports=()=>true;
 f.service.providers.familyMail=async()=>assert.fail('unauthorized mail');
 f.service.approveContact(regular.user.id,{name:'קשר',email:'test@example.test'},'owner');
 const {press}=await memberFlow(t,{...f,...regular},true);
 assert.match(await press('4'),/טיוטה.*ללא שליחה/);
 await press('1');await press('1');
 const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/);
 assert.ok(file);
 const prompt=await press('ivr2:/98/'+file[1]+'.wav');
 assert.match(prompt,/הטיוטה נשמרה/);
 assert.doesNotMatch(prompt,/לאישור ושליחה/);
 await press('8');await press('3');assert.match(await press('1'),/להקלטה/);
 await press('8');
 f.store.put('voice-test',{...grant,until:Date.now()-1});
 assert.doesNotMatch(await press('3'),/שיחה חדשה/);
 assert.match(await press('1'),/עדיין לא זמינה/);
});

test('consolidated owner settings separate regular speech from pilot mail and never enable filing',async t=>{
 const f=setup(t);enableMemberMenu();
 const regular=f.service.identity.register({name:'רגיל',identity:'987654321',prison:'אחר',prisonerNumber:'456',freeMembership:true},'owner');
 process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
 process.env.YEMOT_LINE_AUDIO_DIR='/98';process.env.YEMOT_LINE_AUDIO_TOKEN='z'.repeat(45);
 f.service.providers.transcribe=async()=> 'בדיקה';
 f.service.providers.familyMail=async()=>assert.fail('unexpected mail');
 f.service.providers.supports=()=>true;
 const build=()=>createYemotLine(f.service,{workflows:true,delivery:true});
 const line=build();
 const change=(key,enable,revision)=>line.configure({key,enable,confirmed:true,revision},'owner');
 assert.equal(line.overview().member,true);
 assert.equal(line.overview().regular,1);assert.equal(line.overview().regularAudio,false);
 assert.throws(()=>change('mail',true,0));
 f.service.approveContact(f.user.id,{name:'משפחה',email:'family@example.test'},'owner');
 change('mail',true,0);
 assert.equal(build().overview().pilotMail,true);
 assert.throws(()=>change('members',true,0));
 change('members',true,1);
 const r=build().overview();
 assert.ok(r.regularAudio&&r.pilotMail);assert.ok(!r.petitionFax&&!r.petitionEmail);
 const form=new URLSearchParams();
 let response=await line.handle('joined',form,true);
 const press=async d=>{form.set(field(response),d);response=await line.handle('joined',form,true);return response;};
 await press(regular.user.code);assert.match(await press(regular.pin),/מדברים עם ליין/);
 assert.match(await press('4'),/טיוטה.*ללא שליחה/);
 await press('8');change('members',false,2);
 assert.doesNotMatch(await press('3'),/שיחה חדשה/);
 assert.equal(line.overview().pilotMail,true);
 change('mail',false,3);assert.equal(line.overview().pilotMail,false);
 assert.equal(f.store.list('delivery').length,0);
});

for(const revoke of [false,true])test('regular family mail requires personal permission and caller confirmation, revoke='+revoke,async t=>{
 const f=setup(t),sent=[];
 process.env.YEMOT_AUDIO_PILOT_CODE=f.user.code;
 const reg=f.service.identity.register({name:'רגיל',identity:'987654321',prison:'דוגמה',prisonerNumber:'456'},'owner');
 const uid=reg.user.id;
 f.service.providers.supports=ch=>ch==='email';
 f.service.providers.familyMail=async m=>{sent.push(m);return {status:'accepted_by_mail_server'};};
 f.store.create('voice-test','staff',{id:'single',userId:uid,pilot:f.user.code,until:Date.now()+60000});
 const {press,settle,call}=await memberFlow(t,{...f,...reg});
 const line=createYemotLine(f.service,{workflows:true});
 const set=(enable,revision)=>line.configure({key:'memberMail',userId:uid,enable,revision,confirmed:true},'owner');
 assert.throws(()=>set(true,0));
 f.service.approveContact(uid,{name:'רחל',email:'regular@example.test'},'owner');
 assert.match(await press('4'),/ללא שליחה/);await press('8');
 set(true,0);assert.throws(()=>set(false,0));
 assert.equal(line.overview().pilotMail,false);
 assert.match(await press('4'),/לכתיבת מייל/);
 await press('1');await press('1');
 const file=(await press('1')).match(/,record,\/98,(ML[a-f0-9]{20}),no/);
 await press('ivr2:/98/'+file[1]+'.wav');
 assert.match(await settle(),/לאישור ושליחה/);
 assert.equal(sent.length,0);
 if(revoke)set(false,1);
 await press('1');
 assert.match(await settle(),revoke?/השליחה אינה זמינה/:/שרת המייל קיבל/);
 await call();assert.equal(sent.length,revoke?0:1);
 if(!revoke)assert.equal(sent[0].to,'regular@example.test');
 assert.equal(f.store.list('delivery').length,0);
});

import {editBook} from '../../src/mirkam/phonebook.js';
for(const scenario of ['ok','no approval','wrong account','revoked','changed','back','missing route','invalid route','expired'])test('phonebook 6 '+scenario,async t=>{
 const f=setup(t),id=f.user.id,phone='0500000000',owner={role:'owner',actor:'owner'};
 const edit=data=>editBook(f.store,id,owner,data);
 if(scenario!=='no approval'){
   edit({action:'grant',revision:0,confirm:true});
   edit({action:'assign',revision:1,confirm:true,digit:'1',name:'מאיה',phone});
 }
 if(scenario==='expired')f.store.put('user',{...f.store.get('user',id),trialUntil:1,membership:'trial'});
 if(scenario!=='missing route')process.env.YEMOT_VIP_ROUTES=JSON.stringify([{userId:scenario==='wrong account'?'other':id,approved:true,phone,folder:scenario==='invalid route'?'/123&x':'/321'}]);
 const {press,call}=await memberFlow(t,f);
 const main=await call();
 if(['no approval','wrong account','missing route','invalid route','expired'].includes(scenario)){
   assert.doesNotMatch(main,/ספר הטלפונים/);
   assert.doesNotMatch(await press('6'),/מאיה|go_to_folder/);return;
 }
 assert.match(main,/ספר הטלפונים/);
 const menu=await press('6');assert.match(menu,/מאיה/);assert.doesNotMatch(menu,/0500000000|321/);
 if(scenario==='revoked')edit({action:'revoke',revision:2});
 if(scenario==='changed')edit({action:'assign',revision:2,confirm:true,digit:'1',name:'אחר',phone:'0500000001'});
 if(scenario==='ok'){
   assert.doesNotMatch(await press('9'),/go_to_folder/);
   assert.equal(await press('1'),'go_to_folder=/321');
   assert.equal(f.store.list('call')[0].token,null);
 }else assert.match(await press(scenario==='back'?'8':'1'),/כותבים עתירה/);
});

test('dual account keeps personal speech after trial, separates VIP 6 and oversight 9, rechecks role',async t=>{
 const f=setup(t),id=f.user.id;
 process.env.YEMOT_AUDIO_PILOT_CODE='000000';
 f.service.oversight.grant(id,'owner');
 f.store.put('user',{...f.store.get('user',id),combinedLine:true,trialUntil:1});
 const other=f.service.identity.register({name:'אחר',identity:'987654321',prison:'בדיקה',prisonerNumber:'456'},'owner');
 const {press,call}=await memberFlow(t,f);
 assert.match(await call(),/לפיקוח, הקישו תשע/);
 assert.doesNotMatch(await press('6'),/מצב שירות|שיחות משתמש/);
 assert.match(await press('3'),/שיחה חדשה/);
 await press('8');
 assert.match(await press('9'),/שיחות משתמש/);
 assert.match(await press('2'),/שש ספרות/);
 assert.match(await press(other.user.code),/אין פריטים שמורים/);
 await press('8');
 const edit=data=>editBook(f.store,id,{role:'owner',actor:'owner'},data);
 edit({action:'grant',revision:0,confirm:true});
 edit({action:'assign',revision:1,confirm:true,digit:'1',name:'מאיה',phone:'0500000000'});
 process.env.YEMOT_VIP_ROUTES=JSON.stringify([{userId:id,approved:true,phone:'0500000000',folder:'/321'}]);
 assert.match(await press('6'),/מאיה/);
 assert.match(await press('8'),/לפיקוח/);
 assert.match(await press('9'),/שיחות משתמש/);
 f.store.put('user',{...f.store.get('user',id),combinedLine:false});
 assert.equal(await call(),end);
});

test('member capacity admits four callers, keeps active sessions and releases a slot on hangup',async t=>{
  const f=setup(t);
  enableMemberMenu();
  const line=createYemotLine(f.service);
  const send=(id,data={})=>line.handle(id,new URLSearchParams(data),true);
  const ids=['one','two','three','four'];
  const prompts=await Promise.all(ids.map(id=>send(id)));
  assert.equal(new Set(prompts.map(field)).size,4);
  assert.equal(await send('five',{YEMOT_MAX_ACTIVE_CALLS:'8'}),end);
  assert.match(await send(ids[1],{[field(prompts[1])]:f.user.code}),/הקוד האישי/);
  assert.deepEqual(line.overview().capacity,{active:4,limit:4,rejected:1});
  await send(ids[0],{hangup:'yes'});
  await send(ids[0],{hangup:'yes'});
  assert.equal(line.overview().capacity.active,3);
  field(await send('six'));
  assert.equal(line.overview().capacity.active,4);
});

test('member capacity is bounded, respects operator setting, expires abandoned sessions and preserves test cap',async t=>{
  const f=setup(t);
  enableMemberMenu();
  for(const invalid of ['0','9','-1','NaN','2.5','']){
    process.env.YEMOT_MAX_ACTIVE_CALLS=invalid;
    assert.equal(createYemotLine(f.service).overview().capacity.limit,2);
  }
  process.env.YEMOT_MAX_ACTIVE_CALLS='8';
  let clock=Date.now();
  const line=createYemotLine(f.service,{now:()=>clock});
  const send=id=>line.handle(id,new URLSearchParams(),true);
  for(let i=0;i<8;i++)field(await send('caller'+i));
  assert.equal(await send('overflow'),end);
  clock+=16*60_000;
  field(await send('later'));
  assert.deepEqual(line.overview().capacity,{active:1,limit:8,rejected:1});
  delete process.env.YEMOT_MEMBER_MENU_ENABLED;
  assert.equal(createYemotLine(f.service).overview().capacity.limit,2);
});

test('four independent subscribers authenticate simultaneously and continue after one disconnects',async t=>{
  const f=setup(t);
  enableMemberMenu();
  const subscribers=[f,...['987654321','123456782','000000018'].map((identity,i)=>({...f,
    ...f.service.identity.register({name:'בדיקה '+i,identity,prison:'בדיקה',prisonerNumber:String(700+i),freeMembership:true},'owner')
  }))];
  const calls=await Promise.all(subscribers.map((user,i)=>login(user,'subscription'+i)));
  assert.equal(new Set(calls.map(c=>field(c.menu))).size,4);
  assert.equal(await f.post('busy'),end);
  await f.post('subscription1',{hangup:'yes'});
  field(await f.post('next'));
  for(const i of [0,2,3]){
    await calls[i].press('5');
    assert.match(await calls[i].press('2'),i===0?/תקופת ניסיון/:/ללא חיוב/);
  }
});

test('line activity counts distinct signed-in callers and only emits aggregate stages',async t=>{
 const f=setup(t);enableMemberMenu();
 const line=createYemotLine(f.service);
 const api={...f,post:(id,body)=>line.handle(id,new URLSearchParams(body),true)};
 const a=await login(api,'privateA');
 await a.press('4');
 await api.post('privateB');
 let state=line.activity();
 assert.equal(state.users,1);
 assert.deepEqual(state.stages,{mail:1,login:1});
 assert.equal(state.admitted,2);
 assert.equal(state.active,2);
 assert.equal(JSON.stringify(state).includes('private'),false);
 assert.equal(JSON.stringify(state).includes(f.user.id),false);
 assert.equal(state.lastExit,null);
 await api.post('privateA',{hangup:'yes'});
 assert.equal(line.activity().lastExit.reason,'providerHangup');
 assert.deepEqual(Object.keys(line.activity().lastExit),['at','reason']);
 assert.equal(line.activity().users,0);
 assert.deepEqual(line.activity().stages,{login:1});
 await api.post('c');await api.post('d');await api.post('e');
 await api.post('overflow');
 state=line.activity();
 assert.equal(state.rejected,1);
 assert.equal(state.admitted,5);
 assert.ok(state.lastRejectedAt>=state.lastAdmittedAt);
});

test('4 1 to 4 2: Hebrew reply is heard once in the correct mailbox even with a shared family address',async t=>{
  const {press,dictate,sent,f,contact}=await pilotMail(t);
  await press('4');await press('1');await press('1');
  await dictate('הודעה מקורית');await press('1');
  assert.equal(sent.length,1);
  const other=f.service.identity.register({name:'שנייה',identity:'987654321',prison:'בדיקה',prisonerNumber:'456'},'owner');
  const relative=f.service.approveContact(other.user.id,{name:'רחל',email:contact.email},'owner');
  const outgoing=f.service.compose(other.user.id,relative.id,'שיחה אחרת');
  f.store.put('message',{...outgoing,status:'accepted_by_mail_server'});
  const parser=fileURLToPath(new URL('../mail/read-family-inbox.py',import.meta.url));
  const inbox=createFamilyInbox(f.service,{enabled:()=>true,read:async ({parents})=>{
    const {stdout}=await promisify(execFile)('python3',['-I','-c',String.raw`
import json,runpy,sys
from email.message import EmailMessage
parse=runpy.run_path(sys.argv[1])['parse_reply']
parents,ids=json.loads(sys.argv[2])
result=[]
for uid,parent in enumerate(ids,1):
    msg=EmailMessage()
    msg['From']='family@example.test'
    msg['Message-ID']=f'<reply{uid}@example.test>'
    msg['In-Reply-To']=f'<{parent}@mirkam.invalid>'
    msg['Authentication-Results']='mx.google.com; dmarc=pass header.from=example.test'
    msg.set_content(('תשובה מהבית' if uid==1 else 'תשובה פרטית אחרת')+'\n\nבתאריך אתמול מאת <line@gmail.com>:\n> הודעה מקורית')
    item,reason=parse(msg.as_bytes(),parents,uid)
    assert item,reason
    result.append(item)
print(json.dumps(result))
`,parser,JSON.stringify([parents,[sent[0].idempotencyKey,outgoing.id]])],{timeout:5000,encoding:'utf8'});
    const replies=JSON.parse(stdout);
    return {ok:true,uidValidity:42,cursor:2,scanned:2,pending:false,skipped:{},replies};
  }});
  t.after(()=>inbox.close());
  const first=await inbox.sync();assert.equal(first.lastImported,2,JSON.stringify(first));
  assert.equal((await inbox.sync()).lastImported,0);
  for(const [id,expected] of [[f.user.id,'תשובה מהבית'],[other.user.id,'תשובה פרטית אחרת']]){
    assert.deepEqual(f.store.list('message',id).filter(m=>m.direction==='incoming').map(m=>m.text),[expected]);
  }
  await press('4');
  const heard=await press('2');
  assert.match(heard,/תשובה מהבית/);
  assert.doesNotMatch(heard,/פרטית אחרת|הודעה מקורית|example/);
});

for(const scenario of ['ok','cancel','reassign','expired','legacy','other-key'])test('direct key 3 owner-authorized calls '+scenario,async t=>{
 const f=setup(t),id=f.user.id,owner={role:'owner',actor:'owner'};
 delete process.env.YEMOT_VIP_ROUTES;
 const edit=data=>editBook(f.store,id,owner,data);
 const u=f.store.get('user',id);
 f.store.put('user',{...u,name:'מארק',membership:'free'});
 edit({action:'grant',confirm:true,revision:0});
 const assign={action:'assign',digit:'3',name:'מאיה',phone:'0500000000',confirm:true,revision:1};
 edit(assign);
 const grant={action:'allowRecurring',digit:'3',revision:2,confirm:true,authorized:true};
 assert.throws(()=>edit({...grant,authorized:false}));
 assert.throws(()=>editBook(f.store,id,{role:'support'},grant));
 assert.throws(()=>edit({...grant,digit:'4'}));
 assert.throws(()=>edit({...grant,action:'allowOnce'}));
 if(['expired','legacy'].includes(scenario))f.store.put('vip-phonebook',{...f.store.get('vip-phonebook',id),onceUntil:Date.now()+3600000});
 else edit(grant);
 if(scenario==='other-key')edit({...assign,digit:'1',name:'אחר',phone:'0500000001',revision:3});
 const {press,call,activity}=await memberFlow(t,f);
 const menu=await press('6');
 assert.match(menu,/מאיה/);
 assert.doesNotMatch(menu,/0500000000/);
 if(scenario==='cancel')edit({action:'cancelDirect',digit:'3',revision:3});
 if(scenario==='reassign')edit({...assign,revision:3,phone:'0500000001'});
 if(scenario==='expired')f.store.put('vip-phonebook',{...f.store.get('vip-phonebook',id),onceUntil:1});
 const out=await press('3');
 if(['ok','legacy','other-key'].includes(scenario)){
   assert.equal(out,'routing=0500000000');
   assert.equal(activity().lastExit.reason,'transferRequested');
   assert.equal(activity().active,0);
   assert.equal(f.store.get('vip-phonebook',id).onceUntil,0);
   assert.doesNotMatch(await call(),/routing=/);
   assert.equal(f.store.list('call')[0].token,null);
   const saved=f.store.get('vip-phonebook',id);
   if(scenario==='legacy'){assert.notEqual(saved.recurring,true);return;}
   assert.equal(saved.recurring,true);
   const second=await memberFlow(t,f,false,undefined,'fresh-session');
   assert.match(await second.press('6'),/מאיה/);
   assert.equal(await second.press('3'),'routing=0500000000');
   assert.equal(f.store.get('vip-phonebook',id).revision,saved.revision);
 }else assert.doesNotMatch(out,/routing=|050000000/);
});

test('line activity counts expiry before cleanup without changing its timestamp',async t=>{
 const f=setup(t);enableMemberMenu();
 let stamp=Date.now();
 const line=createYemotLine(f.service,{now:()=>stamp});
 await line.handle('test-expire',new URLSearchParams(),true);
 assert.equal(line.activity().active,1);
 stamp+=16*60000;
 assert.equal(line.activity().active,0);
 const expected={reason:'expired',at:stamp-60000};
 assert.deepEqual(line.activity().lastExit,expected);
 line.purge();
 assert.deepEqual(line.activity().lastExit,expected);
});

test('line activity counts journal events privately across restarts',async t=>{
 const f=setup(t);enableMemberMenu();
 let stamp=Date.now();
 const line=createYemotLine(f.service,{now:()=>stamp});
 const api={...f,post:(id,body)=>line.handle(id,new URLSearchParams(body||{ApiPhone:'0500000000'}),true)};
 await login(api,'privateCaller');
 assert.equal(line.history()[0].signedIn,true);
 assert.equal(line.history()[0].number,'0500000000');
 assert.ok(!JSON.stringify(line.overview()).includes('0500000000'));
 stamp+=70000;
 await api.post('privateCaller',{hangup:'yes',ApiPhone:'0500000001'});
 const another=createYemotLine(f.service,{now:()=>stamp});
 assert.deepEqual(another.history(),[{number:'0500000000',entered:stamp-70000,ended:stamp,reason:'providerHangup',signedIn:true}]);
 await api.post('other',[['ApiPhone','0500000001'],['ApiPhone','0500000002']]);
 assert.equal(line.history()[0].number,null);
 stamp+=8*86400000;line.purge();
 assert.deepEqual(f.store.list('line-journal'),[]);
});
