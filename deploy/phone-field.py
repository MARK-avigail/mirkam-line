"""Update one caller-ID field and verify the complete returned settings snapshot."""
import json,tempfile
import fcntl,os,re,stat,sys,subprocess,time
from pathlib import Path

def module(blob):
    env={'__name__':'isolated'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',blob],stderr=subprocess.DEVNULL),env)
    return env

class Stop(Exception):pass

def snapshot(query,key,expected):
    for pause in (0,2,5):
        if pause:time.sleep(pause)
        try:
            root=query('GetIVR2Dir',key,'/')
            break
        except Exception as error:
            tag=str(error)
            if tag in ('GetIVR2Dir_NETWORK','GetIVR2Dir_HTTP_502','GetIVR2Dir_HTTP_503','GetIVR2Dir_HTTP_504'):continue
            if any(x in tag for x in ('_AUTH','_ACCESS','_403','_401')):raise Stop('DIRECTORY_PERMISSION')
            if '_429' in tag:raise Stop('DIRECTORY_RATE_LIMIT')
            raise Stop('DIRECTORY_RESPONSE')
    else:raise Stop('DIRECTORY_NETWORK')
    if root.get('thisPath') not in ('/','ivr2:/','ivr2:'):raise Stop('ROOT_PATH')
    fields=root.get('extIni')
    if not isinstance(fields,dict):raise Stop('SETTINGS_UNAVAILABLE')
    if fields.get('api_phone_send') not in ('yes','no'):raise Stop('PHONE_FIELD_UNKNOWN')
    if fields.get('api_add_0')!=expected['api_add_0']:raise Stop('BRIDGE_UNCONFIRMED')
    for field in ('type','api_link','api_url_post','api_log'):
        if fields.get(field)!=expected[field]:raise Stop('CHECK_'+field.upper())
    if any(k!=k.strip().lower() and k.strip().lower() in expected for k in fields):
        raise Stop('AMBIGUOUS_FIELDS')
    return fields

def update(provider,key):
    conn=provider['ProviderConnection']('www.call2all.co.il',443,timeout=12)
    try:
        body=json.dumps({'path':'/', 'api_phone_send':'yes'}).encode()
        conn.request('POST','/ym/api/UpdateExtension',body,
                     {'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status!=200:return 'HTTP_'+str(int(response.status))
        data=json.loads(response.read(65536))
        if data.get('responseStatus')=='OK':return 'ACCEPTED'
        return 'REJECTED_'+provider['reason'](data)
    finally:conn.close()

def run(provider,key,expected,folder):
    def read():return snapshot(provider['query'],key,expected)
    try:
        before=read()
        if before['api_phone_send']=='yes':return 'PHONE_SETTING_ALREADY_YES'
        raw=json.dumps(before,sort_keys=True).encode()
        with tempfile.NamedTemporaryFile(dir=folder,prefix='phone-fields-',suffix='.json',delete=False) as f:
            os.fchmod(f.fileno(),0o600)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if Path(f.name).read_bytes()!=raw:return 'BACKUP_FAILED_NO_WRITE'
        if read()!=before:return 'PHONE_DRIFT_NO_WRITE'
        print('PHONE_BACKUP_VERIFIED',Path(f.name).name,flush=True)
    except Stop as e:return str(e)+'_NO_WRITE'
    except OSError:return 'BACKUP_IO_NO_WRITE'
    except Exception:return 'PRECHECK_FAILED_NO_WRITE'
    wanted=dict(before,api_phone_send='yes')
    try:result=update(provider,key)
    except Exception:result='RESPONSE_UNKNOWN'
    for delay in (0,2,5):
        if delay:time.sleep(delay)
        try:after=read()
        except Stop as e:
            if not str(e).startswith('DIRECTORY_'):break
            continue
        except Exception:continue
        if after==wanted:return 'PHONE_SETTING_VERIFIED'
        if after!=before:break
        if delay==5:return 'PHONE_OLD_VALUE_OBSERVED_'+result
    return 'PHONE_READBACK_UNKNOWN_DO_NOT_REPEAT'

def main():
    if Path.cwd()!=Path('/opt/mirkam-line') or os.geteuid()!=0:return 'WRONG_CONTEXT'
    m=module('d0dedb069be07cfad2bfdca73f023d117ec2fc42')
    t=module('f0a1367eb765704802eab03406a778f5c0ffe75a')
    b=module(t['BACKUP'])
    folder=b['PRIVATE']
    key=module('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](folder,b['SYSTEM'])
    file=folder/'member.env'
    info=file.lstat()
    if info.st_uid or info.st_mode&0o077 or not stat.S_ISREG(info.st_mode):return 'LOCAL_FILE_NO_WRITE'
    token=re.fullmatch(rb'YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN=([a-f0-9]{64})\n',file.read_bytes())
    if not token:return 'LOCAL_CONFIG_NO_WRITE'
    expected=module(t['SETTINGS'])['direct_settings']({'type':'menu'},token[1].decode(),key)
    provider=b['helper']()
    status=m['session'](provider['query'],key,b['SYSTEM'])
    if status:return status
    return run(provider,key,expected,folder)

if __name__=='__main__':
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            print(main())
    except BlockingIOError:sys.exit('RELEASE_BUSY')
    except Exception:sys.exit('LOCAL_SETUP_NO_WRITE')
