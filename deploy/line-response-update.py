"""Update two files of the already enabled single-account pilot. Preserve routing and environment."""
import fcntl,os,re,subprocess,sys
from pathlib import Path
INSTALLER='8a7367bfa7b17ef05309af666d69f8ba604003c7'
REV='f77cd5cd88e0419dc254defe110d6d8cdab9e041'
BEFORE={'src/mirkam/voice.js':'bb230eae80ae437943be851886cda72dbe09e760',
        'src/mirkam/yemot-line.js':'50d21f16cae343b7243b311c7c55180586bac705'}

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
    base=app['Image']
    get=m['git']
    target={f:get('show',REV+':'+f) for f in BEFORE}
    current={f:m['isolated'](base,'cat /app/'+f) for f in BEFORE}
    if current==target:
        print('FAST_PILOT_ALREADY_INSTALLED')
        return
    check(all(current[f]==get('cat-file','blob',sha) for f,sha in BEFORE.items()),'PILOT_VERSION_REVIEW')
    tests={f:get('show',REV+':'+f) for f in m['TESTS']}
    image=m['build'](base,target,tests)
    print('ISOLATED_WELCOME_AND_TIMING_TESTS_OK')
    if input('Only after calls end. Brief app restart. Type FAST: ')!='FAST':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('FAST_PILOT_INSTALLED_ROUTING_UNCHANGED')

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
