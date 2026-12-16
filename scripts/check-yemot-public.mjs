import {randomUUID} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {dirname,resolve} from 'node:path';
import {mkdir,writeFile,realpath,lstat} from 'node:fs/promises';

const origin='https://mirkam-line.159-195-86-97.sslip.io';
const names={incoming:'YEMOT_BRIDGE_TOKEN',pilot:'YEMOT_PILOT_TOKEN'};

export async function check(route, key, request=fetch) {
  if (!Object.hasOwn(names,route)) throw Error('unknown route');
  const url=origin+'/api/yemot/'+route;
  const id='preflight-'+randomUUID();
  async function post(fields={}) {
    const r=await request(url,{method:'POST',body:new URLSearchParams({ApiCallId:id,...fields}),
      redirect:'error',signal:AbortSignal.timeout(6000)});
    if (!/^text\/plain;\s*charset=utf-8$/i.test(r.headers.get('content-type')||'')) {
      await r.body?.cancel();
      throw Error('unexpected response format, HTTP '+r.status);
    }
    return r;
  }
  const denied=await post();
  await denied.body?.cancel();
  if (denied.status===503) throw Error('route unavailable or missing configuration');
  if (denied.status!==403) throw Error('unexpected access check, HTTP '+denied.status);
  if (!key) return 'access check only, no authenticated test';
  if (!/^[a-f0-9]{64}$/.test(key)) throw Error('invalid key format');
  async function ask(fields={}) {
    const response=await post({BridgeToken:key,...fields});
    if (response.status!==200) throw Error('authenticated check failed');
    return response.text();
  }
  try {
    const prompt=await ask();
    if (route==='pilot') {
      if (!/^read=t-[^\r\n=]+=ML[a-f0-9]{20},no,6,6,30,No$/.test(prompt)) throw Error('unexpected login prompt');
    } else {
      if (!/^read=t-[^\r\n=]+=MirkamTestDigit,no,1,1,10,No$/.test(prompt)) throw Error('unexpected digit prompt');
      if (await ask({MirkamTestDigit:'1'})!=='id_list_message=t-החיבור למרקם ליין הצליח') throw Error('unexpected confirmation');
    }
  } finally {
    if (await ask({hangup:'yes'})!=='') throw Error('unexpected hangup response');
  }
  return 'HTTP prompt verified, live call unverified';
}

export async function prepare(route,folder,env=process.env,request=fetch) {
  if (!Object.hasOwn(names,route)) throw Error('unknown route');
  const key=env[names[route]];
  if (!key || key===env.VOICE_ELEMENTS_BRIDGE_TOKEN || env.YEMOT_BRIDGE_TOKEN===env.YEMOT_PILOT_TOKEN)
    throw Error('missing or shared key');
  if (process.platform==='win32') throw Error('POSIX private directory required');
  const target=resolve(folder);
  let parent=await realpath(dirname(target));
  while (true) {
    try {
      const marker=await lstat(parent+'/.git');
      if (marker.isDirectory()) await lstat(parent+'/.git/HEAD');
      throw Error('refusing private output in repository');
    }
    catch (e) { if(e.code!=='ENOENT') throw e; }
    if (dirname(parent)===parent) break;
    parent=dirname(parent);
  }
  await check(route,key,request);
  await mkdir(folder,{mode:0o700});
  await writeFile(folder+'/ext.ini',[
    'type=api','api_link='+origin+'/api/yemot/'+route,'api_url_post=yes','api_add_0=BridgeToken='+key,''
  ].join('\n'),{flag:'wx',mode:0o600});
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const [option,route,folder]=process.argv.slice(2);
  if(option==='--prepare' && folder){
    try {await prepare(route,folder);console.log('Private ext.ini created locally. No IVR settings changed.');}
    catch {console.error('Preparation failed. Check deployment, keys and new output directory.');process.exitCode=1;}
  } else if (!option) {
    for (const name of Object.keys(names)) {
      try {console.log(name,await check(name));}
      catch (e) {console.error(name,e.message);process.exitCode=1;}
    }
  } else process.exitCode=1;
}
