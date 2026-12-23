"""Install or revert chat latency changes only on the continuous-turn pilot."""
import select,os,sys,fcntl,subprocess,re,json,socket,ssl,time,http.client
from pathlib import Path
INSTALLER='cf0f2116fcbc78ba23cb84060e5915029247f521'
TALK='0d611415ad067c808c9136ee4ff3d08cb95d71ff'
QUIET='27aa2a79a57927dd7c7d4133751773dfdfc2f09b'
FIX='8f6295cbfe65a6b523cba56f978eece64ca51f4f'
SHORT='503c174ab1b183fe900cadac5cea2452ac88109c'
DIRECT='235719843c4da0478f939f8aadb6b870e5edf47f'
LINE='20ad9a94c4592529568deafda944322b320ea346'
BROWSE='3e9a48635d0b20565fb075608fc1fba96a913e41'
LEGAL='c3300d3dc7c1887aad9bfed20386ec99f2b24cc2'
ASK='2cea0b183e3c37c2c783c5fb7a7f56f4820db059'
HASH='043abd5b3383a776248c3ec0f37498f3b34e27e2'
CHECK='5f0ba67d533d394e0c643e6c2bb9b944455a6a7b'
FILES=['src/mirkam/voice.js','src/mirkam/yemot.js','src/mirkam/yemot-line.js','src/mirkam/providers.js']

def report(log):
    for line in log.splitlines()[-250:]:
        if not line.startswith(b'LINE_CHAT_MS '):continue
        try:row=json.loads(line.split(b' ',1)[1])
        except ValueError:continue
        fields=('download','transcription','answerAndSave','total')
        if isinstance(row,dict) and all(type(row.get(k)) is int and 0<=row[k]<=3600000 for k in fields):
            print('MS',*(k+'='+str(row[k]) for k in fields))

def reason(e):
    if isinstance(e,ssl.SSLCertVerificationError):return 'CERTIFICATE'
    if isinstance(e,ssl.SSLError):return 'TLS'
    if isinstance(e,socket.gaierror):return 'DNS'
    if isinstance(e,(TimeoutError,subprocess.TimeoutExpired)):return 'TIMEOUT'
    if isinstance(e,subprocess.CalledProcessError):return 'COMMAND_FAILED'
    if isinstance(e,StopIteration):return 'APP_NOT_FOUND'
    if isinstance(e,BlockingIOError):return 'BUSY'
    return type(e).__name__.upper()

def retry_https(check,stop):
    def verify(status):
        for attempt in range(3):
            try:return check(status)
            except (stop,ssl.SSLError):raise
            except (TimeoutError,ConnectionError,socket.gaierror,http.client.IncompleteRead) as e:
                if attempt==2:raise
                print('HTTPS_RETRY_'+reason(e),flush=True)
                time.sleep(attempt+1)
    return verify

def show_owner(lock):
    # Match device and inode, even when a terminal truncates paths. No command arguments.
    try:
        st=os.fstat(lock.fileno())
        key=(os.major(st.st_dev),os.minor(st.st_dev),st.st_ino)
        with open('/proc/locks') as rows:
            for row in rows:
                fields=row.split()
                if len(fields)<6 or fields[1]!='FLOCK':continue
                major,minor,inode=fields[5].split(':')
                if (int(major,16),int(minor,16),int(inode))!=key:continue
                pid=int(fields[4])
                if pid<=0:continue
                print('LOCK_HOLDER_PID',pid,flush=True)
                tty=os.readlink('/proc/'+str(pid)+'/fd/0')
                if re.fullmatch(r'/dev/pts/[0-9]+',tty):
                    print('LOCK_TERMINAL',tty,flush=True)
                return
    except (OSError,ValueError):pass

def acquire(lock,stop,seconds=45):
    end=time.monotonic()+seconds
    waiting=False
    while True:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            print('LOCK_ACQUIRED',flush=True)
            return
        except BlockingIOError:
            if not waiting:
                print('WAITING_FOR_RELEASE_LOCK',flush=True)
                show_owner(lock)
                waiting=True
            left=end-time.monotonic()
            if left<=0:raise stop('LOCK_STILL_BUSY_NO_CHANGE') from None
            time.sleep(min(1,left))

def confirm(prompt):
    # A forgotten terminal must not hold the release lock indefinitely.
    print('120s. '+prompt,end='',flush=True)
    if not select.select([sys.stdin],[],[],120)[0]:
        print('CONFIRM_TIMEOUT_NO_CHANGE')
        return ''
    return sys.stdin.readline().strip()

stage='LOCK'
def mark(name):
    global stage
    stage=name
    print('CHECK_'+name,flush=True)

PROBE="""import {liveProviders} from './src/mirkam/providers.js';
const send=globalThis.fetch;
let code=0;
globalThis.fetch=async (url,opts)=>{
 if(url!=='https://api.openai.com/v1/responses'||code!==0)throw Error();
 code=-1;
 const r=await send(url,opts);code=r.status;return r;
};
const reply=await liveProviders().chat([{role:'user',text:'איזה שיר חדש נועה קירל הוציאה?'}],{channel:'telephone'});
console.log(reply.startsWith('לפי ')&&code===200?'ASK_CITED':'ASK_UNCONFIRMED_'+code);
"""
def probe(m):
    try:
        result=m['docker']('exec','-w','/app',m['APP'],'node','--input-type=module','-e',PROBE).strip()
        if re.fullmatch(rb'ASK_(?:CITED|UNCONFIRMED_(?:[0-9]{1,3}|-1))',result):
            print(result.decode())
            return
    except Exception:pass
    print('ASK_UNCONFIRMED')

