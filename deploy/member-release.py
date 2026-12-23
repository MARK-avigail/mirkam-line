"""Build from the installed image, test without real data. Installation requires explicit --install-idle."""
import stat,http.client,fcntl,io,json,os,re,secrets,shutil,sqlite3,subprocess,sys,tarfile,tempfile,time
from pathlib import Path
BASE='23b9c85e498577c9fd731c8de42e5897ad33a497'
REV='dc3583bec7383aa18ca54fcbad23bbc8de29b3c2'
LAYOUT='b9d26c09932133346c5cd2558f2cbce546692edf'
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

def member_config():
    meta=PRIVATE.lstat()
    check(stat.S_ISDIR(meta.st_mode) and meta.st_uid==os.geteuid() and
          not meta.st_mode&0o022,'PRIVATE_FOLDER_REVIEW')
    path=PRIVATE/'member.env'
    if not os.path.lexists(path):
        with tempfile.NamedTemporaryFile(dir=PRIVATE) as f:
            os.fchmod(f.fileno(),0o600)
            f.write(('YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN='+secrets.token_hex(32)+'\n').encode())
            f.flush()
            os.fsync(f.fileno())
            os.link(f.name,path)
    info=path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and not info.st_mode&0o077,
          'MEMBER_FILE_REVIEW')
    raw=path.read_bytes()
    check(re.fullmatch(rb'YEMOT_MEMBER_MENU_ENABLED=yes\nYEMOT_MEMBER_MENU_TOKEN=[a-f0-9]{64}\n',raw),
          'MEMBER_CONFIG_REVIEW')
    return raw.decode('ascii').splitlines()

def external_check(status):
    # Check TLS and the route without transmitting the secret or starting a session.
    conn=http.client.HTTPSConnection('mirkam-line.159-195-86-97.sslip.io',timeout=8)
    try:
        conn.request('POST','/api/yemot/line',b'ApiCallId=anonymous-check',
                     {'Content-Type':'application/x-www-form-urlencoded'})
        r=conn.getresponse()
        check(r.status==status and r.getheader('Content-Type','').startswith('text/plain') and
              r.read(1)==b'','HTTPS_GUARD_FAILED')
    finally:conn.close()

def verify_enabled(cid):
    # An authenticated hangup for a random nonexistent call is a no-op.
    docker('exec',cid,'node','-e',"""(async()=>{
      const url='http://127.0.0.1:3000/api/yemot/line';
      const key=process.env.YEMOT_MEMBER_MENU_TOKEN;
      for(const [BridgeToken,status] of [['invalid',403],[key,200]]){
        const body=new URLSearchParams({ApiCallId:require('crypto').randomUUID(),BridgeToken,hangup:'yes'});
        const r=await fetch(url,{method:'POST',body,redirect:'error'});
        if(r.status!==status || !r.headers.get('content-type')?.startsWith('text/plain') || await r.text())process.exit(1);
      }
    })().catch(()=>process.exit(1))""")
    external_check(403)
    print('MEMBER_AUTH_OK_HTTPS_DENIES_ANONYMOUS',flush=True)

def ai_env(raw,key):
    check(re.fullmatch(r'sk-[a-zA-Z0-9_.=-]{16,512}',key),'KEY_FORMAT')
    updated,count=re.subn(rb'(?m)^OPENAI_API_KEY=[^\r\n]*',b'OPENAI_API_KEY='+key.encode(),raw)
    check(count==1 and raw!=updated,'KEY_DUPLICATE_MISSING_OR_UNCHANGED')
    return updated

def verify_ai(cid,key):
    # Only the pipe carries the candidate secret. No prompt, recording or generation.
    scope={'__name__':'probe'}
    exec(git('cat-file','blob','d77e7b798d6690f07ea10b110dc485109d408c11'),scope)
    js="process.env.OPENAI_API_KEY=require('fs').readFileSync(0,'utf8');\n"+scope['NODE']
    result=docker('exec','-i',cid,'node','-e',js,data=key.encode())
    print(scope['report'](result),flush=True)
    check(all(status in (400,422) and reason=='INPUT_VALIDATION'
              for status,reason,_ in json.loads(result)),'AI_ACCESS_UNCONFIRMED')

