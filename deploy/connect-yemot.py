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
import warnings

class Stop(Exception):
    pass

def reason(result):
    # Only emit fixed categories. Provider text may include secrets.
    msg=' '.join(str(result.get(k,'')) for k in ('message','error','description','errorMessage','responseMessage','reason','details')).lower()
    for label,pattern in (
        ('ACCESS',r'firewall|permission|forbidden|blocked|denied|not allowed|unauthori|not permitted|whitelist|הרשא|חסו|חסימ|מורשה|חומת|גישת|אין גישה'),
        ('AUTH',r'password|credential|token|login|authenticat|session|אימות|טוקן|סיסמ'),
        ('LIMIT',r'balance|quota|rate limit|too many|units|מכסה|יחידות'),
        ('PARAMETER',r'missing field|parameter|argument|פרמטר'),
        ('EXTENSION_MISSING',r'extension (?:does not exist|not found)|שלוחה לא קיימ'),
        ('PATH',r'not a dir|no such file|does not exist|לא קיימ|path|folder|directory|נתיב|תיקי|שלוחה'),
        ('COMMAND',r'command|method|פקודה'),
        ('FORMAT',r'format|parse|json|encoding|syntax|פורמט'),
        ('PROVIDER',r'internal|exception|server error|database|שגיאה פנימית'),
        ('NOT_FOUND',r'not found|לא נמצא'),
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

def query(action, token, root_path='ivr2:/'):
    if action not in ('GetSession', 'GetIVR2Dir') or (root_path not in ('/', 'ivr2:', 'ivr2:/')
            and not (action=='GetIVR2Dir' and re.fullmatch(r'(?:ivr2:)?/[1-8]',root_path))):
        raise Stop('INVALID_ACTION')
    url='https://www.call2all.co.il/ym/api/'+action
    headers={'Authorization':token, 'Accept':'application/json'}
    if action=='GetSession':
        data=b''
    else:
        headers['Content-Type']='application/json'
        data=json.dumps({'path':root_path}).encode()
    req=urllib.request.Request(url,data=data,headers=headers)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),ProviderHTTPS(),NoRedirect()).open(req,timeout=10) as r:
            print(action,req.get_method(),"HTTP",r.status)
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
    if action=='GetIVR2Dir':
        # Never output free text, even from an error response.
        message=result.get('message')
        words=set(re.findall(r'[a-z]+|[א-ת]+',message.lower())) if isinstance(message,str) else set()
        known=set('invalid bad wrong empty unsupported missing required name orderby orderdir action file dir root type system server request value read failed error general unknown extension exists getivr path access valid api permission not found denied allowed disabled שגיאה כללית חסר חסרה שגוי קובץ מערכת ראשית תיקייה'.split())
        print('ROOT',root_path,status,category,'MESSAGE' if message else 'NO_MESSAGE',
              'NULL_CODE' if 'messageCode' in result and result['messageCode'] is None else 'OTHER_CODE',
              *sorted(words & known))
        if status=='ERROR' and not suffix and category in ('PATH','EXTENSION_MISSING','PARAMETER','NOT_FOUND'):
            if root_path=='ivr2:/':
                return query(action,token,'/')
            raise Stop('ROOT_UNRESOLVED_NO_CHANGE')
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
        if root.get('_requestedRoot') in ('ivr2:', '/', 'ivr2:/'):
            f.write('YEMOT_ROOT_PATH='+root['_requestedRoot']+'\n')
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name,target)
    print('YEMOT_KEY_SAVED')
    if not isinstance(root.get('extIni'),dict) or root['extIni'].get('type')!='menu':
        print('MENU_NOT_CONFIRMED')
    else:
        print('MENU_DETECTED')

