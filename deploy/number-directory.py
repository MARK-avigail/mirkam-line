"""Use the provider's root settings snapshot, not DownloadFile. Compare every active field."""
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
    if fields.keys()!=expected.keys():raise Stop('FIELD_SET_CHANGED')
    current={k:fields['api_phone_send'] if k=='api_phone_send' else v for k,v in expected.items()}
    if fields!=current:raise Stop('CONFIG_CHANGED')
    # Canonical backup of verified settings; not a byte copy of comments or line endings.
    return ''.join(k+'='+v+'\n' for k,v in current.items()).encode('ascii')

def run(change,query,key,expected,folder,upload):
    phase='FIRST_READ'
    attempted=False
    def read():
        nonlocal phase
        stage=phase
        try:value=snapshot(query,key,expected)
        except Stop as e:raise Stop(stage+'_'+str(e)) from None
        phase='BACKUP_OR_RECHECK'
        return value
    def write(data):
        nonlocal attempted,phase
        if attempted:raise Stop('ALREADY_SENT')
        attempted=True
        phase='VERIFY'
        upload(data)
    try:return change(read,write,folder)
    except Stop as e:tag=str(e)
    except OSError:tag=phase+'_IO'
    except Exception:tag=phase+'_ERROR'
    return 'PHONE_READBACK_UNKNOWN_DO_NOT_REPEAT' if attempted else tag+'_NO_WRITE'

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
    provider['upload_fields']=b['upload_fields']
    status=m['session'](provider['query'],key,b['SYSTEM'])
    if status:return status
    return run(m['change'],provider['query'],key,expected,folder,lambda data:t['install_once'](provider,key,data))

if __name__=='__main__':
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            print(main())
    except BlockingIOError:sys.exit('RELEASE_BUSY')
    except Exception:sys.exit('LOCAL_SETUP_NO_WRITE')
