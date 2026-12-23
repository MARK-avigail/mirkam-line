"""Read-only local comparison and empty validation requests. Never send a prompt or audio."""
import json, os, stat, subprocess, sys, re
from pathlib import Path

NODE=r"""
const env=process.env;
function reason(body,raw){
 const e=body?.error||body;
 const info=[e?.code,e?.type,e?.message,e?.detail,typeof e==='string'?e:'',body?null:raw.slice(0,800)].join(' ').toLowerCase();
 if(/ip[_ -](address|allowlist|not authorized|not_authorized|not allowed)|allowlist|ip restriction/.test(info))return 'IP_POLICY';
 if(/invalid_api_key|incorrect api key|invalid api key|key.*(revoked|expired|deactivated)|revoked.*key/.test(info))return 'KEY_REJECTED';
 if(/missing scope|insufficient.permission|permission.denied|restricted key/.test(info))return 'PERMISSION';
 if(/organization|project|account.deactivated/.test(info))return 'ACCOUNT_SCOPE';
 if(/missing.*(bearer|authentication|authorization)|no api key|missing_api_key|didn.t provide an api key/.test(info))return 'AUTH_HEADER_MISSING';
 if(/quota|credit_balance|spend_limit/.test(info))return 'BILLING_LIMIT';
 if(/invalid_request_error|missing_required_parameter|field required|missing.*(file|model|messages)/.test(info))return 'INPUT_VALIDATION';
 return body?'OTHER_JSON':raw?'NOT_JSON':'EMPTY';
}
async function inspect(path){
 // No model, messages or audio file. A validation response is not a successful inference.
 const audio=path==='audio/transcriptions';
 const body=audio?new FormData():'{}';
 const headers={Authorization:'Bearer '+env.OPENAI_API_KEY,Accept:'application/json'};
 if(!audio)headers['Content-Type']='application/json';
 try{
  const r=await fetch('https://api.openai.com/v1/'+path,{headers,method:'POST',body,redirect:'error',signal:AbortSignal.timeout(10000)});
  const raw=await r.text();let obj;
  try{obj=JSON.parse(raw)}catch{}
  const id=r.headers.get('x-request-id')||'';
  return [r.status,reason(obj,raw),/^req_[a-f0-9]{32}$/.test(id)?id:'-'];
 }catch{return [0,'NETWORK','-'];}
}
(async()=>{
 const results=[];
 for(const path of ['chat/completions','audio/transcriptions'])results.push(await inspect(path));
 console.log(JSON.stringify(results));
})().catch(()=>process.exit(1));
"""

def run(*args):
    return subprocess.run(args,capture_output=True,check=True,timeout=30).stdout

def config(path,env):
    meta=path.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.geteuid() or meta.st_mode & 0o077:
        return 'FILE_PERMISSIONS_REVIEW'
    def key(lines):
        values=[line.partition('=')[2] for line in lines if line.startswith('OPENAI_API_KEY=')]
        return values[0] if len(values)==1 else None
    app=key(env)
    disk=key(path.read_text().splitlines())
    if not app or not disk:return 'SETTING_MISSING_OR_DUPLICATE'
    if app!=disk:return 'CONFIG_MISMATCH'
    if not re.fullmatch('sk-[a-zA-Z0-9_.=-]{16,512}',app):return 'FORMAT_REVIEW'
    return 'CONFIG_MATCH'

def report(raw):
    allowed=set('IP_POLICY KEY_REJECTED PERMISSION ACCOUNT_SCOPE AUTH_HEADER_MISSING BILLING_LIMIT INPUT_VALIDATION OTHER_JSON NOT_JSON EMPTY NETWORK'.split())
    results=json.loads(raw)
    if not isinstance(results,list) or len(results)!=2:raise ValueError
    lines=[]
    for name,(status,reason,rid) in zip(('CHAT','AUDIO'),results):
        if not isinstance(status,int) or status not in (0,*range(100,600)) or reason not in allowed or not re.fullmatch('req_[a-f0-9]{32}|-',rid):raise ValueError
        lines.append(f'{name} {status} {reason} {rid}')
    return '\n'.join(lines)

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):raise ValueError
    data=json.loads(run('docker','inspect','mirkam-line'))[0]
    state=config(Path('/opt/mirkam-private/runtime.env'),data['Config']['Env'])
    print(state,flush=True)
    if state!='CONFIG_MATCH':return
    print(report(run('docker','exec',data['Id'],'node','-e',NODE)))
    print('NO_GENERATION_NO_CHANGE')
if __name__=='__main__':
    try:main()
    except Exception:sys.exit('STATUS_UNAVAILABLE')
