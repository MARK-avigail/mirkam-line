"""Stage the trial only on a matching COURTS image. No credential or route changes."""
import os,sys,subprocess
from pathlib import Path
COURTS='cf9874dcfbae372ed1e9b613f3fd9feb953f293e'
REV='3093e95fb2568edb2419ad63e28833ff0546be95'

def stage(c,m,q):
    c['PREV']=c['REV']
    c['REV']=REV
    c['FILES']=c['FILES']+c['NEW']
    c['NEW']=['src/mirkam/fax-trial.js']
    original=c['build']
    def build(mod,base,target):
        image=original(mod,base,target)
        extra={'scripts/mirkam-tests/'+name:mod['git']('show',REV+':scripts/mirkam-tests/'+name)
               for name in ('ui-harness.js','fax-trial.test.js','ictfax.test.js','fax-inbox-ui.test.js')}
        mod['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/public public
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node scripts/mirkam-tests/ictfax.test.js
node scripts/mirkam-tests/fax-trial.test.js
node scripts/mirkam-tests/fax-inbox-ui.test.js
""",mod['archive'](extra))
        print('FAX_TESTS_OK_NO_LIVE_SEND')
        return image
    c['build']=build
    def confirm(_):
        answer=q['confirm']('When idle only. Brief restart. Type FAXTEST to install code only, Enter to skip: ')
        return 'COURTS' if answer=='FAXTEST' else ''
    def account(mod):
        print('FAX_TRIAL_CODE_PRESENT_NO_CONFIG_CHANGE')
        q['account'](mod)
    c['update'](m,dict(confirm=confirm,account=account))

if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    c={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',COURTS]),c)
    q=c['load']('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m=c['load'](q['INSTALLER'])
    try:
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            stage(c,m,q)
    except m['Stop'] as error:sys.exit(str(error))
    except Exception as e:sys.exit('FAX_TRIAL_REVIEW_'+type(e).__name__)
