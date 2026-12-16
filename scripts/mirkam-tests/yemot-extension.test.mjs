import test from 'node:test';
import assert from 'node:assert/strict';
import {extension} from '../yemot-extension.mjs';
const env={YEMOT_API_TOKEN:'fake-session',YEMOT_BRIDGE_TOKEN:'f'.repeat(64),YEMOT_TEST_EXTENSION:'8',YEMOT_SYSTEM_ID:'0000000000',YEMOT_NO_EXTRA_COST_CONFIRMED:'yes'};
function mock(kind){
  let reads=0, saved={};
  const writes=[];
  async function request(url,opts){
    assert.equal(opts.redirect,'error');
    assert.equal(opts.method,'POST');
    const ok=v=>Response.json({responseStatus:'OK',...v});
    if(url.endsWith('/incoming')){
      if(kind==='old')return Response.json({},{status:400});
      const p=opts.body;
      if(!p.has('BridgeToken'))return new Response('',{status:403});
      assert.equal(p.get('BridgeToken'),env.YEMOT_BRIDGE_TOKEN);
      return new Response(p.has('hangup')?'':p.has('MirkamTestDigit')?'id_list_message=t-החיבור למרקם ליין הצליח':'read=t-בדיקה=MirkamTestDigit,no,1,1,10,No');
    }
    assert.equal(new URL(url).hostname,'www.call2all.co.il');
    const body=JSON.parse(opts.body);
    assert.equal(opts.headers.Authorization,env.YEMOT_API_TOKEN);
    assert.ok(!opts.body.includes(env.YEMOT_API_TOKEN));
    if(url.endsWith('GetSession'))return ok({username:kind==='wrong'?'0000000001':env.YEMOT_SYSTEM_ID});
    if(url.endsWith('GetIVR2Dir')){
      if(body.path===(kind==='canonical'?'ivr2:/':'/')){
        reads++;
        const busy=kind==='used'||(kind==='race'&&reads===2)||writes.length;
        return ok({thisPath:'/',extIni:{type:kind==='unsafe'?'api':'menu'},dirs:kind==='alias'?[{name:'busy',what:'8'}]:busy?[{name:'8'}]:[]});
      }
      return ok({thisPath:body.path,extIni:kind==='mismatch'?{}:saved});
    }
    assert.ok(url.endsWith('UpdateExtension'));
    writes.push(body.path);
    saved=body;
    if(kind==='timeout')throw Error('fake-session');
    return ok({});
  }
  return {writes,request};
}
for (const [mode,error] of [['alias','EXTENSION_OCCUPIED'],['wrong','WRONG_SYSTEM'],['unsafe','UNVERIFIED_MENU'],['used','EXTENSION_OCCUPIED'],['race','MENU_CHANGED'],['old','BRIDGE_NOT_READY'],['cost','COST_UNCONFIRMED'],['root','INVALID_TARGET']]){
  test('no write for '+mode,async()=>{
    const m=mock(mode);
    const config={...env};
    if(mode==='cost') delete config.YEMOT_NO_EXTRA_COST_CONFIRMED;
    if(mode==='root')config.YEMOT_TEST_EXTENSION='/';
    await assert.rejects(extension(config,true,m.request),{message:error});
    assert.equal(m.writes.length,0);
  });
}
for(const mode of ['timeout','mismatch'])test('single attempt on '+mode,async()=>{
  const m=mock(mode);
  await assert.rejects(extension(env,true,m.request),{message:'WRITE_UNCONFIRMED_CHECK_BEFORE_RETRY'});
  assert.deepEqual(m.writes,['ivr2:/8']);
});
test('dry run, verified creation and repeat without overwrite',async()=>{
  const m=mock();
  assert.equal(await extension(env,false,m.request),'AVAILABLE_NO_CHANGE');
  assert.equal(m.writes.length,0);
  assert.equal(await extension(env,true,m.request),'PROBE_SETTINGS_VERIFIED_CALL_UNTESTED');
  assert.equal(await extension(env,true,m.request),'EXISTING_CONFIGURATION_MATCHES');
  assert.deepEqual(m.writes,['ivr2:/8']);
});

test('accept the full IVR root in read-only mode and reject a child as root',async()=>{
  const m=mock('canonical');
  assert.equal(await extension({...env,YEMOT_ROOT_PATH:'ivr2:/'},false,m.request),'AVAILABLE_NO_CHANGE');
  await assert.rejects(extension({...env,YEMOT_ROOT_PATH:'ivr2:/8'},true,m.request),{message:'INVALID_ROOT'});
  assert.equal(m.writes.length,0);
});
