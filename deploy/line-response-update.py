"""Update two files of the already enabled single-account pilot. Optional family mail only. Preserve routing."""
import tempfile,stat,fcntl,os,re,subprocess,sys
from pathlib import Path
INSTALLER='cf0f2116fcbc78ba23cb84060e5915029247f521'
REV='0d611415ad067c808c9136ee4ff3d08cb95d71ff'
BEFORE={'src/mirkam/voice.js':'9ecb4cad1426e3fa2953dc383e445058bde19e71',
        'src/mirkam/yemot-line.js':'c721dd511688104d3b855cba45b00198e9ee3e8c'}

PREVIOUS_MAIL={'src/mirkam/voice.js':'2305815981716ef9ebae487a88c18467dbf89d12',
               'src/mirkam/yemot-line.js':'3802bde35e96e46a33e5c56223d9a60dd0726751'}

COURT="""import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {Store} from './src/mirkam/store.js';
import {Mirkam} from './src/mirkam/service.js';
import {liveProviders} from './src/mirkam/providers.js';
const store=Object.create(Store.prototype);
store.key=process.env.DATA_ENCRYPTION_KEY?Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64'):readFileSync('/data/encryption.key');
store.db=new DatabaseSync('/data/mirkam.sqlite',{readOnly:true});
try{
 const users=store.list('user').filter(u=>u.code===process.env.YEMOT_AUDIO_PILOT_CODE&&u.active&&!u.oversight);
 if(users.length!==1)throw Error();
 const service=new Mirkam(store);
 const providers=liveProviders();
 const email=providers.supports('email')&&typeof providers.familyMail==='function'&&await import('nodemailer').then(()=>true,()=>false);
 console.log(service.membership(users[0].id).status==='expired'?'MEMBERSHIP_INACTIVE':'MEMBERSHIP_OK',
   service.contacts(users[0].id).length?'CONTACTS_OK':'NO_CONTACTS',email?'SMTP_CONFIGURED':'SMTP_MISSING');
 console.log(service.destinations().some(t=>t.prisons.includes(users[0].prison))?'MATCH':'MISSING');
}finally{store.close();}
"""
def update(m):
    check=m['check']
    old,fid=m['layout']()
    fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    app=m['inspect'](old)
    env=dict(entry.split('=',1) for entry in app['Config']['Env'])
    check(re.fullmatch('[0-9]{6}',env.get('YEMOT_AUDIO_PILOT_CODE','')) and
          env.get('YEMOT_MEMBER_WORKFLOWS')=='yes' and not env.get('YEMOT_MEMBER_DELIVERY')
          and env.get('YEMOT_LINE_AUDIO_DIR')=='/98' and env.get('YEMOT_LINE_AUDIO_TOKEN'),'PILOT_REQUIRED')
    m['verify_enabled'](old)
    try:status=m['docker']('exec','-w','/app',old,'node','--input-type=module','-e',COURT).strip()
    except Exception:status=None
    check(status and re.fullmatch(rb'MEMBERSHIP_(OK|INACTIVE) (CONTACTS_OK|NO_CONTACTS) SMTP_(CONFIGURED|MISSING)\s+(MATCH|MISSING)',status),'PILOT_CHECK_INCOMPLETE')
    flags,court=status.decode().splitlines()
    print(flags,'COURT_'+court,flush=True)
    smtp='SMTP_CONFIGURED' in flags
    flag='YEMOT_PILOT_FAMILY_MAIL'
    base=app['Image']
    get=m['git']
    target={f:get('show',REV+':'+f) for f in BEFORE}
    current={f:m['isolated'](base,'cat /app/'+f) for f in BEFORE}
    check(flag not in env or env[flag]=='yes','MAIL_CONFIG_REVIEW')
    if current==target:
        print('TALK_ALREADY_INSTALLED')
        return
    versions=(PREVIOUS_MAIL,) if flag in env else (BEFORE,PREVIOUS_MAIL)
    check(any(all(current[f]==get('cat-file','blob',sha) for f,sha in version.items())
              for version in versions),'PILOT_VERSION_REVIEW')
    tests={f:get('show',REV+':'+f) for f in m['TESTS']}
    image=m['build'](base,target,tests)
    print('ISOLATED_TALK_TESTS_OK')
    offer=smtp and flag not in env
    action=input('Only after calls end. Brief restart. TALK keeps current mail settings'+(' or MAIL to also allow real family mail after caller confirmation' if offer else '')+': ')
    if action!='TALK' and not (offer and action=='MAIL'):
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    if action=='TALK':
        m['install'](old,image,fax,enable=True,upgrade=True)
    else:
        runtime=m['PRIVATE']/'runtime.env'
        st=runtime.lstat()
        check(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077,'PRIVATE_FILE_REQUIRED')
        raw=runtime.read_bytes()
        check(not any(line.strip().startswith(flag.encode()) for line in raw.splitlines()),'MAIL_CONFIG_REVIEW')
        with tempfile.TemporaryDirectory(dir=m['PRIVATE']) as tmp:
            staged=Path(tmp)/'runtime.env'
            with os.fdopen(os.open(staged,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as f:
                f.write(raw+(b'' if raw.endswith(b'\n') else b'\n')+b'YEMOT_PILOT_FAMILY_MAIL=yes\n')
                f.flush()
                os.fsync(f.fileno())
            m['install'](old,image,fax,enable=True,upgrade=True,rotation=(staged,{flag:'yes'}))
    print(action+'_PILOT_INSTALLED_ROUTING_UNCHANGED')

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    m={'__name__':'release'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',INSTALLER]),m)
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            update(m)
    except m['Stop'] as e:sys.exit(str(e))
    except Exception:sys.exit('PILOT_CHECK_INCOMPLETE')
