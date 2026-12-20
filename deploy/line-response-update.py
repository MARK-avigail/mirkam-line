"""Update two files of the already enabled single-account pilot. Preserve routing and environment."""
import fcntl,os,re,subprocess,sys
from pathlib import Path
INSTALLER='8a7367bfa7b17ef05309af666d69f8ba604003c7'
REV='92b9371ce88547a456528f7227a15f4657afdc1f'
BEFORE={'src/mirkam/voice.js':'226eeac5bec5007b36b377e32bc8178f81ffd46b',
        'src/mirkam/yemot-line.js':'780834a4b05327f2e97f2125c1ea2012a09396b4'}

COURT="""import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {Store} from './src/mirkam/store.js';
import {Mirkam} from './src/mirkam/service.js';
const store=Object.create(Store.prototype);
store.key=process.env.DATA_ENCRYPTION_KEY?Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64'):readFileSync('/data/encryption.key');
store.db=new DatabaseSync('/data/mirkam.sqlite',{readOnly:true});
try{
 const users=store.list('user').filter(u=>u.code===process.env.YEMOT_AUDIO_PILOT_CODE&&u.active&&!u.oversight);
 if(users.length!==1)throw Error();
 const service=new Mirkam(store);
 service.requireService(users[0].id);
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
    print({b'MATCH':'COURT_MATCH',b'MISSING':'COURT_MISSING'}.get(status,'COURT_UNCONFIRMED'),flush=True)
    base=app['Image']
    get=m['git']
    target={f:get('show',REV+':'+f) for f in BEFORE}
    current={f:m['isolated'](base,'cat /app/'+f) for f in BEFORE}
    if current==target:
        print('PETITION_PILOT_ALREADY_INSTALLED')
        return
    check(all(current[f]==get('cat-file','blob',sha) for f,sha in BEFORE.items()),'PILOT_VERSION_REVIEW')
    tests={f:get('show',REV+':'+f) for f in m['TESTS']}
    image=m['build'](base,target,tests)
    print('ISOLATED_DRAFT_TESTS_OK')
    if input('Only after calls end. Brief app restart. Type DRAFT: ')!='DRAFT':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('PETITION_PILOT_INSTALLED_ROUTING_UNCHANGED')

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
