"""One idle-only upgrade for COURTS or FAXTEST. Does not grant access to anyone."""
import os,sys,subprocess
from pathlib import Path
BASE='cf9874dcfbae372ed1e9b613f3fd9feb953f293e'
FAXTEST='3093e95fb2568edb2419ad63e28833ff0546be95'
REV='b2c50f2c5a2b839d5fd85d3dd6a134375aaba65f'

def stage(c,m,q):
    installed=m['inspect'](m['APP'])
    base=installed['Image']
    state=m['isolated'](base,'if test -e /app/src/mirkam/fax-trial.js; then echo TRIAL; else echo COURTS; fi').strip()
    m['check'](state in (b'TRIAL',b'COURTS'),'UNRECOGNIZED_IMAGE')
    m['check']('ICTFAX_TRIAL_ENABLED=yes' not in installed['Config']['Env'] or state==b'TRIAL','FAX_CONFIG_REVIEW')
    c['PREV']=FAXTEST if state==b'TRIAL' else c['REV']
    c['REV']=REV
    trial=['src/mirkam/fax-trial.js']
    c['FILES']=c['FILES']+c['NEW']+['src/mirkam/yemot-line.js']+(trial if state==b'TRIAL' else [])
    c['NEW']=[] if state==b'TRIAL' else trial
    original=c['build']
    def build(mod,current,target):
        mod['check'](current==base,'APP_CHANGED')
        image=original(mod,current,target)
        tests={p:mod['git']('show',REV+':'+p) for p in ['scripts/mirkam-tests/'+t+'.test.js' for t in ('http','ictfax','fax-trial')]}
        mod['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/public public
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --test-name-pattern='owner can grant|only owner sees the enabled fax trial' scripts/mirkam-tests/http.test.js
node scripts/mirkam-tests/ictfax.test.js
node scripts/mirkam-tests/fax-trial.test.js
""",mod['archive'](tests))
        print('VOICE_TEST_ISOLATED_OK')
        return image
    c['build']=build
    def confirm(_):
        answer=q['confirm']('When idle only. Brief restart. Type VOICE24 to install code only or Enter to skip: ')
        return 'COURTS' if answer=='VOICE24' else ''
    def account(mod):
        print('VOICE24_INSTALLED_NO_AUTOMATIC_GRANT_NO_ROUTING')
        q['account'](mod)
    c['update'](m,dict(confirm=confirm,account=account))

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    c={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',BASE]),c)
    q=c['load']('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m=c['load'](q['INSTALLER'])
    try:
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            stage(c,m,q)
    except m['Stop'] as error:sys.exit(str(error))
    except Exception as e:sys.exit('VOICE_TEST_REVIEW_'+type(e).__name__)
