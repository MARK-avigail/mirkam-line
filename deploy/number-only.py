"""Change only caller ID delivery to the known line. No app deployment or routing changes."""
import os,sys,fcntl,re,subprocess,tempfile,time
from pathlib import Path

def load(blob):
    scope={'__name__':'isolated'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',blob],stderr=subprocess.DEVNULL),scope)
    return scope

def session(query,key,system):
    for delay in (0,2,5):
        if delay:time.sleep(delay)
        try:
            data=query('GetSession',key)
        except Exception as e:
            code=str(e)
            if code in ('GetSession_NETWORK','GetSession_HTTP_502','GetSession_HTTP_503','GetSession_HTTP_504'):
                continue
            if code in ('GetSession_HTTP_401','GetSession_HTTP_403') or '_AUTH' in code or '_ACCESS' in code:
                return 'PHONE_SESSION_ACCESS_NO_WRITE'
            if code=='GetSession_HTTP_429':return 'PHONE_RATE_LIMIT_NO_WRITE'
            return 'PHONE_SESSION_UNCONFIRMED_NO_WRITE'
        return None if data.get('username')==system else 'PHONE_ACCOUNT_MISMATCH_NO_WRITE'
    return 'PHONE_NETWORK_NO_WRITE'

def change(read,write,folder):
    def fetch():
        for delay in (0,2,4):
            if delay:time.sleep(delay)
            try:return read()
            except OSError:continue
        raise TimeoutError()
    raw=fetch()
    fields={}
    for line in raw.decode('utf-8-sig').splitlines():
        if not line.strip() or line.startswith(';'):continue
        k,sep,v=line.partition('=')
        if not sep or k in fields or not re.fullmatch('[a-z0-9_]+',k):return 'PHONE_FORMAT_NO_WRITE'
        fields[k]=v
    if any(fields.get(k)!=v for k,v in {
        'type':'api','api_link':'https://mirkam-line.159-195-86-97.sslip.io/api/yemot/line',
        'api_url_post':'yes','api_log':'no','api_end_goto':'hangup'}.items()):
        return 'PHONE_DESTINATION_REVIEW_NO_WRITE'
    if fields.get('api_phone_send')=='yes':return 'PHONE_SETTING_ALREADY_YES'
    old=b'api_phone_send=no'
    if fields.get('api_phone_send')!='no' or raw.count(old)!=1 or old not in raw.splitlines():return 'PHONE_FORMAT_NO_WRITE'
    new=raw.replace(old,b'api_phone_send=yes')
    with tempfile.NamedTemporaryFile(dir=folder,prefix='before-phone-',delete=False) as f:
        os.fchmod(f.fileno(),0o600)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    if Path(f.name).read_bytes()!=raw or fetch()!=raw:return 'PHONE_DRIFT_NO_WRITE'
    print('PHONE_BACKUP_VERIFIED',Path(f.name).name,flush=True)
    issue='UNCHANGED'
    try:write(new)
    except Exception as e:
        issue='UPLOAD_DENIED' if any(x in str(e) for x in ('_ACCESS','_AUTH','_403','_401','FORBIDDEN')) else 'UPLOAD_ERROR'
    for delay in (0,2,4):
        if delay:time.sleep(delay)
        try:after=read()
        except Exception:continue
        if after.splitlines()==new.splitlines():return 'PHONE_SETTING_VERIFIED'
        if after.splitlines()!=raw.splitlines():break
        if delay==4:return 'PHONE_'+issue+'_OLD_SETTING_VERIFIED'
    return 'PHONE_READBACK_UNKNOWN_DO_NOT_REPEAT'

def main():
    if Path.cwd()!=Path('/opt/mirkam-line') or os.geteuid()!=0:return 'WRONG_CONTEXT'
    t=load('f0a1367eb765704802eab03406a778f5c0ffe75a')
    b=load(t['BACKUP'])
    key=load('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](b['PRIVATE'],b['SYSTEM'])
    provider=b['helper']()
    provider['upload_fields']=b['upload_fields']
    status=session(provider['query'],key,b['SYSTEM'])
    if status:return status
    read,_=b['provider_io'](provider,key)
    try:return change(read,lambda payload:t['install_once'](provider,key,payload),b['PRIVATE'])
    except Exception:return 'PHONE_ROOT_READ_OR_BACKUP_FAILED'
if __name__=='__main__':
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            print(main())
    except BlockingIOError:sys.exit('RELEASE_BUSY')
    except Exception:sys.exit('LOCAL_SETUP_UNAVAILABLE')