def update_ai(old,fax):
    import getpass,warnings
    check(sys.stdin.isatty() and sys.stdout.isatty(),'TTY_REQUIRED')
    path=PRIVATE/'runtime.env'
    st=path.lstat()
    check(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077,'PRIVATE_FILE_REQUIRED')
    raw=path.read_bytes()
    with warnings.catch_warnings():
        warnings.simplefilter('error',getpass.GetPassWarning)
        key=getpass.getpass('OpenAI project key (hidden): ')
    updated=ai_env(raw,key)
    verify_ai(old,key)
    if input('Brief app restart. Only when idle, type APPLY: ')!='APPLY':
        print('NO_SERVICE_CHANGE')
        return
    check(path.read_bytes()==raw and layout()==(old,fax[0]),'SETTINGS_CHANGED')
    with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
        staged=Path(tmp)/'runtime.env'
        with os.fdopen(os.open(staged,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as f:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
        install(old,inspect(old)['Image'],fax,True,True,(staged,key))
    print('AI_KEY_UPDATED_NO_GENERATION')

def install(old,image,fax,enable=False,upgrade=False,rotation=None):
    import signal
    meta=inspect(old)
    config=meta['Config']
    host=meta['HostConfig']
    check(host['RestartPolicy']['Name']=='unless-stopped' and not host['Privileged']
          and not host.get('CapAdd') and not host.get('CapDrop') and not host.get('SecurityOpt')
          and not host.get('ReadonlyRootfs') and not host.get('ExtraHosts')
          and not host.get('Memory') and not host.get('NanoCpus'),'CUSTOM_HOST_REVIEW')
    env=dict(x.split('=',1) for x in config['Env'])
    check(not any(env.get(k) for k in ('YEMOT_LINE_TEST_ENABLED',
          'YEMOT_LINE_TEST_USER_ID','MIRKAM_ENTRY_PROMPT')),'MENU_SETTINGS_REVIEW')
    runtime=PRIVATE/'runtime.env'
    expected=config['Env'][:]
    if rotation:
        staged,key=rotation
        if isinstance(key,dict):
            expected=pilot_env(expected,key)
            check(upgrade and enable,'PILOT_CONTEXT')
        else:
            check(upgrade and enable and meta['Image']==image,'ROTATION_CONTEXT')
            check(sum(row.startswith('OPENAI_API_KEY=') for row in expected)==1,'KEY_SETTING_REVIEW')
            expected=['OPENAI_API_KEY='+key if row.startswith('OPENAI_API_KEY=') else row for row in expected]
        restore=staged.with_name('original.env')
        os.link(runtime,restore)
    args=['--env-file',str(staged if rotation else runtime)]
    if (PRIVATE/'yemot.env').is_file() and not any(x.startswith('YEMOT_BRIDGE_TOKEN=') for x in (PRIVATE/'runtime.env').read_text().splitlines()):
        args+=['--env-file',str(PRIVATE/'yemot.env')]
    additions=[]
    if upgrade:
        check(enable and (PRIVATE/'member.env').is_file() and
              all(entry in config['Env'] for entry in member_config()),'MEMBER_CONFIG_CHANGED')
        args+=['--env-file',str(PRIVATE/'member.env')]
    elif enable:
        check(meta['Image']==image and not any(k.startswith('YEMOT_MEMBER_MENU_') for k in env),
              'MEMBER_SETTINGS_CONFLICT')
        additions=member_config()
        check(additions[1].split('=',1)[1] not in env.values(),'MEMBER_SECRET_CONFLICT')
        args+=['--env-file',str(PRIVATE/'member.env')]
    else:
        check(not env.get('YEMOT_MEMBER_MENU_ENABLED'),'MENU_ALREADY_ACTIVE')
    suffix=secrets.token_hex(8)
    previous=APP+'-before-'+suffix
    new=docker('create','--name',APP+'-candidate-'+suffix,'--restart','unless-stopped',*args,
               '-v',str(PRIVATE/'mirkam-data')+':/data','-p','127.0.0.1:3000:3000',image).decode().strip()
    check(re.fullmatch('[a-f0-9]{64}',new),'INVALID_CANDIDATE')
    started=False
    try:
        candidate=inspect(new)
        check(sorted(expected+additions)==sorted(candidate['Config']['Env']) and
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
        if enable:verify_enabled(new)
        else:
            docker('exec',new,'node','-e',"""(async()=>{
              const r=await fetch('http://127.0.0.1:3000/api/yemot/line',{method:'POST'});
              if(r.status!==503||!(r.headers.get('content-type')||'').startsWith('text/plain'))process.exit(1);
            })().catch(()=>process.exit(1))""")
        if rotation:
            check(runtime.samefile(restore),'RUNTIME_CHANGED')
            os.replace(staged,runtime)
        check(layout()==(new,fax[0]) and health(FAX)==fax,'POST_INSTALL_REVIEW')
    except BaseException:
        if not started:
            docker('rm',new)
            raise
        try:
            if rotation and not staged.exists():os.replace(restore,runtime)
            if inspect(new)['State']['Running']:docker('stop','-t','45',new)
            docker('rm',new)
            if inspect(old)['Name']!='/'+APP:docker('rename',old,APP)
            if not inspect(old)['State']['Running']:docker('start',old)
            wait_healthy(old)
            print('PREVIOUS_APP_HEALTHY',flush=True)
        except Exception:raise Stop('URGENT_RESTART_UNCONFIRMED') from None
        raise
    print('MEMBER_MENU_ENABLED_APP_FAX_HEALTHY_NO_ROUTING' if enable else
          'ADAPTER_INSTALLED_DISABLED_APP_FAX_HEALTHY_NO_ROUTING',previous)

PILOT_FIELDS={'YEMOT_MEMBER_WORKFLOWS','YEMOT_LINE_AUDIO_TOKEN','YEMOT_LINE_AUDIO_DIR','YEMOT_AUDIO_PILOT_CODE'}

PILOT_ALL=PILOT_FIELDS|{'YEMOT_PILOT_FAMILY_MAIL'}

def pilot_env(env,settings):
    existing={k:v for k,v in (line.split('=',1) for line in env)}
    check(not existing.get('YEMOT_MEMBER_DELIVERY'),'DELIVERY_CONFLICT')
    if not settings:
        check(PILOT_FIELDS<=existing.keys() and existing['YEMOT_LINE_AUDIO_DIR']=='/98','NO_PILOT')
        return [row for row in env if row.split('=',1)[0] not in PILOT_ALL]
    if settings=={'YEMOT_PILOT_FAMILY_MAIL':'yes'}:
        check('YEMOT_PILOT_FAMILY_MAIL' not in existing and existing.get('YEMOT_MEMBER_WORKFLOWS')=='yes'
              and existing.get('YEMOT_LINE_AUDIO_DIR')=='/98' and existing.get('YEMOT_LINE_AUDIO_TOKEN')
              and re.fullmatch('[0-9]{6}',existing.get('YEMOT_AUDIO_PILOT_CODE','')),'PILOT_REQUIRED')
        return env+['YEMOT_PILOT_FAMILY_MAIL=yes']
    check(not PILOT_ALL.intersection(existing) and settings.keys()==PILOT_FIELDS,'PILOT_CONFLICT')
    token=settings['YEMOT_LINE_AUDIO_TOKEN']
    check(settings['YEMOT_LINE_AUDIO_DIR']=='/98' and settings['YEMOT_MEMBER_WORKFLOWS']=='yes'
          and re.fullmatch('[0-9]{6}',settings['YEMOT_AUDIO_PILOT_CODE']),'PILOT_SETTINGS_INVALID')
    check(token,'KEY_EMPTY')
    check(len(token)>=25,'KEY_TOO_SHORT')
    check(len(token)<=512,'KEY_TOO_LONG')
    check(re.fullmatch('[a-zA-Z0-9_.=-]+',token),'KEY_INVALID_CHARACTERS')
    check(token not in existing.values(),'KEY_ALREADY_IN_APP')
    return env+[k+'='+v for k,v in settings.items()]

def read_pilot_settings(env,admin,ask):
    # Strip phone clipboard padding and directional marks only at the edges.
    padding=' \t\r\n\u00a0\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff'
    for _ in range(3):
        code=ask('Test user code (6 digits, not PIN): ').strip(padding)
        if re.fullmatch('[0-9]{6}',code):break
        print('CODE_FORMAT_RETRY',flush=True)
    else:raise Stop('NO_SERVICE_CHANGE')
    for _ in range(3):
        token=ask('Restricted Yemot key (hidden): ').strip(padding)
        settings=dict(YEMOT_LINE_AUDIO_TOKEN=token,YEMOT_LINE_AUDIO_DIR='/98',
                      YEMOT_AUDIO_PILOT_CODE=code,YEMOT_MEMBER_WORKFLOWS='yes')
        try:
            check(token!=admin,'USE_SEPARATE_KEY')
            pilot_env(env,settings)
            return settings
        except Stop as error:
            if not str(error).startswith(('KEY_','USE_SEPARATE_KEY')):raise
            print(str(error)+' - paste only the dedicated key',flush=True)
    raise Stop('NO_SERVICE_CHANGE')

def audio_pilot(old,fax,disable):
    import getpass,warnings
    check(sys.stdin.isatty() and sys.stdout.isatty(),'TTY_REQUIRED')
    warnings.simplefilter('error',getpass.GetPassWarning)
    path=PRIVATE/'runtime.env'
    st=path.lstat()
    check(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077,'PRIVATE_FILE_REQUIRED')
    raw=path.read_bytes()
    app=inspect(old)
    base=app['Image']
    env=app['Config']['Env']
    image=base
    settings={}
    if not disable:
        verify_enabled(old)
        helper={'__name__':'pilot'}
        exec(git('cat-file','blob','d8536d2bf71c3df242535d25aae0a2403cfadc86'),helper)
        load=helper['load']
        system=helper['SYSTEM']
        admin=load(helper['PROBE'])['saved'](PRIVATE,system)
        provider=load(helper['READ'])
        query=provider['query']
        probe=load('838e87ea792f8aa0d36716933348264fa34298ea')['probe']
        def vacant():
            check(query('GetSession',admin).get('username')==system,'SYSTEM_MISMATCH')
            check(helper['available'](query('GetIVR2Dir',admin,'/'))=='98','PATH_98_REVIEW')
        vacant()
        src=FILES[-1]
        installed=isolated(base,'cat /app/'+src)
        target=git('cat-file','blob','50d21f16cae343b7243b311c7c55180586bac705')
        check(installed in (target,git('cat-file','blob','22a22fdd6d655efb11f51653786948e0d371ea3c')),'ADAPTER_CHANGED')
        tests={p:git('show','f6b745d49df8f5168489a046050e11f6c3d2bfea:'+p) for p in TESTS}
        if installed!=target:image=build(base,{src:target},tests)
        else:verify(base,{src:target},tests)
        print('PILOT_ISOLATED_TESTS_OK')
        settings=read_pilot_settings(env,admin,getpass.getpass)
        token=settings['YEMOT_LINE_AUDIO_TOKEN']
        try:match=query('GetSession',token).get('username')==system
        except Exception:match=False
        check(match,'PILOT_SESSION_UNVERIFIED')
        result=probe(provider,token,True)
        print('PILOT_DOWNLOAD',result,flush=True)
        check(result=='HTTP_200 ROOT_READ_OK','PILOT_DOWNLOAD_UNCONFIRMED_NO_CHANGE')
    pilot_env(env,settings)
    if disable:
        updated=b''.join(line for line in raw.splitlines(True) if line.partition(b'=')[0].decode() not in PILOT_ALL)
    else:
        updated=raw+(b'' if raw.endswith(b'\n') else b'\n')+''.join(k+'='+v+'\n' for k,v in settings.items()).encode()
    confirm='OFF' if disable else 'PILOT'
    if input('Brief app restart when idle. Type '+confirm+': ')!=confirm:
        print('NO_SERVICE_CHANGE')
        return
    if not disable:vacant()
    check(path.read_bytes()==raw and layout()==(old,fax[0]),'SETTINGS_CHANGED')
    with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
        staged=Path(tmp)/'runtime.env'
        with os.fdopen(os.open(staged,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as f:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
        install(old,image,fax,True,True,(staged,settings))
    print('PILOT_OFF' if disable else 'TEST_CHAT_ONLY_READY_AUDIO_UNVERIFIED')

def main():
    check(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line') and
          sys.argv[1:] in (['--prepare'],['--install-idle'],['--enable-idle'],['--update-input'],['--update-family'],['--update-ai'],['--pilot'],['--pilot-off']),'WRONG_CONTEXT')
    with open('/run/lock/mirkam-release.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        old,fid=layout()
        fax=health(FAX)
        check(fax[0]==fid,'FAX_CHANGED')
        if sys.argv[1] in ('--pilot','--pilot-off'):
            return audio_pilot(old,fax,sys.argv[1]=='--pilot-off')
        if sys.argv[1]=='--update-ai':
            verify_enabled(old)
            return update_ai(old,fax)
        if sys.argv[1] in ('--update-input','--update-family'):
            family=sys.argv[1]=='--update-family'
            check(sys.stdin.isatty(),'TTY_REQUIRED')
            verify_enabled(old)
            base=inspect(old)['Image']
            source={f:git('show',REV+':'+f) for f in FILES}
            tests={f:git('show',REV+':'+f) for f in TESTS}
            target=git('cat-file','blob','d5946fe0ecbfc269fa2380497a7a0219b9251f2e')
            tests[TESTS[-1]]=git('cat-file','blob','885df728d7b47b1878631820174cd50b2c5e62fe')
            if family:
                source[FILES[-1]]=target
                target=git('cat-file','blob','4b4d5c8da3c5b2484627a87003d1ca05292ca68c')
                tests[TESTS[-1]]=git('cat-file','blob','e9f4a0aa27f146f00a9210865582f8659833cc6d')
            current=isolated(base,'cat /app/'+FILES[-1])
            if current==target:
                print('FAMILY_UPDATE_ALREADY_INSTALLED' if family else 'INPUT_UPDATE_ALREADY_INSTALLED')
                return
            for f in FILES:
                check(isolated(base,'cat /app/'+f)==source[f],'INSTALLED_SOURCE_DIFFERS')
            source[FILES[-1]]=target
            image=build(base,source,tests)
            check(layout()==(old,fid) and health(FAX)==fax,'LAYOUT_DRIFT')
            confirmation='FAMILY' if family else 'UPDATE'
            if family:print('Enables reading replies and approved names via Yemot for authenticated members.')
            if input('Brief app restart. Only when idle, type '+confirmation+': ')!=confirmation:
                print('NO_SERVICE_CHANGE')
                return
            install(old,image,fax,enable=True,upgrade=True)
            print('FAMILY_UPDATE_INSTALLED' if family else 'INPUT_UPDATE_INSTALLED')
            return
        if sys.argv[1]=='--enable-idle':
            image=inspect(old)['Image']
            verify(image,*({f:git('show',REV+':'+f) for f in group} for group in (FILES,TESTS)))
            external_check(503)
            check(sys.stdin.isatty(),'TTY_REQUIRED')
            print('INSTALLED_IMAGE_VERIFIED_HTTPS_DISABLED',flush=True)
            if input('Brief app restart. Only when idle, type ENABLE: ')=='ENABLE':
                install(old,image,fax,enable=True)
            else:print('NO_SERVICE_CHANGE')
            return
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
