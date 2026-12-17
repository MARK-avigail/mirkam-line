// Exercise a private, disposable copy over loopback. Never use production data.
import {randomBytes} from 'node:crypto';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {once} from 'node:events';
import {Store} from '../src/mirkam/store.js';
import {Mirkam} from '../src/mirkam/service.js';
import {BRANCHES} from '../src/mirkam/workflow.js';
import {createMirkamServer} from '../src/mirkam/http.js';

for(const k of Object.keys(process.env))if(!['PATH','HOME','TMPDIR','LANG'].includes(k))delete process.env[k];
const dir=mkdtempSync(join(tmpdir(),'ml-accept-'));
const check=value=>{if(!value)throw Error('unexpected response');};
let server,store,stage='INIT';
try{
  store=new Store(dir,randomBytes(32).toString('base64'));
  const service=new Mirkam(store);
  const {user,pin}=service.identity.register({name:'בדיקת קו',identity:'123456789',prison:'בדיקה',prisonerNumber:'123'},'owner');
  const token=randomBytes(32).toString('hex');
  server=createMirkamServer(service);
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  const url='http://127.0.0.1:'+server.address().port+'/api/yemot/line';
  const form=new URLSearchParams({ApiCallId:randomBytes(16).toString('hex')});
  async function send(status=200){
    const response=await fetch(url,{method:'POST',body:form,signal:AbortSignal.timeout(4000),redirect:'error'});
    check(response.status===status && response.headers.get('content-type')==='text/plain; charset=utf-8');
    return response.text();
  }
  stage='ACCESS';
  await send(503);
  Object.assign(process.env,{YEMOT_LINE_TEST_ENABLED:'yes',YEMOT_LINE_TEST_USER_ID:user.id,YEMOT_LINE_TOKEN:token});
  await send(403);
  form.set('BridgeToken',token);
  stage='LOGIN';
  let prompt=await send();
  async function press(digit){
    const field=prompt.match(/=(ML[a-f0-9]{20}),no,/);
    check(field);
    form.set(field[1],digit);
    prompt=await send();
    check(!prompt.includes(token)&&!prompt.includes(pin));
  }
  check(prompt.startsWith('read=')&&/קוד ה?משתמש/.test(prompt));
  await press(user.code);
  check(prompt.includes('הקוד האישי'));
  await press(pin);
  check(BRANCHES.length===5 && BRANCHES.every(b=>prompt.includes(b.title)));
  stage='ZERO';
  await press('0');
  check(prompt.includes(BRANCHES[0].title)&&!prompt.includes('go_to_folder'));
  for(const branch of BRANCHES){
    stage='MENU_'+branch.digit;
    await press(branch.digit);
    check(branch.children.every(c=>prompt.includes(c.title)));
    check(await send()===prompt);
    await press('8');
    check(BRANCHES.every(b=>prompt.includes(b.title)));
  }
  stage='END';
  await press('7');
  check(prompt.endsWith('go_to_folder=hangup'));
  form.set('hangup','yes');
  check(await send()===''&&store.list('token').length===0&&store.list('delivery').length===0);
  console.log('ISOLATED_HTTP_LOGIN_ZERO_MENU_1_5_EXIT_OK');
}catch{
  console.error('ISOLATED_HTTP_FAILED_'+stage);
  process.exitCode=1;
}finally{
  if(server?.listening){const done=once(server,'close');server.close();await done;}
  store?.close();
  rmSync(dir,{recursive:true,force:true});
}
