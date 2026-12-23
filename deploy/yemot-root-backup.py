"""Root ext.ini only. Running this file backs up the original, never writes to Yemot."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import warnings

HELPER='a6f71a2cd71cf93ac65d174540733b8816598837'
SYSTEM='0772618617'
ROOT='ivr2:/ext.ini'
LIMIT=131072
PRIVATE=Path('/opt/mirkam-private')

class Stop(Exception):pass

def require(ok,msg):
    if not ok:raise Stop(msg)

def helper():
    src=subprocess.check_output(['git','--no-replace-objects','cat-file','blob',HELPER],stderr=subprocess.DEVNULL)
    env={'__name__':'provider'}
    exec(compile(src,'provider','exec'),env)
    return env

def upload_fields(raw):
    # UploadTextFile uses different parameter names from DownloadFile.
    return {'what':ROOT,'contents':raw.decode('utf-8')}

def provider_io(provider,key):
    def request(action,content=None):
        require(action in ('DownloadFile','UploadTextFile'),'UNEXPECTED_ACTION')
        data={'path':ROOT}
        if action=='UploadTextFile':
            original(content)
            data=upload_fields(content)
        # The pinned helper limits the destination to the provider's IPv4 TLS host.
        conn=provider['ProviderConnection']('www.call2all.co.il',443,timeout=10)
        try:
            conn.request('POST','/ym/api/'+action,json.dumps(data).encode(),
                         {'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
            res=conn.getresponse()
            require(res.status==200,action+'_HTTP_'+str(res.status))
            raw=res.read(LIMIT+1)
            require(0<len(raw)<=LIMIT and key.encode() not in raw,'INVALID_PROVIDER_BODY')
            if action=='DownloadFile':
                require(not raw.lstrip().startswith((b'{',b'[',b'<')),'DOWNLOAD_ACCESS_OR_FORMAT')
                return raw
            require(json.loads(raw).get('responseStatus')=='OK','RESTORE_UNCONFIRMED')
        finally:conn.close()
    return lambda:request('DownloadFile'),lambda raw:request('UploadTextFile',raw)

def original(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=LIMIT and b'\0' not in raw,'INVALID_FILE')
    settings={}
    for line in raw.decode('utf-8-sig').splitlines():
        line=line.strip()
        if not line or line.startswith((';','#')):continue
        name,sep,value=line.partition('=')
        name=name.strip().lower()
        require(sep and re.fullmatch('[a-z0-9_]+',name) and name not in settings
                and not name.startswith(('api_','say_api_answer')),'ROOT_REVIEW_REQUIRED')
        settings[name]=value.strip()
    require(settings.get('type')=='menu','NOT_ORIGINAL_MENU')
    return settings

def save(folder,read):
    meta=folder.lstat()
    require(stat.S_ISDIR(meta.st_mode) and meta.st_uid==os.geteuid() and not meta.st_mode&0o022,
            'CHECK_PRIVATE_FOLDER')
    raw=read()
    original(raw)
    require(read()==raw,'ROOT_CHANGED')
    digest=hashlib.sha256(raw).hexdigest()
    path=folder/('root-'+SYSTEM+'-'+digest+'.ini')
    if not os.path.lexists(path):
        with tempfile.NamedTemporaryFile(dir=folder) as f:
            os.fchmod(f.fileno(),0o600)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            os.link(f.name,path)
        fd=os.open(folder,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    load_original(path)
    return path

def load_original(path):
    meta=path.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_uid==os.geteuid() and not meta.st_mode&0o077
            and meta.st_size<=LIMIT,'UNSAFE_BACKUP')
    raw=path.read_bytes()
    require(path.name=='root-'+SYSTEM+'-'+hashlib.sha256(raw).hexdigest()+'.ini','BACKUP_CHANGED')
    original(raw)
    return raw

def restore(path,installed,read,write):
    """Caller supplies the exact previously verified test bytes, never the current remote value."""
    raw=load_original(path)
    current=read()
    if current==raw:return 'ALREADY_ORIGINAL'
    # Accept only a line-ending conversion of this exact unique payload.
    if current!=installed and current.splitlines()==installed.splitlines():
        require(b'\r' not in current.replace(b'\r\n',b''),'UNEXPECTED_NEWLINES')
        installed=current
    require(isinstance(installed,bytes) and b'type=api' in installed.splitlines()
            and b'api_end_goto=hangup' in installed.splitlines()
            and b'api_log=no' in installed.splitlines() and current==installed and read()==installed,
            'CONCURRENT_EDIT_NO_WRITE')
    # Update is not atomic. Do not retry an ambiguous write.
    try:write(raw)
    except Exception:pass
    try:after=read()
    except Exception:raise Stop('RESTORE_UNCONFIRMED') from None
    require(after==raw,'RESTORE_UNCONFIRMED')
    return 'ORIGINAL_BYTES_VERIFIED'

def main():
    require(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line') and sys.stdin.isatty()
            and len(sys.argv)==1,'USE_PRIVATE_TTY')
    warnings.simplefilter('error',getpass.GetPassWarning)
    key=getpass.getpass('Temporary Yemot key (hidden): ').strip()
    require(re.fullmatch('[a-zA-Z0-9_.=-]{25,512}',key),'INVALID_INPUT')
    provider=helper()
    require(provider['query']('GetSession',key).get('username')==SYSTEM,'WRONG_SYSTEM')
    read,_=provider_io(provider,key)
    save(PRIVATE,read)
    print('ROOT_FILE_BACKUP_VERIFIED_NO_PHONE_CHANGE')

if __name__=='__main__':
    try:main()
    except Stop as exc:sys.exit(str(exc))
    except (Exception,KeyboardInterrupt):sys.exit('BACKUP_INCOMPLETE_NO_PHONE_CHANGE')
