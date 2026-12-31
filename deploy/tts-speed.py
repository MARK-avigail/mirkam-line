"""Tune only existing speech-rate keys on the verified Mirkam API root.
Run on the VPS: --apply, or --restore <verified backup basename>.
No service restarts, file replacement at the provider, or child extension edits.
"""
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time

PRIVATE = Path('/opt/mirkam-private')
RATES = ('rate','tts_rate')
TARGET = '1'  # one step above normal, not a speed multiplier

class Stop(Exception):
    pass

def require(ok, code):
    if not ok:
        raise Stop(code)

def command(*args):
    return subprocess.check_output(args, timeout=12, stderr=subprocess.DEVNULL)

def helper(blob):
    scope={'__name__':'isolated'}
    exec(command('git','--no-replace-objects','cat-file','blob',blob),scope)
    return scope

IDLE = """
const key=process.env.MIRKAM_ADMIN_TOKEN;
if(!key||process.env.YEMOT_MEMBER_MENU_ENABLED!=='yes')process.exit(1);
const r=await fetch('http://127.0.0.1:3000/api/admin/line-activity',{
 headers:{authorization:'Bearer '+key},redirect:'error',signal:AbortSignal.timeout(3500)
});
const body=r.ok?await r.json():null;
if(body?.ok===true && body.activity?.active===0)console.log('IDLE');
"""

def container():
    state=command('docker','inspect','--format','{{.Id}} {{.State.StartedAt}} {{.State.Health.Status}}','mirkam-line').decode().split()
    require(len(state)==3 and re.fullmatch('[a-f0-9]{64}',state[0]) and state[2]=='healthy','APP_UNCONFIRMED')
    return state

def idle(expected):
    require(container()==expected,'APP_CHANGED')
    reply=command('docker','exec','-w','/app',expected[0],'node','--input-type=module','-e',IDLE)
    require(reply.strip()==b'IDLE' and container()==expected,'BUSY_OR_UNKNOWN')

