"""Read-only diagnostics. No calls, uploads, generation, messages or config writes."""
import os, re, stat, subprocess, sys, json
from pathlib import Path

NODE=r"""
const e=process.env;
async function mail(){
  let transport;
  try{
    const port=Number(e.SMTP_PORT||587);
    if(![465,587].includes(port)||!e.SMTP_HOST||!e.SMTP_USER||!e.SMTP_PASS)return 'CONFIG';
    const nm=(await import('nodemailer')).default;
    transport=nm.createTransport({host:e.SMTP_HOST,port,secure:port===465,requireTLS:port===587,
      auth:{user:e.SMTP_USER,pass:e.SMTP_PASS},tls:{minVersion:'TLSv1.2'},
      connectionTimeout:8000,socketTimeout:10000,greetingTimeout:8000});
    return await transport.verify()?'LOGIN_OK':'UNCONFIRMED';
  }catch(err){return err.code==='EAUTH'?'AUTH_FAILED':'UNCONFIRMED';}
  finally{transport?.close();}
}
async function models(){
  if(!e.OPENAI_API_KEY)return ['CONFIG','CONFIG'];
  try{
    const resp=await fetch('https://api.openai.com/v1/models',{headers:{Authorization:'Bearer '+e.OPENAI_API_KEY},
      redirect:'error',signal:AbortSignal.timeout(10000)});
    if(!resp.ok)return Array(2).fill(resp.status===401?'AUTH_FAILED':'UNCONFIRMED');
    const ids=new Set((await resp.json()).data.map(x=>x.id));
    return [e.MIRKAM_TEXT_MODEL||'gpt-4.1',e.OPENAI_TRANSCRIBE_MODEL||'gpt-4o-transcribe'].map(id=>ids.has(id)?'LISTED':'NOT_LISTED');
  }catch{return ['UNCONFIRMED','UNCONFIRMED'];}
}
const [smtp,[chat,stt]]=await Promise.all([mail(),models()]);
console.log(JSON.stringify([smtp,chat,stt,e.MIRKAM_FAX_PROVIDER==='interfax'?'INTERFAX':'OTHER_OR_MISSING',
 e.INTERFAX_USERNAME&&e.INTERFAX_PASSWORD?'PRESENT':'INCOMPLETE',
 e.MIRKAM_FAX_MODE==='live'?'LIVE':(e.MIRKAM_FAX_MODE||'pilot')==='pilot'?(e.MIRKAM_FAX_TEST_NUMBER?'PILOT':'PILOT_NO_NUMBER'):'CONFIG']));
"""
def module(sha):
    m={'__name__':'isolated'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL),m)
    return m

def saved(folder,system):
    file=folder/'yemot-api.env'
    for p in (folder,file):
        info=p.lstat()
        if (info.st_uid!=os.geteuid() or info.st_mode & (0o022 if p==folder else 0o077)
            or not (stat.S_ISDIR if p==folder else stat.S_ISREG)(info.st_mode)):raise ValueError()
    lines=file.read_text(encoding='ascii').splitlines()
    cfg=dict(x.split('=',1) for x in lines)
    key=cfg.get('YEMOT_API_TOKEN','')
    if len(lines)!=len(cfg) or cfg.get('YEMOT_SYSTEM_ID')!=system or not re.fullmatch('[a-zA-Z0-9_.=-]{25,512}',key):raise ValueError()
    return key

def yemot(b):
    key=saved(b['PRIVATE'],b['SYSTEM'])
    provider=b['helper']()
    if provider['query']('GetSession',key).get('username')!=b['SYSTEM']:raise ValueError()
    print('YEMOT_SAVED_SESSION_OK',flush=True)
    read,_=b['provider_io'](provider,key)
    try:
        content=read()
        if b'type=api' in content.splitlines() and b'api_log=no' in content.splitlines():
            return 'YEMOT_ROOT_DOWNLOAD_OK'
    except Exception:pass
    return 'YEMOT_ROOT_DOWNLOAD_UNCONFIRMED'

def summary(raw):
    parts=json.loads(raw)
    names=['SMTP','CHAT_MODEL','TRANSCRIPTION_MODEL','FAX_PROVIDER','FAX_CREDENTIALS','FAX_MODE']
    allowed={'LOGIN_OK','CONFIG','AUTH_FAILED','UNCONFIRMED','LISTED','NOT_LISTED','INTERFAX','OTHER_OR_MISSING','PRESENT','INCOMPLETE','LIVE','PILOT','PILOT_NO_NUMBER'}
    if not isinstance(parts,list) or len(parts)!=len(names) or any(x not in allowed for x in parts):raise ValueError()
    return '\n'.join(a+' '+b for a,b in zip(names,parts))

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):sys.exit('VPS_ONLY')
    try:
        r=subprocess.run(['docker','exec','-w','/app','mirkam-line','node','--input-type=module','-e',NODE],
                         capture_output=True,timeout=32,check=True)
        print(summary(r.stdout),flush=True)
    except Exception:print('APP_CHECK_UNCONFIRMED')
    try:print(yemot(module('33e74e6556762439d560af7e7a57226db689028c')))
    except Exception:print('YEMOT_SAVED_SESSION_UNCONFIRMED')
    print('CHECK_ONLY_NO_SEND_NO_CHARGE')
