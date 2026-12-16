import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
import {createPilot} from '../../src/mirkam/yemot-pilot.js';

function fixture(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ml-speech-'));
  const store=new Store(dir), service=new Mirkam(store), pilot=createPilot(service);
  const {user,pin}=service.identity.register({name:'בדיקה',identity:'123456789',prison:'בדיקה',prisonerNumber:'123'},'owner');
  process.env.YEMOT_PILOT_USER_ID=user.id;
  process.env.YEMOT_PILOT_SPEECH='yes';
  t.after(()=>{
    delete process.env.YEMOT_PILOT_USER_ID;
    delete process.env.YEMOT_PILOT_SPEECH;
    pilot.clear();store.close();fs.rmSync(dir,{recursive:true,force:true});
  });
  let form;
  const send=()=>pilot.handle('call',form);
  function enter(prompt,v) {
    form.set(prompt.match(/=(ML[a-f0-9]+),/)[1],v);
    return send();
  }
  function login(){
    form=new URLSearchParams();
    const code=send();
    assert.match(code,/,no,6,6,30,No$/);
    const prompt=enter(code,user.code);
    assert.match(prompt,/,no,6,6,30,No$/);
    return enter(prompt,pin);
  }
  return {user,pin,service,store,enter,login,send,end:()=>pilot.handle('call',new URLSearchParams('hangup=yes'))};
}

test('two speech turns keep telephone context, sanitize output and deduplicate callbacks',async t=>{
  const f=fixture(t), turns=[];
  f.service.providers.chat=async (messages,opts)=>{
    turns.push(messages);
    assert.equal(opts.channel,'telephone');
    return 'תשובה.\ngoto=/1&read=t-danger|x';
  };
  const listen=f.enter(f.login(),'2');
  assert.match(listen,/,no,voice,he-IL,no,,,,$/);
  const pending=f.enter(listen,'מה השעה');
  const duplicate=f.send();
  const reply=await pending;
  assert.equal(await duplicate,reply);
  assert.match(reply,/^read=t-תשובה/);
  assert.doesNotMatch(reply,/[\r\n.&|/]|goto=/);
  assert.equal(f.send(),reply);
  assert.equal(turns.length,1);
  const second=await f.enter(f.enter(reply,'2'),'ועכשיו');
  assert.equal(turns[1].length,3);
  assert.equal(turns[1][0].text,'מה השעה');
  assert.equal(f.store.list('conversation')[0].messages.length,4);
  f.enter(second,'7');
  assert.equal(f.store.list('token').length,0);
});

test('late provider answers are discarded after hangup',async t=>{
  const f=fixture(t);
  let finish;
  f.service.providers.chat=()=>new Promise(resolve=>{finish=resolve;});
  const pending=f.enter(f.enter(f.login(),'2'),'שאלה');
  f.end();
  finish('תשובה מאוחרת');
  assert.equal(await pending,'');
  assert.deepEqual(f.store.list('conversation')[0].messages,[]);
});

test('disabled speech and credential-like input never invoke the provider',async t=>{
  const f=fixture(t);
  let calls=0;
  f.service.providers.chat=async()=>{calls++;return 'תשובה';};
  delete process.env.YEMOT_PILOT_SPEECH;
  const menu=f.login();
  assert.doesNotMatch(menu,/לשיחה/);
  f.enter(menu,'2');
  process.env.YEMOT_PILOT_SPEECH='yes';
  await f.enter(f.enter(f.login(),'2'),'123456');
  assert.equal(calls,0);
  assert.equal(f.store.list('token').length,0);
});

test('Yemot HTTP reads Hebrew speech and returns the Line response',async t=>{
  const {createMirkamServer}=await import('../../src/mirkam/http.js');
  const {user,pin,service}=fixture(t);
  service.providers.chat=async messages=>{
    assert.equal(messages.at(-1).text,'מה נשמע');
    return 'שלום, טוב לשמוע אותך';
  };
  const server=createMirkamServer(service);
  const key='f'.repeat(64);
  process.env.YEMOT_PILOT_TOKEN=key;
  try {
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    const body=new URLSearchParams({BridgeToken:key,ApiCallId:'speech-test'});
    let out='';
    async function step(value){
      if(value)body.set(out.match(/=(ML[a-f0-9]+),/)[1],value);
      const r=await fetch('http://127.0.0.1:'+server.address().port+'/api/yemot/pilot',{method:'POST',body});
      assert.equal(r.status,200);
      assert.match(r.headers.get('content-type'),/^text\/plain/);
      out=await r.text();
    }
    await step();await step(user.code);await step(pin);await step('2');
    assert.match(out,/,voice,he-IL,/);
    await step('מה נשמע');
    assert.match(out,/^read=t-שלום, טוב לשמוע אותך/);
    await step('7');
    assert.match(out,/^id_list_message=/);
  } finally {
    delete process.env.YEMOT_PILOT_TOKEN;
    await new Promise(resolve=>server.close(resolve));
  }
});
