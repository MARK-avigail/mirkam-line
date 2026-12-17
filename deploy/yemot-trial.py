"""Time-limited direct root trial. Detached service, manual start only; no production data."""
import select,fcntl,getpass,json,os,re,secrets,socket,stat,subprocess,sys,tempfile,time,warnings
from pathlib import Path

BACKUP='33e74e6556762439d560af7e7a57226db689028c'
SETTINGS='cf259c57e3a9c4d0250016f2d728ae97ecfd047b'
HTTPS='02c6fedc72d7b5363123af8888238e16a4cd2194'
REV='a26f9aebab66c1c0f2f41a1e908890a7996a79fa'
SECONDS=180
START_WAIT=300

def check(value):
    if not value:raise ValueError('TRIAL_CHECK_FAILED')

def module(sha):
    src=subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL)
    env={'__name__':'isolated'}
    exec(compile(src,'verified-helper','exec'),env)
    return env

def window(b,path,expected,read,install,restore,wait,report):
    original=b['load_original'](path)
    check(read()==original and read()==original)
    try:
        try:install(expected)
        except UploadProblem as error:
            report(str(error))
            raise
        except Exception:
            report('UPLOAD_UNCONFIRMED')
            raise
        returned=read()
        if returned!=expected:
            report('ROOT_READBACK_MISMATCH')
            check(False)
        wait()
    finally:
        try:
            def recovery_read():
                for delay in (0,1,3):
                    if delay:time.sleep(delay)
                    try:return read()
                    except Exception:
                        if delay==3:raise
            result=b['restore'](path,expected,recovery_read,restore)
            check(result in ('ALREADY_ORIGINAL','ORIGINAL_BYTES_VERIFIED'))
            report('ROOT_ORIGINAL_VERIFIED')
        except BaseException:
            report('URGENT_ROOT_RESTORE_UNCONFIRMED')
            raise

class UploadProblem(Exception):pass

def install_once(provider,key,payload):
    conn=provider['ProviderConnection']('www.call2all.co.il',443,timeout=10)
    try:
        body=json.dumps(provider['upload_fields'](payload)).encode()
        conn.request('POST','/ym/api/UploadTextFile',body,
                     {'Authorization':key,'Content-Type':'application/json'})
        response=conn.getresponse()
        if response.status!=200:
            raise UploadProblem('UPLOAD_HTTP_'+str(int(response.status)))
        result=json.loads(response.read(65536))
        if result.get('responseStatus')!='OK':
            status=result.get('responseStatus')
            label=status if status in ('ERROR','FORBIDDEN','EXCEPTION') else 'OTHER'
            raise UploadProblem('UPLOAD_'+label+'_'+provider['reason'](result))
    finally:conn.close()

def line(h,fn):
    helper=module(h['PRIVATE'])
    stage=module(helper['STAGE'])
    run=stage['run']
    stage['REV']=REV
    before=stage['containers']()
    check(h['https']('GET','/health')[0]==200)
    data=stage['bundle']()
    stage['verify'](before[0][1],data)
    helper['NAME']='mirkam-trial-'+secrets.token_hex(8)
    cid=helper['launch'](run,before[0][1],data,helper['blob'](helper['LISTENER']))
    try:
        addr=run('docker','port',cid,'3186/tcp').decode().strip()
        check(re.fullmatch('127[.]0[.]0[.]1:[0-9]{1,5}',addr))
        credentials=json.loads(run('docker','exec',cid,'cat','/tmp/line-ready'))
        def ready(proof):
            h['verify'](proof,credentials)
            fn(*credentials)
        h['temporary'](int(addr.split(':')[1]),ready,accept_provider=True)
    finally:run('docker','rm','-f',cid)
    check(before==stage['containers']() and h['https']('GET','/health')[0]==200)

