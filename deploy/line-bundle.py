"""One checked image upgrade. No routing, grant, env or delivery changes."""
import os,sys,subprocess
from pathlib import Path

COURT_HELPER='cf9874dcfbae372ed1e9b613f3fd9feb953f293e'
REV='058192e62871751906beb48d4ab2371d732075d2'
ACCESS='91d82e838239516ed689a0f85a96ee4a27464f77'
MAIL='f7a953da297d820225bb44dc5b7cba8dc94814b8'
BUNDLE='1e8105175261558334d9ba8a3f884b8f4bac37dd'
COURTS='7de4d53381faaa7445233960c714c9419b913d99'
FAXTEST='3093e95fb2568edb2419ad63e28833ff0546be95'
VOICE24='b2c50f2c5a2b839d5fd85d3dd6a134375aaba65f'
SUMMARY='0358983e166b48a2560e14ef7a9c6850c8d29629'

def summary(m,a):
    try:
        raw=m['docker']('exec','-w','/app',m['APP'],'node','--input-type=module','-e',a['SUMMARY'])
        a['flags'](raw)
    except Exception:print('CONFIG_CHECK_INCOMPLETE')

def stage(c,m,q,a):
    check=m['check']
    old,fid=m['layout']()
    fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    m['verify_enabled'](old)
    app=m['inspect'](old)
    base=app['Image']
    env=dict(x.split('=',1) for x in app['Config']['Env'])
    check(not env.get('YEMOT_MEMBER_DELIVERY') and env.get('YEMOT_AUDIO_PILOT_CODE'),'PILOT_REQUIRED')
    paths=c['FILES']+c['NEW']+['src/mirkam/yemot-line.js']
    trial='src/mirkam/fax-trial.js'
    def source(rev,path):return m['git']('show',rev+':'+path)
    def installed(path):return m['isolated'](base,'cat /app/'+path)
    http='src/mirkam/http.js'
    data=installed(http)
    prev=next((r for r in (REV,ACCESS,MAIL,BUNDLE,VOICE24,FAXTEST,COURTS) if data==source(r,http)),None)
    check(prev,'UNKNOWN_HTTP_NO_CHANGE')
    book='src/mirkam/phonebook.js'
    if prev==REV:paths.append(book)
    else:
        check(not env.get('YEMOT_VIP_ROUTES'),'REVIEW_PREEXISTING_VIP')
        m['isolated'](base,'test ! -e /app/'+book)
    if prev==COURTS:
        check(env.get('ICTFAX_TRIAL_ENABLED')!='yes','FAX_CONFIG_REVIEW')
        m['isolated'](base,'test ! -e /app/'+trial)
    else:paths.append(trial)
    for path in paths:
        check(installed(path)==source(prev,path),'REVIEW_'+path.split('/')[-1])
    if prev==REV:
        print('DUAL_ALREADY_INSTALLED_NO_RESTART')
        return summary(m,a)
    if prev==COURTS:paths.append(trial)
    paths.append(book)
    c['REV']=REV
    print('BUILDING_ISOLATED_BUNDLE',flush=True)
    image=c['build'](m,base,{path:source(REV,path) for path in paths})
    extra=['scripts/mirkam-tests/'+n for n in ('http.test.js','ictfax.test.js','fax-trial.test.js','ui-harness.js','fax-inbox-ui.test.js','management-ui.test.js','shell-dossier.test.js','family-inbox.test.js','family-inbox-ui.test.js')]
    extra.append("scripts/mail/read-family-inbox.py")
    m['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/public public
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --test-name-pattern='combined line requires|owner can correct oversight|personal mail grant|owner can grant|only owner sees the enabled fax trial|consolidated readiness|owner readiness includes' scripts/mirkam-tests/http.test.js
node scripts/mirkam-tests/ictfax.test.js
node scripts/mirkam-tests/fax-trial.test.js
node scripts/mirkam-tests/fax-inbox-ui.test.js
node scripts/mirkam-tests/management-ui.test.js
node scripts/mirkam-tests/shell-dossier.test.js
node scripts/mirkam-tests/family-inbox.test.js
node scripts/mirkam-tests/family-inbox-ui.test.js
""",m['archive']({path:source(REV,path) for path in extra}))
    print('BUNDLE_OFFLINE_TESTS_OK',flush=True)
    if q['confirm']('Only when idle. One brief app restart. Type DUAL to install or Enter to skip: ')!='DUAL':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('DUAL_INSTALLED_ROUTING_UNCHANGED',flush=True)
    summary(m,a)

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    c={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',COURT_HELPER]),c)
    q=c['load']('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m=c['load'](q['INSTALLER'])
    a=c['load'](SUMMARY)
    try:
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            stage(c,m,q,a)
    except m['Stop'] as error:sys.exit(str(error))
    except Exception as e:sys.exit('BUNDLE_REVIEW_'+type(e).__name__)
