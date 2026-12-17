"""Build from the installed image, test without real data. Installation requires explicit --install-idle."""
import fcntl,io,json,os,re,secrets,shutil,sqlite3,subprocess,sys,tarfile,tempfile,time
from pathlib import Path
BASE='23b9c85e498577c9fd731c8de42e5897ad33a497'
REV='dc3583bec7383aa18ca54fcbad23bbc8de29b3c2'
LAYOUT='3c8967abe62788b33e8cf99371b8bbaffa686828'
FILES=['src/mirkam/'+f+'.js' for f in ('http','yemot','yemot-line')]
TESTS=['scripts/yemot-line-http.mjs','scripts/mirkam-tests/yemot-line.test.js']
APP='mirkam-line'
FAX='mirkam-ictfax'
PRIVATE=Path('/opt/mirkam-private')

class Stop(Exception):pass
def check(ok,msg):
    if not ok:raise Stop(msg)

def run(*args,data=None):
    r=subprocess.run(args,capture_output=True,input=data,timeout=150)
    check(r.returncode==0,'FAILED_'+args[0].upper()+'_'+args[1].upper().replace('-','_'))
    return r.stdout

def git(*args):return run('git','--no-replace-objects',*args)
def docker(*args,data=None):return run('docker',*args,data=data)
def inspect(name):return json.loads(docker('inspect',name))[0]
def health(name):
    obj=inspect(name)
    check(obj['State']['Running'] and obj['State']['Health']['Status']=='healthy','HEALTH_CHECK_FAILED')
    return obj['Id'],obj['State']['StartedAt']

def layout():
    env={'__name__':'layout'}
    exec(git('cat-file','blob',LAYOUT),env)
    try:return env['main']()
    except ValueError as e:
        raise Stop(str(e) if re.fullmatch('[A-Z_]+',str(e)) else 'LAYOUT_REVIEW') from None

def archive(files):
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as tar:
        for name,raw in files.items():
            entry=tarfile.TarInfo(name)
            entry.size=len(raw)
            tar.addfile(entry,io.BytesIO(raw))
    return buf.getvalue()

def isolated(image,cmd,data=None):
    return docker('run','--rm','-i','--pull=never','--network=none','--read-only',
        '--cap-drop=ALL','--security-opt=no-new-privileges','--memory=384m','--cpus=1',
        '--pids-limit=90','--no-healthcheck','--user','1000:1000','--tmpfs',
        '/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777','--workdir=/tmp',
        '--entrypoint=/bin/sh',image,'-ec',cmd,data=data)

