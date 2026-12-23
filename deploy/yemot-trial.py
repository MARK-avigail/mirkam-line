"""Time-limited direct root trial. Detached service, manual start only; no production data."""
import http.client,http.server,threading,urllib.parse,hmac
import select,fcntl,getpass,json,os,re,secrets,socket,stat,subprocess,sys,tempfile,time,warnings
from pathlib import Path

BACKUP='33e74e6556762439d560af7e7a57226db689028c'
SETTINGS='c716f23f8c6bbdfba4d5e1271557cdd30d3a9f98'
HTTPS='02c6fedc72d7b5363123af8888238e16a4cd2194'
REV='a26f9aebab66c1c0f2f41a1e908890a7996a79fa'
MEMBER_RELEASE='4d5df9a1446ab1bda03a6c18c3ba81df3cdd2cb3'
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

def relay_handler(temporary,private,code,port=3000):
    # One per-window token, one optional test account. Only forward the current
    # answer. Never forward caller metadata, provider logs or untrusted routing fields.
    prompts={}
    lock=threading.Lock()
    closed=threading.Event()
    def send(data):
        conn=http.client.HTTPConnection('127.0.0.1',port,timeout=2)
        try:
            conn.request('POST','/api/yemot/line',urllib.parse.urlencode(data),
                         {'Content-Type':'application/x-www-form-urlencoded'})
            response=conn.getresponse()
            raw=response.read(32769)
            check(response.status==200 and len(raw)<=32768 and private.encode() not in raw)
            return raw
        finally:conn.close()
    class Relay(http.server.BaseHTTPRequestHandler):
        @staticmethod
        def finish_calls():
            closed.set()
            with lock:
                for cid in list(prompts):
                    check(send({'ApiCallId':cid,'BridgeToken':private,'hangup':'yes'})==b'')
                    del prompts[cid]
        def log_message(self,*args):pass
        def setup(self):
            super().setup()
            self.connection.settimeout(3)
        def reply(self,status,data=b''):
            self.send_response(status)
            self.send_header('Content-Type','text/plain; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_POST(self):
            try:status,raw=self.forward()
            except Exception:status,raw=200,b'go_to_folder=hangup'
            self.reply(status,raw)
        def forward(self):
            if (self.path!='/api/yemot/line' or self.headers.get_content_type()!='application/x-www-form-urlencoded'
                or 'Transfer-Encoding' in self.headers or len(self.headers.get_all('Content-Length',[]))!=1):
                return 400,b''
            size=int(self.headers['Content-Length'])
            if not 0<size<=8192:return 400,b''
            params=urllib.parse.parse_qs(self.rfile.read(size).decode(),keep_blank_values=True,max_num_fields=100)
            tokens=params.get('BridgeToken',[])
            if len(tokens)!=1 or not hmac.compare_digest(tokens[0].encode(),temporary.encode()):return 403,b''
            ids=params.get('ApiCallId',[])
            if len(ids)!=1 or not re.fullmatch('[A-Za-z0-9_.:-]{1,128}',ids[0]):return 400,b''
            cid=ids[0]
            with lock:
                check(not closed.is_set())
                data={'ApiCallId':cid,'BridgeToken':private}
                prompt=prompts.get(cid)
                end=params.get('hangup')==['yes']
                first=prompt is None
                denied=False
                if not end and prompt:
                    field,login=prompt
                    values=params.get(field,[])
                    if len(values)==1:
                        if not code or (login and values[0]!=code):denied=True
                        else:data[field]=values[0]
                    elif values:denied=True
                if end or denied:
                    data['hangup']='yes'
                elif first and (len(prompts)>=2 or any(re.fullmatch('ML[a-f0-9]{20}',k) for k in params)):
                    return 200,b'go_to_folder=hangup'
                raw=send(data)
                if end or denied:
                    prompts.pop(cid,None)
                    return 200,b'' if end else b'go_to_folder=hangup'
                match=re.search(rb'=(ML[a-f0-9]{20}),no,([16]),',raw)
                if match:
                    # A six-digit question is always a code or PIN. After a failed
                    # login the new code prompt must again enforce the allowlist.
                    pin='הקוד האישי'.encode() in raw
                    iscode=match[2]==b'6' and not pin
                    check(not first or iscode)
                    prompts[cid]=(match[1].decode(),iscode)
                else:
                    prompts.pop(cid,None)
                    check(raw.endswith(b'go_to_folder=hangup'))
                return 200,raw
    return Relay

def member_line(h,fn,code):
    release=module(MEMBER_RELEASE)
    before=release['layout']()
    release['verify_enabled'](before[0])
    path=release['PRIVATE']/'member.env'
    raw=path.read_bytes()
    check(re.fullmatch(rb'YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN=[a-f0-9]{64}\n',raw))
    private=raw.decode().splitlines()[1].split('=',1)[1]
    temporary=secrets.token_hex(32)
    handler=relay_handler(temporary,private,code)
    with http.server.ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def ready(proof):
            form={'ApiCallId':'check-'+secrets.token_hex(16)}
            check(h['https']('POST',h['PATH'],None,form)[0]==403)
            form['BridgeToken']=temporary
            try:
                status,_,body=h['https']('POST',h['PATH'],None,form)
                check(status==200 and 'תפריט מידע בלבד'.encode() in body)
            finally:
                form['hangup']='yes'
                check(h['https']('POST',h['PATH'],None,form)[2]==b'')
            fn(None,None,temporary)
        try:h['temporary'](server.server_port,ready,accept_provider=True)
        finally:
            server.shutdown()
            handler.finish_calls()
    check(before==release['layout']())

def serve(peer,member=False):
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
        if member:
            code=stream.readline(8).strip().decode('ascii')
            check(re.fullmatch(r'[0-9]{6}|',code))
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
                peer.sendall(b'CALL_NOW MEMBER_TEST\n' if member else ('CALL_NOW '+str(code)+' '+str(pin)+'\n').encode())
                peer.settimeout(SECONDS)
                try:peer.recv(1) # end, disconnect, or deadline
                except OSError:pass
            window(b,path,payload,read,lambda data:install_once(provider,key,data),restore,wait,report)
        if member:member_line(h,trial,code)
        else:line(h,trial)
        report('TRIAL_CLEANUP_VERIFIED')

def worker(path,member=False):
    with socket.socket(socket.AF_UNIX) as peer:
        peer.connect(path)
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            serve(peer,member)

def start(member=False):
    check(sys.stdin.isatty() and sys.stdout.isatty())
    warnings.simplefilter('error',getpass.GetPassWarning)
    key=getpass.getpass('Temporary Yemot key (hidden): ').strip()
    check(re.fullmatch('[a-zA-Z0-9_.=-]{25,512}',key))
    if member:
        code=getpass.getpass('Test member code only (6 digits), or Enter for greeting only: ').strip()
        check(re.fullmatch(r'[0-9]{6}|',code))
    with tempfile.TemporaryDirectory(dir='/run') as folder,socket.socket(socket.AF_UNIX) as server:
        path=folder+'/trial.sock'
        server.bind(path)
        server.listen(1)
        server.settimeout(25)
        script=Path(folder)/'worker.py'
        script.write_bytes(Path(__file__).read_bytes())
        subprocess.run(['systemd-run','--quiet','--collect','--unit=mirkam-direct-trial',
                        '--working-directory=/opt/mirkam-line','--property=LimitCORE=0',
                        '/usr/bin/python3','-I',str(script),'--member-worker' if member else '--worker',path],check=True)
        with server.accept()[0] as peer,peer.makefile('rb') as stream:
            peer.settimeout(START_WAIT+60)
            peer.sendall((key+'\n'+(code+'\n' if member else '')).encode())
            for raw in stream:
                msg=raw.decode().strip()
                if msg=='READY':
                    print('All callers switch to test for up to 3 minutes. Type START within 5 minutes:',flush=True)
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
        elif len(sys.argv)==3 and sys.argv[1]=='--member-worker':worker(sys.argv[2],True)
        elif sys.argv[1:]==['--member-trial']:start(True)
        elif sys.argv[1:]==['--three-minute-demo']:start()
        else:sys.exit('NO_TRIAL_REQUESTED')
    except (Exception,KeyboardInterrupt):sys.exit('TRIAL_INCOMPLETE_CHECK_SERVICE_STATUS')