def inspect_menu(folder, system, ask=query, snapshot=False, inventory=False, eight=False):
    for path in (folder, folder/'yemot-api.env'):
        meta=path.lstat()
        directory=path==folder
        if (meta.st_uid!=os.geteuid() or meta.st_mode & (0o022 if directory else 0o077)
                or not (stat.S_ISDIR if directory else stat.S_ISREG)(meta.st_mode)):
            raise Stop('CHECK_PRIVATE_PERMISSIONS')
    lines=path.read_text(encoding='ascii').splitlines()
    cfg=dict(line.split('=',1) for line in lines)
    key=cfg.get('YEMOT_API_TOKEN','')
    root_path=cfg.get('YEMOT_ROOT_PATH','/')
    if (len(cfg)!=len(lines) or not re.fullmatch(r'[a-zA-Z0-9_.=-]{25,512}',key)
            or not re.fullmatch(r'0[0-9]{9}',system) or cfg.get('YEMOT_SYSTEM_ID')!=system):
        raise Stop('CHECK_SAVED_CONFIGURATION')
    if ask('GetSession',key).get('username')!=system:
        raise Stop('WRONG_SYSTEM')
    root=ask('GetIVR2Dir',key,root_path)
    if (root.get('thisPath') not in ('/','ivr2:/','ivr2:') or not isinstance(root.get('extIni'),dict)
            or root['extIni'].get('type')!='menu' or not isinstance(root.get('dirs'),list)):
        raise Stop('UNVERIFIED_MENU')
    digits=set()
    for entry in root['dirs']:
        if not isinstance(entry,dict) or not isinstance(entry.get('name'),str) or not entry['name']:
            raise Stop('UNVERIFIED_LIST')
        for value in (entry['name'],entry.get('what','')):
            if not isinstance(value,str):
                raise Stop('UNVERIFIED_LIST')
            match=re.fullmatch(r'(?:ivr2:)?/?([0-9])/?',value)
            if match:
                digits.add(match[1])
    if eight:
        return backup_eight(folder,system,root,key,ask)
    if inventory:
        return inventory_playback(root,key,ask)
    if snapshot:
        # This is a settings snapshot, not an archive of prompts or child media.
        # Save no authentication response or provider body in the report.
        if folder.stat().st_mode & 0o077:
            folder=Path(tempfile.mkdtemp(dir=folder,prefix='yemot-private-'))
        data={'root':root['thisPath'],'extIni':root['extIni'],
              'directories':[{k:entry[k] for k in ('name','what','extType') if k in entry}
                              for entry in root['dirs']]}
        raw=json.dumps(data,ensure_ascii=False,sort_keys=True).encode()
        if key.encode() in raw:
            raise Stop('UNEXPECTED_SECRET_IN_MENU')
        with tempfile.NamedTemporaryFile(dir=folder,prefix='yemot-root-',suffix='.json',delete=False) as out:
            os.fchmod(out.fileno(),0o600)
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        if json.loads(Path(out.name).read_bytes())!=data:
            raise Stop('SNAPSHOT_NOT_VERIFIED')
        print('ROOT_SETTINGS_SAVED',out.name)
        print('ROOT_TYPE_ONLY' if set(root['extIni'])=={'type'} else 'EXTRA_ROOT_SETTINGS')
        for entry in root['dirs']:
            name=entry['name']
            if re.fullmatch('[0-9]',name):
                kind=entry.get('extType')
                print('DIGIT',name,kind if kind in ('menu','api','playfile','admin_login','confbridge') else 'OTHER_OR_UNKNOWN')
    print('MENU_CONFIRMED',len(root['dirs']))
    print('LISTED_DIGITS',''.join(sorted(digits)) or 'NONE')
    if len(digits)==10:
        print('ALL_DIGITS_OCCUPIED')

# Reuse the reviewed HTTPS check inside the running app. Neither token leaves
# its existing environment except in its own authenticated HTTPS requests.
def check_bridge():
    import subprocess
    source=subprocess.check_output(
        ['git','cat-file','blob','6ec1d1142dc3a13332a117b65a118a85230ccef9'],
        stderr=subprocess.DEVNULL,timeout=5)
    source+=b"""
const key=process.env.YEMOT_BRIDGE_TOKEN;
if (!key || key===process.env.YEMOT_PILOT_TOKEN || key===process.env.VOICE_ELEMENTS_BRIDGE_TOKEN)
  process.exit(2);
await check('incoming',key);
console.log('BRIDGE_PROMPT_DIGIT_HANGUP_OK');
"""
    result=subprocess.run(['docker','exec','-i','mirkam-line','node','--input-type=module','-'],
                          input=source,capture_output=True,timeout=32)
    if result.returncode or result.stdout.strip()!=b'BRIDGE_PROMPT_DIGIT_HANGUP_OK':
        raise Stop('BRIDGE_CHECK_FAILED')
    print('BRIDGE_PROMPT_DIGIT_HANGUP_OK')

def preflight(system,snapshot=False):
    failed=False
    for label,task in [('MENU',lambda:inspect_menu(Path('/opt/mirkam-private'),system,snapshot=snapshot)),
                       ('BRIDGE',check_bridge)]:
        try:
            task()
        except Stop as error:
            print(error)
            failed=True
        except Exception:
            print(label+'_CHECK_INCOMPLETE')
            failed=True
    if failed:
        raise Stop('CHECK_INCOMPLETE_NO_CHANGE')
    print('CHECKS_OK_NO_CHANGE_CALL_UNTESTED')

