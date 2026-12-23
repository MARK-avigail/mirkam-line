"""Inspect only directory names and prepare the interactive code with capture and delivery off."""
import os,sys,subprocess,fcntl,re
from pathlib import Path
VERSION='294b0fa4e21bbb29fac486b5311101e4e8f57454'
RELEASE='44e3cf6c8595add5f5eac4f572a4528a7eae3ec6'
PROBE='c79727f7b48a33d36610ae07daf22cbc5abb4561'
READ='a6f71a2cd71cf93ac65d174540733b8816598837'
SYSTEM='0772618617'
def load(blob):
    scope={'__name__':'isolated'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',blob],stderr=subprocess.DEVNULL),scope)
    return scope

def available(root):
    if root.get('thisPath') not in ('/','ivr2:/','ivr2:') or root['extIni']['type']!='api':raise ValueError
    if not isinstance(root['dirs'],list):raise ValueError
    names=set()
    for item in root['dirs']:
        if not isinstance(item['name'],str) or not item['name'].strip():raise ValueError
        for raw in [item['name'],item.get('what','')]:
            name=raw.strip().removeprefix('ivr2:').strip('/')
            if '/' in name:raise ValueError
            names.add(name)
    return next((str(n) for n in range(98,89,-1) if str(n) not in names),None)

def inventory(folder):
    try:
        key=load(PROBE)['saved'](folder,SYSTEM)
        query=load(READ)['query']
        if query('GetSession',key).get('username')!=SYSTEM:raise ValueError
        choice=available(query('GetIVR2Dir',key,'/'))
        print('AUDIO_PATH_CANDIDATE_ONLY',choice or 'NONE',flush=True)
    except Exception:print('AUDIO_PATH_UNCONFIRMED',flush=True)

def prepare(m):
    check=m['check']
    old,fid=m['layout']()
    fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    app=m['inspect'](old)
    env=dict(x.split('=',1) for x in app['Config']['Env'])
    check(not any(env.get(k) for k in ['YEMOT_MEMBER_WORKFLOWS','YEMOT_MEMBER_DELIVERY',
        'YEMOT_LINE_AUDIO_DIR','YEMOT_LINE_AUDIO_TOKEN']),'REVIEW_EXISTING_AUDIO_SETTINGS')
    m['verify_enabled'](old)
    inventory(m['PRIVATE'])
    base=app['Image']
    git=m['git']
    paths=['src/mirkam/'+name+'.js' for name in ['voice','service','providers','http','yemot-line']]
    source={p:git('show',VERSION+':'+p) for p in paths}
    changed=False
    for p in paths:
        current=m['isolated'](base,'cat /app/'+p)
        if current==source[p]:continue
        allowed=[git('show',m['REV']+':'+p)]
        if p==paths[-1]:
            allowed.extend(git('cat-file','blob',b) for b in ['d5946fe0ecbfc269fa2380497a7a0219b9251f2e','4b4d5c8da3c5b2484627a87003d1ca05292ca68c'])
        check(current in allowed,'REVIEW_INSTALLED_'+Path(p).stem.upper())
        changed=True
    tests={p:git('show',VERSION+':'+p) for p in m['TESTS']}
    check(b'rejected transcription returns' in tests[m['TESTS'][-1]],'MISSING_TESTS')
    if not changed:
        m['verify'](base,source,tests)
        print('WORKFLOW_CODE_ALREADY_INSTALLED_CAPTURE_OFF')
        return
    image=m['build'](base,source,tests)
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax,'LAYOUT_DRIFT')
    print('ISOLATED_WORKFLOW_TESTS_OK_CAPTURE_DELIVERY_OFF',flush=True)
    if input('Brief app restart. Only when idle type INSTALL or Enter to skip: ')!='INSTALL':
        print('NO_SERVICE_CHANGE')
        return
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('WORKFLOW_CODE_INSTALLED_CAPTURE_DELIVERY_OFF')

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    m=load(RELEASE)
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            prepare(m)
    except m['Stop'] as e:sys.exit(str(e))
    except Exception:sys.exit('WORKFLOW_CHECK_INCOMPLETE')
