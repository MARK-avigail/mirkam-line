import {pathToFileURL} from 'node:url';
import {check} from './check-yemot-public.mjs';

const api='https://www.call2all.co.il/ym/api/';
const origin='https://mirkam-line.159-195-86-97.sslip.io';
const fail=code=>{throw new Error(code);};
export async function extension(env,apply=false,request=fetch){
  const token=env.YEMOT_API_TOKEN;
  const system=env.YEMOT_SYSTEM_ID;
  const digit=env.YEMOT_TEST_EXTENSION;
  const key=env.YEMOT_BRIDGE_TOKEN;
  if (!/^0[0-9]{9}$/.test(system||'') || !/^[1-9]$/.test(digit||'')) fail('INVALID_TARGET');
  if (!token || /[:\s]/.test(token) || !/^[a-f0-9]{64}$/.test(key||'') ||
      [token,env.YEMOT_PILOT_TOKEN,env.VOICE_ELEMENTS_BRIDGE_TOKEN].includes(key)) fail('INVALID_CONFIGURATION');
  async function call(name,data={}) {
    try {
      const response=await request(api+name,{method:'POST',redirect:'error',
        headers:{'content-type':'application/json',Authorization:token},signal:AbortSignal.timeout(7000),
        body:JSON.stringify(data)});
      if(!response.ok) fail('HTTP');
      const value=await response.json();
      if(value.responseStatus!=='OK') fail('STATUS');
      return value;
    } catch { fail('PROVIDER_CHECK_FAILED'); }
  }
  try {await check('incoming',key,request);} catch {fail('BRIDGE_NOT_READY');}
  const session=await call('GetSession');
  if(session.username!==system) fail('WRONG_SYSTEM');
  const path='ivr2:/'+digit;
  const settings={type:'api',api_link:origin+'/api/yemot/incoming',api_url_post:'yes',api_add_0:'BridgeToken='+key};
  async function verify(){
    const current=await call('GetIVR2Dir',{path});
    return [path,'/'+digit].includes(current.thisPath) &&
      Object.entries(settings).every(([name,value])=>current.extIni?.[name]===value) &&
      !Object.keys(current.extIni).some(k=>k.startsWith('api_add_') && k!=='api_add_0');
  }
  async function free(){
    const rootPath=env.YEMOT_ROOT_PATH || '/';
    if (!['/','ivr2:','ivr2:/'].includes(rootPath)) fail('INVALID_ROOT');
    const root=await call('GetIVR2Dir',{path:rootPath});
    if(!['ivr2:','ivr2:/','/'].includes(root.thisPath)||root.extIni?.type!=='menu'||
        !Array.isArray(root.dirs)||root.dirs.some(d=>!d || typeof d.name!=='string'||!d.name || d.name.includes('/')))
      fail('UNVERIFIED_MENU');
    return !root.dirs.some(d=>d.name===digit || d.what===path || d.what==='/'+digit || d.what===digit);
  }
  if(!await free()){
    if(await verify()) return 'EXISTING_CONFIGURATION_MATCHES';
    fail('EXTENSION_OCCUPIED');
  }
  if(!apply) return 'AVAILABLE_NO_CHANGE';
  if(env.YEMOT_NO_EXTRA_COST_CONFIRMED!=='yes') fail('COST_UNCONFIRMED');
  if(!await free()) fail('MENU_CHANGED');
  // UpdateExtension is an upsert. Only run in an exclusive administration window.
  // Never repeat a write on timeout or delete anything during recovery.
  try {
    await call('UpdateExtension',{path,...settings});
    if(!await verify()) fail('UNVERIFIED');
  } catch {fail('WRITE_UNCONFIRMED_CHECK_BEFORE_RETRY');}
  return 'PROBE_SETTINGS_VERIFIED_CALL_UNTESTED';
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const args=process.argv.slice(2);
  if(args.length && (args.length!==1||args[0]!=='--create-probe'))process.exitCode=1;
  else try {console.log(await extension(process.env,args.length===1));}
  catch(e){console.error(/^[A-Z_]+$/.test(e.message)?e.message:'CHECK_FAILED');process.exitCode=1;}
}
