from pathlib import Path
import json, subprocess, sys
import ipaddress, stat
def docker(*args):
    return subprocess.run(['docker',*args],timeout=10,check=True,capture_output=True).stdout
def status(label,v):
    print(label,'YES' if v else 'NO',flush=True)
def check(label,name):
    c=json.loads(docker('inspect','--type','container',name))[0]
    status(label+'_RUNNING',c['State']['Running'])
    h=c['HostConfig']
    status(label+'_PRIVILEGED',h['Privileged'])
    status(label+'_HOST_NETWORK',h['NetworkMode']=='host')
    status(label+'_DOCKER_SOCKET',any(x.get('Source','').endswith('/docker.sock') for x in c['Mounts']))
    ports=c['NetworkSettings'].get('Ports') or {}
    status(label+'_NONLOCAL_BIND',any(not ipaddress.ip_address(x['HostIp']).is_loopback for group in ports.values() for x in group or []))
    if label=='APP':
        env=dict(item.split('=',1) for item in c['Config']['Env'] if '=' in item)
        status('FAX_TRIAL_ENABLED',env.get('ICTFAX_TRIAL_ENABLED')=='yes')
        for k in ('ICTFAX_API_URL','ICTFAX_API_TOKEN','ICTFAX_ACCOUNT_ID','ICTFAX_TRIAL_ID','ICTFAX_TRIAL_NUMBER'):
            status(k+'_SET',bool(env.get(k)))
        status('MAIL_HOST_SET',bool(env.get('SMTP_HOST')))
        status('VOICE_DELIVERY_FLAG',env.get('YEMOT_MEMBER_DELIVERY')=='yes')
        print('FAX_TRIAL_CODE', 'PRESENT' if docker('exec',name,'node','-e',"console.log(require('node:fs').existsSync('/app/src/mirkam/fax-trial.js'))").strip()==b'true' else 'MISSING')
for label,name in [('FAX','mirkam-ictfax'),('APP','mirkam-line')]:
    try: check(label,name)
    except Exception: print(label+'_CHECK_INCOMPLETE')
try:
    s=Path('/opt/mirkam-private').lstat()
    status('PRIVATE_DIR_ROOT_ONLY',stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o077)
except Exception: print('PRIVATE_DIR_UNKNOWN')
def load(ref):
    ctx={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',ref],stderr=subprocess.DEVNULL),ctx)
    return ctx
def summary(body):
    if not isinstance(body,dict) or body.get('responseStatus')!='OK':
        return 'SIP_QUERY_UNCONFIRMED'
    rows=[body[k] for k in ('accounts','sipAccounts','SipAccounts','sip_accounts','sipAccountsInCustomer') if k in body]
    if len(rows)!=1 or not isinstance(rows[0],list) or not all(isinstance(v,dict) for v in rows[0]):
        return 'SIP_COUNT_UNKNOWN'
    return 'SIP_ACCOUNTS_RETURNED '+str(len(rows[0]))
def main():
    b=load('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    lib=load(b['READ'])
    key=load('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](Path('/opt/mirkam-private'),b['SYSTEM'])
    data=lib['query']('GetSession',key)
    if data.get('username')!=b['SYSTEM'] or data.get('responseStatus')!='OK':
        return 'SESSION_UNCONFIRMED'
    conn=lib['ProviderConnection']('www.call2all.co.il',443,timeout=12)
    try:
        conn.request('POST','/ym/api/GetSipAccountsInCustomer',b'{}',{'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status!=200:
            return 'SIP_QUERY_UNCONFIRMED'
        raw=response.read(1000001)
        return summary(json.loads(raw)) if len(raw)<=1000000 else 'SIP_COUNT_UNKNOWN'
    finally:
        conn.close()
try:
    print(main())
except BaseException:
    sys.exit('SIP_CHECK_INCOMPLETE')
