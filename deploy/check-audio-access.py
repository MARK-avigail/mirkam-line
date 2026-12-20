"""Read-only check on host. Never send saved credentials to the app or print provider content."""
import os,sys,json,subprocess,urllib.parse
from pathlib import Path

def module(blob):
    ns={'__name__':'check'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',blob],stderr=subprocess.DEVNULL),ns)
    return ns

def classify(status,data,reason):
    if status in (401,403):return 'DENIED'
    if status==429:return 'RATE_LIMIT'
    if 300<=status<400:return 'REDIRECT_BLOCKED'
    if status>=500:return 'UPSTREAM_ERROR'
    if status!=200:
        try:value=json.loads(data)
        except (ValueError,RecursionError):value=None
        if isinstance(value,dict):
            if value.get('responseStatus') in ('FORBIDDEN','UNAUTHORIZED'):return 'DENIED'
            return 'PROVIDER_'+reason(value)
        return 'HTTP_ERROR'
    if not data or len(data)>131072:return 'BODY_UNCONFIRMED'
    if data.lstrip().startswith(b'{'):
        value=json.loads(data)
        if not isinstance(value,dict):return 'UNKNOWN'
        if value.get('responseStatus') in ('FORBIDDEN','UNAUTHORIZED'):return 'DENIED'
        return 'PROVIDER_'+reason(value)
    lines={v.strip() for v in data.decode('utf-8-sig').splitlines()}
    if 'type=api' in lines and any(v.startswith('api_link=https://') for v in lines):
        return 'ROOT_READ_OK' if 'api_log=no' in lines else 'ROOT_READ_OK_LOG_SETTING_REVIEW'
    return 'BODY_UNCONFIRMED'

def probe(provider,key,form):
    args={'path':'ivr2:/ext.ini'}
    mime,body=('application/x-www-form-urlencoded;charset=UTF-8',urllib.parse.urlencode(args)) if form else ('application/json',json.dumps(args))
    conn=provider['ProviderConnection']('www.call2all.co.il',443,timeout=9)
    try:
        conn.request('POST','/ym/api/DownloadFile',body.encode(),{'Authorization':key,'Content-Type':mime,'Accept-Encoding':'identity'})
        res=conn.getresponse()
        if type(res.status)!=int or not 100<=res.status<=599:return 'INVALID_STATUS'
        try:label=classify(res.status,res.read(131073),provider['reason'])
        except Exception:label='BODY_UNCONFIRMED'
        return f'HTTP_{res.status} {label}'
    except Exception:return 'TRANSPORT_OR_RESPONSE_ERROR'
    finally:conn.close()

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):raise ValueError
    stage=module('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    provider=module(stage['READ'])
    system=stage['SYSTEM']
    key=module(stage['PROBE'])['saved'](Path('/opt/mirkam-private'),system)
    if provider['query']('GetSession',key).get('username')!=system:raise ValueError
    print('SYSTEM_MATCH',flush=True)
    result=probe(provider,key,True)
    print('DOWNLOAD_FORM',result,flush=True)
    if result in ('HTTP_400 PROVIDER_FORMAT','HTTP_400 PROVIDER_PARAMETER','HTTP_415 HTTP_ERROR','HTTP_415 PROVIDER_FORMAT'):
        print('DOWNLOAD_JSON',probe(provider,key,False),flush=True)
    print('NO_WRITE_NO_RECORDING_READ')
if __name__=='__main__':
    try:main()
    except Exception:sys.exit('SAVED_ACCESS_UNVERIFIED')
