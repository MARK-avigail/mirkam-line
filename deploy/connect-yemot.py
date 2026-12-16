"""One-time VPS setup. Read-only provider operations. Never print provider bodies."""
import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import urllib.request
import warnings

class Stop(Exception):
    pass

def query(action, token):
    if action not in ('GetSession', 'GetIVR2Dir'):
        raise Stop('INVALID_ACTION')
    data = b'path=ivr2%3A%2F' if action == 'GetIVR2Dir' else b''
    req = urllib.request.Request('https://www.call2all.co.il/ym/api/'+action, data=data,
        headers={'Authorization':token, 'Content-Type':'application/x-www-form-urlencoded'})
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(req,timeout=10) as r:
            result=json.loads(r.read(2_000_000))
        if isinstance(result,dict) and result.get('responseStatus')=='OK':
            return result
    except Exception:
        pass
    raise Stop(action+'_FAILED')

def connect(folder, system, token, ask=query):
    if not re.fullmatch(r'0[0-9]{9}',system) or not re.fullmatch(r'[a-zA-Z0-9_.=-]{25,512}',token):
        raise Stop('CHECK_INPUT')
    metadata=folder.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid!=os.geteuid() or metadata.st_mode & 0o022:
        raise Stop('CHECK_PRIVATE_DIRECTORY')
    target=folder/'yemot-api.env'
    if os.path.lexists(target):
        raise Stop('EXISTING_FILE_UNCHANGED')
    if ask('GetSession',token).get('username')!=system:
        raise Stop('WRONG_SYSTEM')
    print('SYSTEM_VERIFIED')
    root=ask('GetIVR2Dir',token)
    if not isinstance(root.get('dirs'),list) or root.get('thisPath') not in ('/','ivr2:/'):
        raise Stop('ROOT_NOT_VERIFIED')
    print('DIRECTORY_READ_OK')
    with tempfile.NamedTemporaryFile(dir=folder,mode='w',encoding='ascii') as f:
        os.fchmod(f.fileno(),0o600)
        f.write('YEMOT_API_TOKEN='+token+'\nYEMOT_SYSTEM_ID='+system+'\n')
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name,target)
    print('YEMOT_KEY_SAVED')
    if (root.get('extIni') or {}).get('type')!='menu':
        print('MENU_NOT_CONFIRMED')
    else:
        print('MENU_DETECTED')

def main():
    if len(sys.argv)!=2 or not sys.stdin.isatty() or os.geteuid()!=0:
        raise Stop('ROOT_TTY_REQUIRED')
    folder=Path('/opt/mirkam-private')
    if os.path.lexists(folder/'yemot-api.env'):
        raise Stop('EXISTING_FILE_UNCHANGED')
    warnings.simplefilter('error',getpass.GetPassWarning)
    token=getpass.getpass('Yemot API key (hidden): ').strip()
    connect(folder,sys.argv[1],token)

if __name__=='__main__':
    try:
        main()
    except Stop as exc:
        sys.exit(str(exc))
    except (KeyboardInterrupt,Exception):
        sys.exit('SETUP_INCOMPLETE')
