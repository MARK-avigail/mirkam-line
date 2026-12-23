"""Check the existing app credential only. No prompts, billing, model changes or writes."""
import subprocess, json, os, re, sys
from pathlib import Path

NODE=r"""
const env=process.env, key=env.OPENAI_API_KEY||'';
function category(status,body){
  const e=body?.error||{};
  const msg=String(e.message||'').toLowerCase();
  const code=String(e.code||'');
  if(status===401||status===403){
    if(/ip (address|allowlist|not authorized)|not in.*allowlist/.test(msg)||code==='ip_not_authorized')return 'IP_POLICY';
    if(code==='invalid_api_key'||msg.includes('incorrect api key'))return 'KEY_REJECTED';
    if(/revoked|deactivated|disabled/.test(msg))return 'ACCESS_DISABLED';
    if(/insufficient permissions|missing scopes/.test(msg))return 'MODEL_LIST_PERMISSION';
    if(/organization|project/.test(msg))return 'ORG_OR_PROJECT';
    return status===401?'AUTH_UNRESOLVED':'ACCESS_DENIED';
  }
  if(status===429)return ['credit_balance_exhausted','insufficient_quota','project_spend_limit_exceeded',
    'api_key_spend_limit_exceeded','organization_spend_limit_exceeded','organization_usage_limit_exceeded'].includes(code)?
    'CHECK_BILLING_LIMIT':'RATE_LIMIT';
  return 'UNCONFIRMED';
}
async function check(){
  if(!key)return ['MISSING'];
  let value=key.trim();
  if(value.length>1&&['"',"'"].includes(value[0])&&value[0]===value.at(-1))value=value.slice(1,-1).trim();
  value=value.replace(/^Bearer\s+/i,'').trim();
  if(!/^sk-[A-Za-z0-9._=-]{16,512}$/.test(value))return ['FORMAT_REVIEW'];
  const r=await fetch('https://api.openai.com/v1/models',{method:'GET',headers:{Authorization:'Bearer '+value},
     redirect:'error',signal:AbortSignal.timeout(12000)});
  const body=await r.json().catch(()=>null);
  if(!r.ok)return [category(r.status,body)];
  if(!Array.isArray(body?.data))return ['UNCONFIRMED'];
  const models=new Set(body.data.map(x=>x.id));
  return [value===key?'AUTH_OK':'FORMAT_FIX_VERIFIED',...[env.MIRKAM_TEXT_MODEL||'gpt-4.1',
    env.OPENAI_TRANSCRIBE_MODEL||'gpt-4o-transcribe','gpt-6-luna','gpt-transcribe'].map(id=>models.has(id)?'LISTED':'NOT_LISTED')];
}
check().then(r=>console.log(JSON.stringify(r))).catch(()=>console.log('["NETWORK_UNCONFIRMED"]'));
"""
def summary(raw):
    flags=json.loads(raw)
    errors={'KEY_REJECTED','IP_POLICY','ACCESS_DISABLED','ORG_OR_PROJECT','AUTH_UNRESOLVED','ACCESS_DENIED',
            'MODEL_LIST_PERMISSION','CHECK_BILLING_LIMIT','RATE_LIMIT','UNCONFIRMED','NETWORK_UNCONFIRMED','FORMAT_REVIEW','MISSING'}
    if isinstance(flags,list) and len(flags)==1 and flags[0] in errors:return 'OPENAI_'+flags[0]
    if not isinstance(flags,list) or len(flags)!=5 or flags[0] not in ('AUTH_OK','FORMAT_FIX_VERIFIED') or not set(flags[1:])<={'LISTED','NOT_LISTED'}:
        raise ValueError()
    return '\n'.join(['OPENAI_'+flags[0]]+[label+' '+result for label,result in zip(
        ('CURRENT_CHAT','CURRENT_STT','LUNA','GPT_TRANSCRIBE'),flags[1:])])
if __name__=='__main__':
    try:
        if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):raise ValueError()
        result=subprocess.run(['docker','exec','mirkam-line','node','-e',NODE],capture_output=True,timeout=22,check=True)
        print(summary(result.stdout))
    except Exception:sys.exit('CHECK_INCOMPLETE')