def credentials():
    stage=helper('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    system=stage['SYSTEM']
    key=helper('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](PRIVATE,system)
    provider=helper('a6f71a2cd71cf93ac65d174540733b8816598837')
    f=PRIVATE/'member.env'
    meta=f.lstat()
    require(stat.S_ISREG(meta.st_mode) and not meta.st_uid and not meta.st_mode&0o077,'PRIVATE_CONFIG')
    token=re.fullmatch(rb'YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN=([a-f0-9]{64})\n',f.read_bytes())
    require(token,'MEMBER_CONFIG')
    expected=helper('c716f23f8c6bbdfba4d5e1271557cdd30d3a9f98')['direct_settings']({'type':'menu'},token[1].decode(),key)
    with contextlib.redirect_stdout(io.StringIO()):
        session=provider['query']('GetSession',key)
    require(session.get('responseStatus')=='OK' and session.get('username')==system,'WRONG_ACCOUNT')
    return provider,key,expected

def validate(fields,expected):
    require(isinstance(fields,dict),'ROOT_NOT_AVAILABLE')
    critical=('type','api_link','api_add_0','api_url_post','api_log')
    for name in fields:
        canonical=name.strip().lstrip('\ufeff').lower()
        require(canonical not in critical+RATES or name==canonical,'AMBIGUOUS_SETTING')
    require(all(fields.get(k)==expected[k] for k in critical),'WRONG_ROOT')
    return fields

def snapshot(provider,key,expected):
    with contextlib.redirect_stdout(io.StringIO()):
        root=provider['query']('GetIVR2Dir',key,'/')
    require(root.get('responseStatus')=='OK' and root.get('thisPath') in ('/','ivr2:','ivr2:/'),'ROOT_UNCONFIRMED')
    return validate(root.get('extIni'),expected)

def rate_settings(fields):
    values={k:fields[k] for k in RATES if k in fields}
    require(values,'RATE_NOT_LISTED')
    require(all(type(v) in (str,int) and re.fullmatch(r'(?:-?[1-9]|-?10|0)',str(v)) for v in values.values()),'RATE_FORMAT')
    return {k:str(v) for k,v in values.items()}

def describe(label,fields):
    v=rate_settings(fields)
    print(label, *(k+'='+v.get(k,'NOT_LISTED') for k in RATES), flush=True)

def update(provider,key,patch):
    require(bool(patch) and set(patch)<=set(RATES) and patch==rate_settings(patch),'INVALID_PATCH')
    connection=provider['ProviderConnection']('www.call2all.co.il',443,timeout=10)
    try:
        connection.request('POST','/ym/api/UpdateExtension',json.dumps({'path':'/',**patch}).encode(),
                           {'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        reply=connection.getresponse()
        if reply.status!=200:
            return False
        return json.loads(reply.read(65536)).get('responseStatus')=='OK'
    finally:
        connection.close()

def encode(data):
    return json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()

def load_backup(folder,name):
    require(re.fullmatch(r'tts-speed-[a-zA-Z0-9_-]+\.json',name),'BAD_BACKUP_NAME')
    p=folder/name
    info=p.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and
            stat.S_IMODE(info.st_mode)==0o600 and info.st_size<=2000000,'UNSAFE_BACKUP')
    return json.loads(p.read_bytes())

def backup(folder,before):
    raw=encode(before)
    with tempfile.NamedTemporaryFile(dir=folder,prefix='tts-speed-',suffix='.json',delete=False) as f:
        os.fchmod(f.fileno(),0o600)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
        name=Path(f.name).name
    fd=os.open(folder,os.O_DIRECTORY|os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    require(encode(load_backup(folder,name))==raw,'BACKUP_INVALID')
    print('BACKUP_VERIFIED',name,flush=True)

def rest(fields):
    return encode({k:v for k,v in fields.items() if k not in RATES})

def same(a,b):
    return rest(a)==rest(b) and rate_settings(a)==rate_settings(b)

def desired(before):
    current=rate_settings(before)
    require(len(set(current.values()))==1,'RATES_DIFFER')
    value=int(next(iter(current.values())))
    require(-2<=value<=1,'OUTSIDE_EXPECTED_RANGE')
    return {**before,**dict.fromkeys(current,TARGET)}

def within_patch(fields,before,goal):
    if rest(fields)!=rest(before) or rest(before)!=rest(goal):
        return False
    actual,old,new=map(rate_settings,(fields,before,goal))
    return (actual.keys()==old.keys()==new.keys() and
            all(actual[k] in (old[k],new[k]) for k in old))

def delta(before,goal):
    old=rate_settings(before)
    return {k:v for k,v in rate_settings(goal).items() if old[k]!=v}

def observed(read,goal):
    # A slow response is not a reason to repeat an update.
    for delay in (0,1,2):
        if delay:
            time.sleep(delay)
        try:
            fields=read()
            if same(fields,goal):
                return fields
        except Exception:
            fields=None
    return fields

def send_once(write,patch):
    try:
        return write(patch) is True
    except Exception:
        return False

def transact(read,write,check_idle,folder,restore=None,protect=lambda:None):
    before=read()
    describe('BEFORE',before)
    if restore is None:
        goal=desired(before)
    else:
        goal=load_backup(folder,restore)
        require(same(before,goal) or within_patch(before,goal,desired(goal)),'RESTORE_CONFLICT')
    if same(before,goal):
        return 'ALREADY_SET_NO_WRITE'
    check_idle()
    backup(folder,before)
    require(same(read(),before),'SETTINGS_CHANGED')
    check_idle()
    protect()
    try:
        accepted=send_once(write,delta(before,goal))
        after=observed(read,goal)
        if after is None:
            return 'UNVERIFIED_NO_BLIND_RETRY'
        if same(after,before):
            return 'ORIGINAL_VALUES_OBSERVED'
        if same(after,goal) and accepted:
            describe('AFTER',after)
            return 'RESTORE_VERIFIED' if restore else 'RATE_VERIFIED_LISTEN_TO_CONFIRM'
        # Roll back a rejected or partial change only if it is still ours.
        if not within_patch(after,before,goal):
            return 'CONFLICT_REVIEW_BACKUP'
        if not same(read(),after):
            return 'DRIFT_REVIEW_BACKUP'
        check_idle()
        send_once(write,delta(after,before))
        final=observed(read,before)
        if final is not None and same(final,before):
            describe('RESTORED',final)
            return 'ROLLBACK_VERIFIED'
        return 'ROLLBACK_UNCONFIRMED'
    except Exception:
        return 'UNVERIFIED_REVIEW_BACKUP'

def protect():
    for sig in (signal.SIGHUP,signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,signal.SIG_IGN)

def main(args):
    require(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line'),'WRONG_CONTEXT')
    require(args==['--apply'] or (len(args)==2 and args[0]=='--restore'),'BAD_MODE')
    os.umask(0o077)
    fd=os.open('/run/lock/mirkam-release.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        provider,key,expected=credentials()
        app=container()
        return transact(lambda:snapshot(provider,key,expected),lambda patch:update(provider,key,patch),
                        lambda:idle(app),PRIVATE,args[1] if len(args)==2 else None,protect)

if __name__=='__main__':
    try:
        result=main(sys.argv[1:])
    except Stop as e:
        sys.exit(str(e)+'_NO_WRITE')
    except BlockingIOError:
        sys.exit('BUSY_NO_WRITE')
    except Exception:
        sys.exit('PREFLIGHT_FAILED_NO_WRITE')
    if result not in ('ALREADY_SET_NO_WRITE','RATE_VERIFIED_LISTEN_TO_CONFIRM','RESTORE_VERIFIED'):
        sys.exit(result)
    print(result)