def verify(image,source,tests):
    for f,raw in source.items():
        check(isolated(image,'cat /app/'+f)==raw,'IMAGE_FILE_MISMATCH')
    out=isolated(image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node scripts/yemot-line-http.mjs
node scripts/mirkam-tests/yemot-line.test.js
""",archive(tests))
    check(b'ISOLATED_HTTP_LOGIN_ZERO_MENU_1_5_EXIT_OK' in out and
          b'member menu authenticates concurrent users' in out,'IMAGE_TEST_INCOMPLETE')

def build(base,source,tests):
    check(re.fullmatch('sha256:[a-f0-9]{64}',base),'INVALID_BASE')
    ref='mirkam-line:rollback-'+base[7:23]
    docker('tag',base,ref)
    files=dict(source,Dockerfile=('FROM '+ref+'\nCOPY src/mirkam/ /app/src/mirkam/\n').encode())
    image=docker('build','--network=none','--pull=false','-q','-',data=archive(files)).decode().strip()
    check(re.fullmatch('sha256:[a-f0-9]{64}',image),'BUILD_UNVERIFIED')
    old,new=map(inspect,[base,image])
    check(new['RootFS']['Layers'][:-1]==old['RootFS']['Layers'],'BASE_IMAGE_CHANGED')
    for key in ['Cmd','Entrypoint','User','Env','Healthcheck','WorkingDir','Volumes','ExposedPorts']:
        check(old['Config'].get(key)==new['Config'].get(key),'IMAGE_CONFIG_CHANGED')
    verify(image,source,tests)
    docker('tag',image,'mirkam-line:member-'+image[7:23])
    return image

def prepare(base):
    check(set(git('diff','--name-only',BASE,REV,'--','src').decode().splitlines())==set(FILES),'UNEXPECTED_DIFF')
    for f in FILES[:2]:
        check(isolated(base,'cat /app/'+f)==git('show',BASE+':'+f),'INSTALLED_SOURCE_DIFFERS')
    isolated(base,'test ! -e /app/src/mirkam/yemot-line.js')
    return build(base,*({f:git('show',REV+':'+f) for f in group} for group in [FILES,TESTS]))

def wait_healthy(cid):
    for _ in range(60):
        state=inspect(cid)['State']
        if not state['Running']:break
        if state['Health']['Status']=='healthy':return
        time.sleep(1)
    raise Stop('HEALTH_TIMEOUT')

def backup():
    root=Path(tempfile.mkdtemp(dir='/root',prefix='mirkam-before-menu-'))
    data=PRIVATE/'mirkam-data'
    check(not data.is_symlink() and not any(p.is_symlink() for p in data.rglob('*')),'STORAGE_REVIEW')
    shutil.copytree(data,root/'mirkam-data')
    for name in ('runtime.env','yemot.env'):
        if (PRIVATE/name).exists():shutil.copy2(PRIVATE/name,root/name)
    db=root/'mirkam-data/mirkam.sqlite'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        check(conn.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'BACKUP_FAILED')
    print('BACKUP_VERIFIED',root,flush=True)

def install(old,image,fax):
    import signal
    meta=inspect(old)
    config=meta['Config']
    host=meta['HostConfig']
    check(host['RestartPolicy']['Name']=='unless-stopped' and not host['Privileged']
          and not host.get('CapAdd') and not host.get('CapDrop') and not host.get('SecurityOpt')
          and not host.get('ReadonlyRootfs') and not host.get('ExtraHosts')
          and not host.get('Memory') and not host.get('NanoCpus'),'CUSTOM_HOST_REVIEW')
    env=dict(x.split('=',1) for x in config['Env'])
    check(not any(env.get(k) for k in ('YEMOT_MEMBER_MENU_ENABLED','YEMOT_LINE_TEST_ENABLED',
          'YEMOT_LINE_TEST_USER_ID','MIRKAM_ENTRY_PROMPT')),'MENU_SETTINGS_REVIEW')
    args=['--env-file',str(PRIVATE/'runtime.env')]
    if (PRIVATE/'yemot.env').is_file() and not any(x.startswith('YEMOT_BRIDGE_TOKEN=') for x in (PRIVATE/'runtime.env').read_text().splitlines()):
        args+=['--env-file',str(PRIVATE/'yemot.env')]
    suffix=secrets.token_hex(8)
    previous=APP+'-before-'+suffix
    new=docker('create','--name',APP+'-candidate-'+suffix,'--restart','unless-stopped',*args,
               '-v',str(PRIVATE/'mirkam-data')+':/data','-p','127.0.0.1:3000:3000',image).decode().strip()
    check(re.fullmatch('[a-f0-9]{64}',new),'INVALID_CANDIDATE')
    started=False
    try:
        candidate=inspect(new)
        check(sorted(config['Env'])==sorted(candidate['Config']['Env']) and
              all(config.get(k)==candidate['Config'].get(k) for k in
                  ('Cmd','Entrypoint','User','Healthcheck','WorkingDir','Labels','StopSignal'))
              and meta['Mounts']==candidate['Mounts'],'CONTAINER_DRIFT')
        check(layout()==(old,fax[0]) and health(FAX)==fax,'LAYOUT_DRIFT')
        # From this point finish or restore even if the SSH terminal disconnects.
        for sig in (signal.SIGHUP,signal.SIGINT,signal.SIGTERM):signal.signal(sig,signal.SIG_IGN)
        started=True
        docker('stop','-t','45',old)
        check(not inspect(old)['State']['Running'] and inspect(old)['State']['ExitCode']==0,'UNCLEAN_STOP')
        backup()
        docker('rename',old,previous)
        docker('rename',new,APP)
        docker('start',new)
        wait_healthy(new)
        docker('exec',new,'node','-e',"""(async()=>{
          const r=await fetch('http://127.0.0.1:3000/api/yemot/line',{method:'POST'});
          if(r.status!==503||!(r.headers.get('content-type')||'').startsWith('text/plain'))process.exit(1);
        })().catch(()=>process.exit(1))""")
        check(layout()==(new,fax[0]) and health(FAX)==fax,'POST_INSTALL_REVIEW')
    except BaseException:
        if not started:
            docker('rm',new)
            raise
        try:
            if inspect(new)['State']['Running']:docker('stop','-t','45',new)
            docker('rm',new)
            if inspect(old)['Name']!='/'+APP:docker('rename',old,APP)
            if not inspect(old)['State']['Running']:docker('start',old)
            wait_healthy(old)
            print('PREVIOUS_APP_HEALTHY',flush=True)
        except Exception:raise Stop('URGENT_RESTART_UNCONFIRMED') from None
        raise
    print('ADAPTER_INSTALLED_DISABLED_APP_FAX_HEALTHY_NO_ROUTING',previous)

def main():
    check(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line') and
          sys.argv[1:] in (['--prepare'],['--install-idle']),'WRONG_CONTEXT')
    with open('/run/lock/mirkam-release.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        old,fid=layout()
        fax=health(FAX)
        check(fax[0]==fid,'FAX_CHANGED')
        image=prepare(inspect(old)['Image'])
        check(layout()==(old,fid) and health(FAX)==fax,'LAYOUT_DRIFT')
        print('MEMBER_IMAGE_VERIFIED',flush=True)
        if sys.argv[1]=='--prepare':return
        check(sys.stdin.isatty(),'TTY_REQUIRED')
        if input('Brief app restart. Only when idle, type INSTALL: ')=='INSTALL':install(old,image,fax)
        else:print('NO_SERVICE_CHANGE')

if __name__=='__main__':
    try:main()
    except Stop as e:sys.exit(str(e))
    except Exception:sys.exit('RELEASE_INCOMPLETE_CHECK_STATUS')
