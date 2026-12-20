"""Install or revert chat latency changes only on the continuous-turn pilot."""
import os,sys,fcntl,subprocess,re,json
from pathlib import Path
INSTALLER='cf0f2116fcbc78ba23cb84060e5915029247f521'
TALK='0d611415ad067c808c9136ee4ff3d08cb95d71ff'
QUIET='27aa2a79a57927dd7c7d4133751773dfdfc2f09b'
FILES=['src/mirkam/yemot-line.js','src/mirkam/providers.js']

def report(log):
    for line in log.splitlines()[-250:]:
        if not line.startswith(b'LINE_CHAT_MS '):continue
        try:row=json.loads(line.split(b' ',1)[1])
        except ValueError:continue
        fields=('download','transcription','answerAndSave','total')
        if isinstance(row,dict) and all(type(row.get(k)) is int and 0<=row[k]<=3600000 for k in fields):
            print('MS',*(k+'='+str(row[k]) for k in fields))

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
    def files(rev,paths):return {f:m['git']('show',rev+':'+f) for f in paths}
    voice='src/mirkam/voice.js'
    check(m['isolated'](base,'cat /app/'+voice)==files(TALK,[voice])[voice],'VOICE_VERSION_REVIEW')
    current={f:m['isolated'](base,'cat /app/'+f) for f in FILES}
    previous,target=files(TALK,FILES),files(QUIET,FILES)
    rev=QUIET
    if current==target:
        print('QUIET_INSTALLED')
        try:report(m['docker']('logs','--tail','250',old))
        except Exception:print('TIMINGS_UNAVAILABLE')
        if input('Enter to keep. Only when idle type RESTORE to revert to TALK: ')!='RESTORE':return
        rev,target=TALK,previous
    else:check(current==previous,'TALK_VERSION_REVIEW')
    image=m['build'](base,target,files(rev,m['TESTS']))
    print('ISOLATED_TESTS_OK')
    if rev==QUIET and input('Only after calls end. Brief restart. Type QUIET: ')!='QUIET':
        print('NO_SERVICE_CHANGE')
        return
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'LAYOUT_DRIFT')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('QUIET_INSTALLED_ROUTING_UNCHANGED' if rev==QUIET else 'TALK_RESTORED_ROUTING_UNCHANGED')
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
