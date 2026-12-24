"""Owner journal and verified opt-in for provider caller number forwarding."""
import os,sys,subprocess
from pathlib import Path

COURT_HELPER='cf9874dcfbae372ed1e9b613f3fd9feb953f293e'
REV='5dccee529917ec43e735fc2ff7117a1112158952'
PREV='6987198500e99d2bad903775f41a85e242334cc8'

def candidate(raw):
    values={}
    for row in raw.decode('utf-8-sig').splitlines():
        if not row.strip() or row.lstrip().startswith(';'):continue
        k,sep,v=row.partition('=')
        k=k.lower().strip()
        if not sep or k in values:raise ValueError()
        values[k]=v.strip()
    expected={'type':'api','api_link':'https://mirkam-line.159-195-86-97.sslip.io/api/yemot/line',
              'api_url_post':'yes','api_log':'no'}
    if any(values.get(k)!=v for k,v in expected.items()):raise ValueError()
    if values.get('api_phone_send')=='yes':return raw
    if values.get('api_phone_send')!='no' or raw.splitlines().count(b'api_phone_send=no')!=1:raise ValueError()
    return b''.join(line.replace(b'api_phone_send=no',b'api_phone_send=yes') if line.rstrip(b'\r\n')==b'api_phone_send=no' else line for line in raw.splitlines(True))

def enable_number(read,write,folder):
    import tempfile
    raw=read()
    new=candidate(raw)
    if new==raw:return 'PHONE_SETTING_ALREADY_YES'
    with tempfile.NamedTemporaryFile(prefix='before-phone-',dir=folder,delete=False) as f:
        os.fchmod(f.fileno(),0o600)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    if Path(f.name).read_bytes()!=raw or read()!=raw:return 'PHONE_SETTING_DRIFT_NO_WRITE'
    print('PHONE_BACKUP_VERIFIED',Path(f.name).name,flush=True)
    try:write(new)
    except Exception:pass
    try:current=read()
    except Exception:return 'PHONE_WRITE_UNCONFIRMED_DO_NOT_REPEAT'
    if current.splitlines()==new.splitlines():return 'PHONE_SETTING_VERIFIED'
    if current==raw:return 'PHONE_SETTING_UNCHANGED'
    return 'PHONE_WRITE_UNCONFIRMED_DO_NOT_REPEAT'

def provider_step():
    status='HELPER'
    try:
        def load(blob):
            env={'__name__':'isolated'}
            exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',blob],stderr=subprocess.DEVNULL),env)
            return env
        b=load('33e74e6556762439d560af7e7a57226db689028c')
        probe=load('cdb224d6457fc3e189607c3508821ad0272ab400')
        status='LOCAL_ACCOUNT'
        key=probe['saved'](b['PRIVATE'],b['SYSTEM'])
        provider=b['helper']()
        status='SESSION'
        if provider['query']('GetSession',key).get('username')!=b['SYSTEM']:return 'PHONE_SYSTEM_MISMATCH_NO_WRITE'
        status='ROOT_CHECK'
        read,write=b['provider_io'](provider,key)
        return enable_number(read,write,b['PRIVATE'])
    except Exception:return 'PHONE_'+status+'_FAILED_NO_WRITE'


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
    paths=['src/mirkam/phonebook.js','src/mirkam/yemot-line.js','src/mirkam/http.js','public/mirkam/app.js']
    def source(rev,path):return m['git']('show',rev+':'+path)
    def installed(path):return m['isolated'](base,'cat /app/'+path)
    live={p:installed(p) for p in paths}
    if all(live[p]==source(REV,p) for p in paths):
        print('JOURNAL_ALREADY_INSTALLED_NO_RESTART')
        return
    prior=PREV
    check(all(live[p]==source(prior,p) for p in paths),'REVIEW_INSTALLED_VERSION')
    for p in ['src/mirkam/service.js','src/mirkam/voice.js','src/mirkam/yemot.js']:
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
node --test-name-pattern='direct key 3|4 1 records|long family mail|4 1 to 4 2|four independent subscribers|line activity counts' scripts/mirkam-tests/yemot-line.test.js
node scripts/mirkam-tests/ictfax.test.js
node scripts/mirkam-tests/fax-trial.test.js
node scripts/mirkam-tests/fax-inbox-ui.test.js
node scripts/mirkam-tests/management-ui.test.js
node scripts/mirkam-tests/shell-dossier.test.js
node scripts/mirkam-tests/family-inbox.test.js
node scripts/mirkam-tests/family-inbox-ui.test.js
""",m['archive']({path:source(REV,path) for path in extra}))
    print('BUNDLE_OFFLINE_TESTS_OK',flush=True)
    if q['confirm']('Only when idle. One brief app restart. Type LIVE to install journal and enable caller number forwarding or Enter to skip: ')!='LIVE':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('JOURNAL_INSTALLED',flush=True)
    return True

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
            if stage(c,m,q):print(provider_step(),flush=True)
    except m['Stop'] as error:sys.exit(str(error))
    except Exception as e:sys.exit('BUNDLE_REVIEW_'+type(e).__name__)
