"""Fixed-destination handoff. Only for the currently scoped recurring route.
No phone or credentials in the source, image or terminal output.
"""
import hashlib,json,os,re,subprocess,sys
from pathlib import Path
def load(sha):
    d={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL),d)
    return d
class Stop(Exception):pass
def require(ok,code):
    if not ok:raise Stop(code)
def route(src,folder):
    require(re.fullmatch('[1-9][0-9]{7}',folder),'BAD_FOLDER')
    s=src.decode()
    start=s.index('              const capture=s.recordingRequested')
    end=s.index("              close(s,'transferRequested');",start)
    s=s[:start]+"""              if(!s.recordingRequested||!scopedRecording()){close(s);return stop;}
              const response=store.atomic(()=>{
                requestDirect(store,s.uid,directory.revision);
                store.audit('line','phonebook.nitoviya_requested',s.uid);
                return 'go_to_folder=/FOLDER';
              });
""".replace('FOLDER',folder)+s[end:]
    s=s.replace('scopedRecording','scopedRoute').replace('s.recordingRequested','s.fixedRoute').replace('KEY3_CAPTURE_SCOPE','KEY3_FIXED_SCOPE')
    require('phonebook.recording_requested' not in s and s.count('go_to_folder=/'+folder)==1,'PATCH_REVIEW')
    return s.encode()
def tests(raw,folder):
    s=raw.decode()
    a=s.index("for(const scenario of ['ok','cancel','reassign','expired','legacy','other-key'])")
    z=s.index('\n});',a)+4
    part=s[a:z].replace("'routing=0500000000'","'go_to_folder=/"+folder+"'")
    part=part.replace('assert.doesNotMatch(await call(),/routing=/);',"""assert.doesNotMatch(await call(),/routing=|go_to_folder=\\//);
   assert.equal(f.store.list('audit').filter(x=>x.event==='phonebook.nitoviya_requested').length,1);
   assert.equal(f.store.list('audit').filter(x=>x.event==='phonebook.recording_requested').length,0);""")
    part=part.replace('/routing=|050000000/','/routing=|050000000|go_to_folder=\\//')
    return (s[:a]+part+s[z:]).encode()
