"""Pinned CHECK to court directory upgrade, no routing changes or live fax activation."""
import os,re,sys,subprocess
from pathlib import Path

REV='7de4d53381faaa7445233960c714c9419b913d99'
PREV='5f0ba67d533d394e0c643e6c2bb9b944455a6a7b'
FILES=['public/mirkam/app.js']+['src/mirkam/'+x+'.js' for x in ('http','providers','voice','fax','fax-inbox','service')]
NEW=['src/mirkam/court-faxes.json','src/mirkam/ictfax.js']

def load(sha):
    scope={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha]),scope)
    return scope

def build(m,base,target):
    check=m['check']
    check(re.fullmatch('sha256:[a-f0-9]{64}',base),'INVALID_BASE')
    ref='mirkam-line:rollback-'+base[7:23]
    m['docker']('tag',base,ref)
    payload={'release/'+p:data for p,data in target.items()}
    payload['Dockerfile']=('FROM '+ref+'\nCOPY release/ /app/\n').encode()
    image=m['docker']('build','--network=none','--pull=false','-q','-',data=m['archive'](payload)).decode().strip()
    check(re.fullmatch('sha256:[a-f0-9]{64}',image),'INVALID_BUILD')
    old,new=map(m['inspect'],[base,image])
    check(new['RootFS']['Layers'][:-1]==old['RootFS']['Layers'] and all(new['Config'].get(k)==old['Config'].get(k) for k in ('Cmd','Entrypoint','User','Env','Healthcheck','WorkingDir','Volumes','ExposedPorts','Labels')),'IMAGE_DRIFT')
    def tests(paths):return {p:m['git']('show',REV+':'+p) for p in paths}
    m['verify'](image,target,tests(m['TESTS']))
    extra=tests(['scripts/mirkam-tests/'+x for x in ('ui-harness.js','court-directory.test.js','fax.test.js','fax-inbox.test.js')])
    m['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/public public
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node -e 'if(require("./src/mirkam/court-faxes.json").length!==134) process.exit(1)'
node scripts/mirkam-tests/court-directory.test.js
node scripts/mirkam-tests/fax.test.js
node scripts/mirkam-tests/fax-inbox.test.js
""",m['archive'](extra))
    return image

def update(m,q):
    check=m['check']
    old,fid=m['layout']()
    fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    m['verify_enabled'](old)
    app=m['inspect'](old)
    env=dict(e.split('=',1) for e in app['Config']['Env'])
    check(not env.get('YEMOT_MEMBER_DELIVERY') and env.get('YEMOT_AUDIO_PILOT_CODE'),'PILOT_REQUIRED')
    base=app['Image']
    target={p:m['git']('show',REV+':'+p) for p in FILES+NEW}
    current={p:m['isolated'](base,'cat /app/'+p) for p in FILES}
    if all(current[p]==target[p] for p in FILES):
        check(all(m['isolated'](base,'cat /app/'+p)==target[p] for p in NEW),'PARTIAL_RELEASE')
        print('COURTS_ALREADY_INSTALLED')
        return q['account'](m)
    for path in FILES:
        check(current[path]==m['git']('show',PREV+':'+path),'REVIEW_'+path.split('/')[-1])
    for path in NEW:m['isolated'](base,'test ! -e /app/'+path)
    image=build(m,base,target)
    print('COURTS_134_ISOLATED_OK')
    if q['confirm']('Only when idle. Brief restart. Type COURTS to install or Enter to skip: ')!='COURTS':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('COURTS_INSTALLED_ROUTING_UNCHANGED')
    q['account'](m)

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    audit=load('748d05ef459fd2b52fb24fe019de26a0fc839214')
    q=load('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m=load(q['INSTALLER'])
    try:
        audit['report'](audit['inspect'](audit['APP']),audit['inspect'](audit['FAX']))
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            update(m,q)
    except m['Stop'] as error:sys.exit(str(error))
    except Exception as e:sys.exit('COURT_RELEASE_REVIEW_'+type(e).__name__)