ACCOUNT=r"""
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {Store} from './src/mirkam/store.js';
import {Mirkam} from './src/mirkam/service.js';
import {liveProviders} from './src/mirkam/providers.js';
const env=process.env;
if(env.MIRKAM_DATA_DIR!=='/data'||!/^\d{6}$/.test(env.YEMOT_AUDIO_PILOT_CODE))throw Error();
const store=Object.create(Store.prototype);
store.key=env.DATA_ENCRYPTION_KEY?Buffer.from(env.DATA_ENCRYPTION_KEY,'base64'):readFileSync('/data/encryption.key');
store.db=new DatabaseSync('/data/mirkam.sqlite',{readOnly:true});
try{
 const users=store.list('user').filter(u=>u.code===env.YEMOT_AUDIO_PILOT_CODE);
 if(users.length!==1||users[0].oversight)throw Error();
 const user=users[0],api=new Mirkam(store,liveProviders());
 const access=user.active&&api.membership(user.id).status!=='expired';
 const court=api.destinations().some(d=>d.prisons.includes(user.prison));
 const contact=api.contacts(user.id).length>0;
 const email=env.YEMOT_PILOT_FAMILY_MAIL==='yes'&&api.providers.supports('email');
 const ai=env.OPENAI_API_KEY&&env.YEMOT_MEMBER_WORKFLOWS==='yes';
 console.log('PILOT_ACCESS_'+(access?'ACTIVE':'INACTIVE')+' AI_CONFIG_'+(ai?'YES':'NO')+
   ' AI_LEFT_'+api.remainingAI(user.id).remaining+' COURT_'+(court?'MATCH':'MISSING')+
   ' CONTACT_'+(contact?'OK':'MISSING')+' MAIL_CONFIG_'+(email?'YES':'NO'));
}finally{store.close()}
"""
def account(m):
    try:
        out=m['docker']('exec','-w','/app',m['APP'],'node','--disable-warning=ExperimentalWarning','--input-type=module','-e',ACCOUNT).strip()
        if re.fullmatch(rb'PILOT_ACCESS_(?:ACTIVE|INACTIVE) AI_CONFIG_(?:YES|NO) AI_LEFT_[0-9]{1,9} COURT_(?:MATCH|MISSING) CONTACT_(?:OK|MISSING) MAIL_CONFIG_(?:YES|NO)',out):
            print(out.decode(),flush=True)
            return
    except Exception:pass
    print('ACCOUNT_CHECK_UNCONFIRMED',flush=True)

def update(m):
    check=m['check']
    mark('LAYOUT')
    old,fid=m['layout']()
    mark('HEALTH')
    fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    mark('CONFIG')
    app=m['inspect'](old)
    env=dict(entry.split('=',1) for entry in app['Config']['Env'])
    check(re.fullmatch('[0-9]{6}',env.get('YEMOT_AUDIO_PILOT_CODE','')) and
          env.get('YEMOT_MEMBER_WORKFLOWS')=='yes' and not env.get('YEMOT_MEMBER_DELIVERY')
          and env.get('YEMOT_LINE_AUDIO_DIR')=='/98' and env.get('YEMOT_LINE_AUDIO_TOKEN'),'PILOT_REQUIRED')
    mark('MEMBER_AUTH')
    m['verify_enabled'](old)
    base=app['Image']
    def files(rev,paths):return {f:m['git']('show',rev+':'+f) for f in paths}
    mark('APP_IMAGE')
    current={f:m['isolated'](base,'cat /app/'+f) for f in FILES}
    mark('GIT_VERSIONS')
    previous,target=files(HASH,FILES),files(CHECK,FILES)
    rev=CHECK
    action=''
    if current==target:
        print('CHECK_INSTALLED')
        account(m)
        try:report(m['docker']('logs','--tail','250',old))
        except Exception:print('TIMINGS_UNAVAILABLE')
        action=confirm('Enter to keep, WEB for one paid public search test, or RESTORE when idle to revert to HASH: ')
        if action=='WEB':return probe(m)
        if action!='RESTORE':return
        rev,target=HASH,previous
    else:check(current in (previous,files(ASK,FILES),files(LEGAL,FILES),files(DIRECT,FILES),files(LINE,FILES),files(BROWSE,FILES)),'HASH_VERSION_REVIEW')
    mark('BUILD')
    image=m['build'](base,target,files(rev,m['TESTS']))
    print('ISOLATED_TESTS_OK')
    if rev==CHECK:
        action=confirm('When idle only. Hash to finish each recording. Brief restart. Type CHECK to install, or WEB to install and run one paid public test: ')
        if action not in ('CHECK','WEB'):
            print('NO_SERVICE_CHANGE')
            return
    mark('PRE_INSTALL')
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    mark('INSTALL')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('CHECK_INSTALLED_ROUTING_UNCHANGED' if rev==CHECK else 'HASH_RESTORED_ROUTING_UNCHANGED',flush=True)
    if rev==CHECK:account(m)
    if action=='WEB':probe(m)
if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    m={'__name__':'release'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',INSTALLER]),m)
    try:
        m['external_check']=retry_https(m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            acquire(lock,m['Stop'])
            update(m)
    except m['Stop'] as e:sys.exit(str(e))
    except Exception as e:
        frame=e.__traceback__
        while frame.tb_next:frame=frame.tb_next
        detail=frame.tb_frame.f_code.co_name
        if not re.fullmatch(r'[a-zA-Z_]{1,50}',detail):detail='MAIN'
        sys.exit('QUIET_'+stage+'_'+reason(e)+'_'+detail.upper()+'_L'+str(frame.tb_lineno))