def inventory_playback(root,key,ask):
    # Never follow directory paths supplied by the provider into other subtrees.
    settings=root['extIni']
    width=str(settings.get('digits',''))
    print('MENU_DIGITS',width if width in ('1','2','3') else 'UNCONFIRMED')
    prefix='ivr2:/' if root.get('_requestedRoot',root['thisPath']).startswith('ivr2:') else '/'
    groups={'NO_LISTED_CONTENT':[], 'CONTENT_PRESENT':[], 'CHECK_REQUIRED':[]}
    empty=[]
    for digit in '12345678':
        entries=[item for item in root['dirs'] if item.get('name')==digit]
        if len(entries)!=1 or entries[0].get('extType')!='playfile':
            groups['CHECK_REQUIRED'].append(digit)
            continue
        child=ask('GetIVR2Dir',key,prefix+digit)
        config=child.get('extIni')
        if (child.get('thisPath') not in ('/'+digit,'ivr2:/'+digit)
                or not isinstance(config,dict) or config.get('type')!='playfile'):
            groups['CHECK_REQUIRED'].append(digit)
            continue
        lists=[child.get(k) for k in ('files','dirs','messages','html')]
        if all(isinstance(v,list) and not v for v in lists[:3]):
            empty.append(digit)
        ini=child.get('ini')
        if any(isinstance(v,list) and v for v in lists):
            groups['CONTENT_PRESENT'].append(digit)
        elif (any(not isinstance(v,list) for v in lists) or not isinstance(ini,list)
              or any(not isinstance(f,dict) or f.get('name')!='ext.ini' for f in ini)
              or any(v not in (None,'',False) for k,v in config.items() if k not in ('type','title'))):
            groups['CHECK_REQUIRED'].append(digit)
        else:
            groups['NO_LISTED_CONTENT'].append(digit)
    print('NO_FILES_CHILDREN_OR_MESSAGES',','.join(empty) or 'NONE')
    for name,values in groups.items():
        print(name,','.join(values) or 'NONE')
    print('INVENTORY_READ_ONLY_NO_CHANGE')

def backup_eight(folder,system,root,key,ask):
    entries=[row for row in root['dirs'] if row.get('name')=='8']
    if (len(entries)!=1 or entries[0].get('extType')!='playfile'
            or str(root['extIni'].get('digits'))!='1'):
        raise Stop('EIGHT_MENU_CHANGED')
    prefix='ivr2:/' if root.get('_requestedRoot',root['thisPath']).startswith('ivr2:') else '/'
    child=ask('GetIVR2Dir',key,prefix+'8')
    settings=child.get('extIni')
    if (child.get('thisPath') not in ('/8','ivr2:/8') or not isinstance(settings,dict)
            or settings.get('type')!='playfile'):
        raise Stop('EIGHT_UNVERIFIED')
    data={'system':system,'path':'/8','extIni':settings}
    raw=json.dumps(data,sort_keys=True,allow_nan=False).encode()
    if key.encode() in raw:
        raise Stop('UNEXPECTED_SECRET_IN_SETTINGS')
    # Parsed settings only. Never claim lossless recovery of the original file.
    with tempfile.NamedTemporaryFile(dir=folder,prefix='yemot-eight-',suffix='.json',delete=False) as out:
        os.fchmod(out.fileno(),0o600)
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    if json.loads(Path(out.name).read_bytes())!=data:
        raise Stop('EIGHT_BACKUP_FAILED')
    print('EIGHT_SETTINGS_SAVED',len(settings))
    print('EIGHT_TYPE_ONLY' if set(settings)=={'type'} else 'EIGHT_EXTRA_SETTINGS')
    for name in ('files','dirs','messages','html'):
        items=child.get(name)
        print('EIGHT_'+name.upper(),len(items) if isinstance(items,list) else 'UNKNOWN')
    print('API_FIELDS_PRESENT' if any(k.lower().startswith('api_') for k in settings) else 'NO_API_FIELDS_LISTED')
    print('PARSED_ONLY_NO_ROUTING_CHANGE')

def main():
    if len(sys.argv)==3 and sys.argv[1]=='--backup-eight' and os.geteuid()==0:
        return inspect_menu(Path('/opt/mirkam-private'),sys.argv[2],eight=True)
    if len(sys.argv)==3 and sys.argv[1]=='--inventory' and os.geteuid()==0:
        return inspect_menu(Path('/opt/mirkam-private'),sys.argv[2],inventory=True)
    if len(sys.argv)==3 and sys.argv[1] in ('--check','--snapshot') and os.geteuid()==0:
        return preflight(sys.argv[2],sys.argv[1]=='--snapshot')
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
