"""One checked image upgrade. No routing, grant, env or delivery changes."""
import os,sys,subprocess
from pathlib import Path

COURT_HELPER='cf9874dcfbae372ed1e9b613f3fd9feb953f293e'
REV='392e9395e6ad71fc8fdcf8ee67864e20808ddfc0'
ACTIVITY='06609769d547252afeb6a05611d9166a7ee2eede'
PREV='8df9b39b80d538f26f2ab82eb51f5d8ab0034cd3'

def stage(c,m,q):
    check=m['check']
    old,fid=m['layout']()
    fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    m['verify_enabled'](old)
    app=m['inspect'](old)
    base=app['Image']
    env=dict(x.split('=',1) for x in app['Config']['Env'])
    check(not env.get('YEMOT_MEMBER_DELIVERY') and env.get('YEMOT_AUDIO_PILOT_CODE'),'PILOT_REQUIRED')
    paths=['src/mirkam/voice.js', 'src/mirkam/yemot-line.js', 'src/mirkam/http.js', 'src/mirkam/staff.js', 'public/mirkam/app.js', 'public/mirkam/style.css']
    def source(rev,path):return m['git']('show',rev+':'+path)
    def installed(path):return m['isolated'](base,'cat /app/'+path)
    live={p:installed(p) for p in paths}
    if all(live[p]==source(REV,p) for p in paths):
        print('ACTIVITY_ALREADY_INSTALLED_NO_RESTART')
        return
    prior=next((rev for rev in (PREV,ACTIVITY) if all(live[p]==source(rev,p) for p in paths)),None)
    check(prior,'REVIEW_INSTALLED_VERSION')
    for p in ['src/mirkam/service.js','src/mirkam/phonebook.js']:
        check(installed(p)==source(prior,p),'REVIEW_'+p.split('/')[-1])
    c['REV']=REV
    print('BUILDING_ISOLATED_BUNDLE',flush=True)
    # The first verification unpacks its own test archive in a fresh /tmp.
    parser='scripts/mail/read-family-inbox.py'
    build_tools=dict(m,TESTS=[*m['TESTS'],parser])
    image=c['build'](build_tools,base,{path:source(REV,path) for path in paths})
    extra=['scripts/mirkam-tests/'+n for n in ('yemot-line.test.js','http.test.js','ictfax.test.js','fax-trial.test.js','ui-harness.js','fax-inbox-ui.test.js','management-ui.test.js','shell-dossier.test.js','family-inbox.test.js','family-inbox-ui.test.js')]
    extra.append(parser)
    m['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/public public
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --test-name-pattern='line activity is owner only|combined line requires|owner can correct oversight|personal mail grant|owner can grant|only owner sees the enabled fax trial|consolidated readiness|owner readiness includes' scripts/mirkam-tests/http.test.js
node --test-name-pattern='4 1 records|long family mail|4 1 to 4 2|four independent subscribers|line activity counts' scripts/mirkam-tests/yemot-line.test.js
node scripts/mirkam-tests/ictfax.test.js
node scripts/mirkam-tests/fax-trial.test.js
node scripts/mirkam-tests/fax-inbox-ui.test.js
node scripts/mirkam-tests/management-ui.test.js
node scripts/mirkam-tests/shell-dossier.test.js
node scripts/mirkam-tests/family-inbox.test.js
node scripts/mirkam-tests/family-inbox-ui.test.js
""",m['archive']({path:source(REV,path) for path in extra}))
    print('BUNDLE_OFFLINE_TESTS_OK',flush=True)
    if q['confirm']('Only when idle. One brief app restart. Type LIVE to install or Enter to skip: ')!='LIVE':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('ACTIVITY_INSTALLED_ROUTING_UNCHANGED',flush=True)

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    c={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',COURT_HELPER]),c)
    q=c['load']('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m=c['load'](q['INSTALLER'])
    try:
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            stage(c,m,q)
    except m['Stop'] as error:sys.exit(str(error))
    except Exception as e:sys.exit('BUNDLE_REVIEW_'+type(e).__name__)