def serve(peer):
    peer.settimeout(60)
    def report(msg):
        print(msg,flush=True)
        try:peer.sendall((msg+'\n').encode())
        except OSError:pass
    b=module(BACKUP)
    h=module(HTTPS)
    settings=module(SETTINGS)
    provider=b['helper']()
    provider['upload_fields']=b['upload_fields']
    with peer.makefile('rb') as stream:
        key=stream.readline(514).strip().decode('ascii')
        check(re.fullmatch('[a-zA-Z0-9_.=-]{25,512}',key))
        check(provider['query']('GetSession',key).get('username')==b['SYSTEM'])
        read,restore=b['provider_io'](provider,key)
        folder=b['PRIVATE']
        meta=folder.lstat()
        check(stat.S_ISDIR(meta.st_mode) and meta.st_uid==os.geteuid() and not meta.st_mode&0o022)
        paths=list(folder.glob('root-'+b['SYSTEM']+'-*.ini'))
        check(len(paths)==1)
        path=paths[0]
        raw=b['load_original'](path)
        check(raw==read())
        check(set(b['original'](raw)) <= {'type','title','digits','timeout','attempts'})
        def trial(code,pin,token):
            fields=settings['direct_settings'](b['original'](raw),token,key)
            payload=''.join(k+'='+v+'\n' for k,v in fields.items()).encode('ascii')
            # Verify that the human is still present before the first mutation.
            peer.sendall(b'READY\n')
            peer.settimeout(START_WAIT+5)
            try:answer=stream.readline(16)
            except TimeoutError:answer=b'EXPIRED\n'
            if answer!=b'START\n':
                report('START_EXPIRED_NO_CHANGE' if answer==b'EXPIRED\n' else 'CANCELLED_NO_CHANGE')
                return
            peer.settimeout(60)
            def wait():
                peer.sendall(('CALL_NOW '+str(code)+' '+str(pin)+'\n').encode())
                peer.settimeout(SECONDS)
                try:peer.recv(1) # end, disconnect, or deadline
                except OSError:pass
            window(b,path,payload,read,lambda data:install_once(provider,key,data),restore,wait,report)
        line(h,trial)
        report('TRIAL_CLEANUP_VERIFIED')

def worker(path):
    with socket.socket(socket.AF_UNIX) as peer:
        peer.connect(path)
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            serve(peer)

def start():
    check(sys.stdin.isatty() and sys.stdout.isatty())
    warnings.simplefilter('error',getpass.GetPassWarning)
    key=getpass.getpass('Temporary Yemot key (hidden): ').strip()
    check(re.fullmatch('[a-zA-Z0-9_.=-]{25,512}',key))
    with tempfile.TemporaryDirectory(dir='/run') as folder,socket.socket(socket.AF_UNIX) as server:
        path=folder+'/trial.sock'
        server.bind(path)
        server.listen(1)
        server.settimeout(25)
        script=Path(folder)/'worker.py'
        script.write_bytes(Path(__file__).read_bytes())
        subprocess.run(['systemd-run','--quiet','--collect','--unit=mirkam-direct-trial',
                        '--working-directory=/opt/mirkam-line','--property=LimitCORE=0',
                        '/usr/bin/python3','-I',str(script),'--worker',path],check=True)
        with server.accept()[0] as peer,peer.makefile('rb') as stream:
            peer.settimeout(START_WAIT+60)
            peer.sendall((key+'\n').encode())
            for raw in stream:
                msg=raw.decode().strip()
                if msg=='READY':
                    print('All callers switch to demo for up to 3 minutes. Type START within 5 minutes:',flush=True)
                    ready=select.select([sys.stdin,peer],[],[],START_WAIT)[0]
                    if peer in ready:continue
                    if not ready:peer.sendall(b'EXPIRED\n')
                    elif sys.stdin.readline().strip()=='START':peer.sendall(b'START\n')
                    else:peer.sendall(b'CANCEL\n')
                elif msg.startswith('CALL_NOW '):
                    print(msg,flush=True)
                    print('Press Enter after your call to restore the menu.',flush=True)
                    if select.select([sys.stdin],[],[],SECONDS-1)[0]:
                        sys.stdin.readline()
                        peer.sendall(b'E')
                else:print(msg,flush=True)
                if msg=='TRIAL_CLEANUP_VERIFIED':return
            raise ValueError('NO_FINAL_STATUS')

if __name__=='__main__':
    try:
        check(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line'))
        if len(sys.argv)==3 and sys.argv[1]=='--worker':worker(sys.argv[2])
        elif sys.argv[1:]==['--three-minute-demo']:start()
        else:sys.exit('NO_TRIAL_REQUESTED')
    except (Exception,KeyboardInterrupt):sys.exit('TRIAL_INCOMPLETE_CHECK_SERVICE_STATUS')