def request(lib,key,cmd,path,settings=None):
    require(re.fullmatch('/[1-9][0-9]{7}',path),'BAD_PATH')
    data={'path':'ivr2:'+path}
    if cmd=='UpdateExtension':
        require(set(settings)=={'type','nitoviya_dial_to'} and settings['type'] in ('nitoviya','hangup') and re.fullmatch('05[0-9]{8}',settings['nitoviya_dial_to']),'FIXED_ONLY')
        data.update(settings)
    else:require(cmd=='GetIVR2Dir' and not settings,'READ_ONLY')
    conn=lib['ProviderConnection']('www.call2all.co.il',443,timeout=12)
    try:
        conn.request('POST','/ym/api/'+cmd,json.dumps(data).encode(),{'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        r=conn.getresponse()
        require(r.status==200,'PROVIDER_HTTP_'+str(r.status))
        obj=json.loads(r.read(2000000))
        require(obj.get('responseStatus')=='OK','PROVIDER_'+cmd.upper()+'_REJECTED')
        return obj
    finally:conn.close()
def present(root,folder):
    require(root.get('thisPath') in ('/','ivr2:','ivr2:/') and root['extIni'].get('type')=='api' and isinstance(root['dirs'],list),'ROOT_REVIEW')
    names=set()
    for entry in root['dirs']:
        require(isinstance(entry.get('name'),str) and entry['name'].strip(),'INVALID_LIST')
        for val in [entry['name'],entry.get('what','')]:
            n=val.strip().removeprefix('ivr2:').strip('/')
            require('/' not in n,'INVALID_LIST')
            names.add(n)
    return folder in names
def read_ini(lib,key,path):
    require(re.fullmatch('/[1-9][0-9]{7}',path),'BAD_PATH')
    conn=lib['ProviderConnection']('www.call2all.co.il',443,timeout=12)
    try:
        conn.request('POST','/ym/api/DownloadFile',json.dumps({'path':'ivr2:'+path+'/ext.ini'}).encode(),
                     {'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        res=conn.getresponse()
        raw=res.read(65537)
        require(res.status==200 and 0<len(raw)<=65536 and b'\0' not in raw,'INI_UNAVAILABLE')
        fields={}
        for line in raw.decode('utf-8-sig').splitlines():
            line=line.strip()
            if not line or line.startswith(';'):continue
            k,sep,v=line.partition('=')
            k=k.strip()
            require(sep and k not in fields and re.fullmatch('[a-zA-Z0-9_]+',k),'INI_AMBIGUOUS')
            fields[k]=v.strip()
        return fields
    finally:conn.close()
def inspect_fields(fields,phone):
    require(isinstance(fields,dict),'SETTINGS_UNREADABLE')
    kind=fields.get('type')
    dest=fields.get('nitoviya_dial_to')
    extra=set(fields)-{'type','nitoviya_dial_to','title'}
    desc='TYPE_'+(kind.upper() if kind in ('hangup','nitoviya') else ('OTHER' if kind else 'MISSING'))
    desc+=' TARGET_'+('MATCH' if dest==phone else 'MISSING' if dest is None else 'DIFFERENT')
    desc+=' EXTRA_'+str(len(extra))+' TITLE_'+('YES' if 'title' in fields else 'NO')
    return desc
def classify(lib,key,path,fields,phone):
    diag=inspect_fields(fields,phone)
    for k in ('type','nitoviya_dial_to'):
        if k in fields and (fields[k] not in ('hangup','nitoviya') if k=='type' else fields[k]!=phone):
            raise Stop('STOP_'+diag)
    expected={'type','nitoviya_dial_to'}
    if not expected.issubset(fields) or set(fields)-expected-{'title'}:
        try:raw=read_ini(lib,key,path)
        except Exception:raise Stop('NO_INI_CONFIRMATION_'+diag) from None
        info=inspect_fields(raw,phone)
        require(raw.get('type') in ('hangup','nitoviya') and raw.get('nitoviya_dial_to')==phone
                and not set(raw)-expected-{'title'},'STOP_INI_'+info)
        require(not any(k.strip().lower() in expected and k not in expected for k in fields),'AMBIGUOUS_KEYS')
        require(all(k in ('type','nitoviya_dial_to','title','path','name','ext','extension','size','lastModified','what') for k in fields),
                'STOP_METADATA_'+diag)
        return raw['type']
    return fields['type']
def extension(lib,key,folder,phone):
    path='/'+folder
    def root():return lib['query']('GetIVR2Dir',key,'/')
    first=root()
    initial=first['extIni']
    require(initial.get('type')=='api' and initial.get('api_link','').endswith('/api/yemot/line') and initial.get('api_url_post')=='yes','ROOT_REVIEW')
    def state():
        data=root()
        require(initial==data['extIni'],'ROOT_CHANGED')
        require(present(data,folder),'NO_EXISTING_EXTENSION')
        obj=request(lib,key,'GetIVR2Dir',path)
        require(obj.get('thisPath') in (path,'ivr2:'+path,'ivr2:'+folder) and not obj.get('dirs'),'FOLDER_REVIEW')
        return classify(lib,key,path,obj.get('extIni'),phone)
    def switch(old,new):
        require(state()==old and (old,new) in [('hangup','nitoviya'),('nitoviya','hangup')],'PROVIDER_STATE_CHANGED')
        request(lib,key,'UpdateExtension',path,{'type':new,'nitoviya_dial_to':phone})
        require(state()==new,'WRITE_NOT_VERIFIED')
    return state,switch
def run(m,q,undo):
    old,fid=m['layout']();fax=m['health'](m['FAX'])
    docker=m['docker'];base=m['inspect'](old)['Image']
    require(re.fullmatch('sha256:[a-f0-9]{64}',base),'IMAGE_UNKNOWN')
    prev=load('80a17947b0cd51ba6615298376f5adebbae5e937')
    journal=load('23f31b65552973515556b074396551fe5f1bb835')
    app=prev['APP'];suite=prev['SUITE'];blob=prev['blob']
    def live(p):return docker('exec',old,'cat','/app/'+p)
    src=live(app)
    match=re.search(rb"digest\('hex'\)===\x27([a-f0-9]{64})\x27;",src)
    require(match and live(prev['BOOK'])==blob(prev['BLOBS'][prev['BOOK']]),'REVIEW_BASE')
    scope=match[1].decode()
    def updated(p):
        sha,ops=journal['changes'][p]
        return journal['revised'](blob(sha),ops)
    original=prev['patch'](updated(app),scope)
    folder=str(10000000+int(hashlib.sha256(('nitoviya-v1:'+scope).encode()).hexdigest(),16)%90000000)
    new=route(original,folder)
    require(src in (original,new),'UNEXPECTED_VERSION')
    target=original if undo else new
    probe=prev['probe'].split('const eligible=[];')[0]+"""
const results=[];
for(const r of db.prepare("SELECT payload FROM records WHERE kind='vip-phonebook'").all()){
 const b=decode(r),u=store.get('user',b.id),n=b.entries.find(x=>x.digit==='3')?.phone;
 if(createHash('sha256').update(JSON.stringify([b.id,n])).digest('hex')!=='SCOPE')continue;
 if(process.argv[1]==='check'&&(!u?.active||!b.recurring||!(u.membership==='free'||u.paidUntil>Date.now()||u.trialUntil>Date.now())||
   !phoneMenu({store,membership:()=>({status:'active'})},b.id)?.items.some(x=>x.direct&&x.digit==='3')))continue;
 results.push(n);
}
db.close();console.log(results.length===1?results[0]:'UNCONFIRMED');
""".replace('SCOPE',scope)
    def idle():
        require(m['layout']()==(old,fid) and fax[0]==fid and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old and live(app)==src,'HEALTH_CHANGED')
        n=docker('exec','-w','/app',old,'node','--input-type=module','-e',probe,'restore' if undo else 'check').decode().strip()
        require(re.fullmatch('05[0-9]{8}',n),'BUSY_OR_GRANT_CHANGED')
        return n
    phone=idle()
    b=load('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    lib=load(b['READ'])
    key=load('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](Path('/opt/mirkam-private'),b['SYSTEM'])
    require(lib['query']('GetSession',key).get('username')==b['SYSTEM'],'WRONG_SYSTEM')
    state,switch=extension(lib,key,folder,phone)
    initial=state()
    if src==target and initial==('hangup' if undo else 'nitoviya'):return print('ALREADY_VERIFIED')
    print('EXISTING_TARGET_VERIFIED',initial.upper(),flush=True)
    m['verify_enabled'](old)
    ref='mirkam-line:rollback-'+base[7:23];docker('tag',base,ref)
    files={app:target,'Dockerfile':('FROM '+ref+'\nCOPY '+app+' /app/'+app+'\n').encode()}
    image=docker('build','--network=none','--pull=false','-q','-',data=m['archive'](files)).decode().strip()
    require(re.fullmatch('sha256:[a-f0-9]{64}',image) and m['isolated'](image,'cat /app/'+app)==target,'IMAGE_CHECK')
    fixture=target.replace(("==='"+scope+"'").encode(),b"===createHash('sha256').update(JSON.stringify([s.uid,'0500000000'])).digest('hex')")
    parser='scripts/mail/read-family-inbox.py'
    testfiles={app:fixture,suite:tests(updated(suite),folder) if not undo else updated(suite),parser:blob(prev['BLOBS'][parser])}
    pattern='line activity counts|phonebook 6'+('' if undo else '|direct key 3')
    result=m['isolated'](image,"""unset NODE_ENV
cp -R /app/src ./src
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --test-name-pattern='"""+pattern+"""' scripts/mirkam-tests/yemot-line.test.js
""",m['archive'](testfiles))
    require(b'journal events privately across restarts' in result and (undo or b'direct key 3 owner-authorized calls ok' in result),'TEST_REVIEW')
    print('OFFLINE_TESTS_OK',flush=True)
    word='UNDO' if undo else 'LIVE'
    msg='Restore previous chargeable routing and recording request' if undo else 'Fixed Nitoviya, ads, no recording request, live tariff unverified'
    if q['confirm'](msg+'. Brief restart only when idle. Type '+word+' or Enter to skip: ')!=word:return print('NO_CHANGE')
    require(idle()==phone and state()==initial,'RECHECK')
    try:
        if not undo:
            if initial!='nitoviya':switch('hangup','nitoviya')
            require(state()=='nitoviya','CHECK_EXTENSION')
            print('FIXED_EXTENSION_VERIFIED',flush=True)
        if src!=target:
            require(idle()==phone,'ROUTE_CHANGED')
            m['install'](old,image,fax,enable=True,upgrade=True)
    except Exception:
        if not undo and src==original and initial!='nitoviya':
            try:
                if state()=='nitoviya' and m['health'](m['APP'])[0]==old and live(app)==original:
                    switch('nitoviya','hangup')
                    print('NEW_EXTENSION_DISABLED',flush=True)
            except Exception:print('EXTENSION_REVIEW_NEEDED',flush=True)
        raise
    if undo and state()=='nitoviya':switch('nitoviya','hangup')
    require(docker('exec',m['health'](m['APP'])[0],'cat','/app/'+app)==target and state() in (('hangup',) if undo else ('nitoviya',)),'POSTCHECK')
    print('ORIGINAL_RESTORED' if undo else 'NITOVIYA_INSTALLED_CALL_UNVERIFIED')
if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty() or sys.argv[1:] not in (['install'],['undo']):sys.exit('WRONG_CONTEXT')
    try:
        m=load('cf0f2116fcbc78ba23cb84060e5915029247f521')
        q=load('3b8faa483a6c21730cace16f0f55282e271b49dc')
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            run(m,q,sys.argv[1]=='undo')
    except Exception as e:
        sys.exit(str(e) if isinstance(e,Stop) or ('m' in globals() and isinstance(e,m['Stop'])) else 'CHECK_'+type(e).__name__)
