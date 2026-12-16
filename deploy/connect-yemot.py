"""One-time VPS setup. Read-only provider operations. Never print provider bodies."""
import getpass
import socket
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import urllib.request
import urllib.parse
import warnings

class Stop(Exception):
    pass

def reason(result):
    # Only emit fixed categories. Provider text may include secrets.
    msg=' '.join(str(result.get(k,'')) for k in ('message','error','description','errorMessage')).lower()
    for label,pattern in (
        ('ACCESS',r'firewall|permission|forbidden|blocked|denied|not allowed|unauthori|not permitted|whitelist|הרשא|חסו|חסימ|מורשה|חומת|גישת|אין גישה'),
        ('AUTH',r'token|login|authenticat|session|אימות|טוקן|סיסמ'),
        ('LIMIT',r'quota|rate limit|too many|units|מכסה|יחידות'),
        ('PARAMETER',r'parameter|argument|פרמטר'),
        ('PATH',r'path|folder|directory|נתיב|תיקי|שלוחה'),
        ('COMMAND',r'command|method|פקודה'),
    ):
        if re.search(pattern,msg):
            return label
    return 'UNCLASSIFIED'

def ipv4_connection(address, timeout, source_address=None):
    host, port = address
    if host != 'www.call2all.co.il' or port != 443:
        raise OSError('Unexpected destination')
    for _, _, _, _, remote in socket.getaddrinfo(host,port,socket.AF_INET,socket.SOCK_STREAM):
        try:
            return socket.create_connection(remote,timeout,source_address)
        except OSError:
            continue
    raise OSError('IPv4 unavailable')

class ProviderConnection(http.client.HTTPSConnection):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        # Only change the TCP destination. Keep the DNS name for TLS and SNI.
        self._create_connection=ipv4_connection

class ProviderHTTPS(urllib.request.HTTPSHandler):
    def https_open(self,req):
        return self.do_open(ProviderConnection,req)

def query(action, token, root_path='ivr2:'):
    if action not in ('GetSession', 'GetIVR2Dir'):
        raise Stop('INVALID_ACTION')
    data = urllib.parse.urlencode({'path':root_path}).encode() if action == 'GetIVR2Dir' else b''
    req = urllib.request.Request('https://www.call2all.co.il/ym/api/'+action, data=data,
        headers={'Authorization':token, 'Content-Type':'application/x-www-form-urlencoded'})
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),ProviderHTTPS(),NoRedirect()).open(req,timeout=10) as r:
            raw=r.read(2_000_001)
        if len(raw)>2_000_000:
            raise Stop(action+'_TOO_LARGE')
        result=json.loads(raw)
        if isinstance(result,dict) and result.get('responseStatus')=='OK':
            if action=='GetIVR2Dir':
                result['_requestedRoot']=root_path
            return result
    except urllib.error.HTTPError as exc:
        raise Stop(action+'_HTTP_'+str(exc.code)) from None
    except (urllib.error.URLError,TimeoutError,OSError):
        raise Stop(action+'_NETWORK') from None
    except ValueError:
        raise Stop(action+'_NOT_JSON') from None
    if not isinstance(result,dict):
        raise Stop(action+'_UNEXPECTED_RESPONSE')
    status=result.get('responseStatus')
    if status not in ('ERROR','FORBIDDEN','EXCEPTION'):
        status='UNEXPECTED_STATUS'
    code=str(result.get('messageCode',''))
    suffix='_CODE_'+code if re.fullmatch('[0-9]{1,6}',code) else ''
    category=reason(result)
    if (action=='GetIVR2Dir' and status=='ERROR' and root_path=='ivr2:'
            and category in ('PATH','PARAMETER') and not suffix):
        print('ROOT_FORMAT_RETRY')
        return query(action,token,'/')
    raise Stop(action+'_'+status+'_'+category+suffix)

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
    if not isinstance(root.get('dirs'),list):
        raise Stop('DIRECTORY_LIST_NOT_VERIFIED')
    if root.get('thisPath') not in ('/','ivr2:/','ivr2:'):
        raise Stop('ROOT_PATH_NOT_VERIFIED')
    print('DIRECTORY_READ_OK')
    print('DIR_COUNT',len(root['dirs']))
    with tempfile.NamedTemporaryFile(dir=folder,mode='w',encoding='ascii') as f:
        os.fchmod(f.fileno(),0o600)
        f.write('YEMOT_API_TOKEN='+token+'\nYEMOT_SYSTEM_ID='+system+'\n')
        if root.get('_requestedRoot') in ('ivr2:', '/'):
            f.write('YEMOT_ROOT_PATH='+root['_requestedRoot']+'\n')
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name,target)
    print('YEMOT_KEY_SAVED')
    if not isinstance(root.get('extIni'),dict) or root['extIni'].get('type')!='menu':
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
    print('YEMOT_IPV4_ONLY')
    token=getpass.getpass('Yemot API key (hidden): ').strip()
    connect(folder,sys.argv[1],token)

if __name__=='__main__':
    try:
        main()
    except Stop as exc:
        sys.exit(str(exc))
    except (KeyboardInterrupt,Exception):
        sys.exit('SETUP_INCOMPLETE')
