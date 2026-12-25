# Direct routing opt-in for a single pre-consented account and destination.
import os,sys,re,json,subprocess
from pathlib import Path
APP='src/mirkam/yemot-line.js'
BOOK='src/mirkam/phonebook.js'
SUITE='scripts/mirkam-tests/yemot-line.test.js'
BLOBS={APP:'278a7e7c6030829b6ace2c408644c13f07caa134',BOOK:'75857fd41eb81b8918ca8fdaeb7971f1a371e2e6',SUITE:'14a76fea98e008793f9fae4f0b1e8e93b610e077','scripts/mail/read-family-inbox.py':'defafa019884c6e17fb24a1330c494858ed8ca8e','scripts/yemot-line-http.mjs':'6378d83717ba9e33c293afd5059fc6365746bad8'}
def patch(source,scope):
    if not re.fullmatch('[0-9a-f]{64}',scope):raise ValueError('scope')
    s=source.decode()
    needle='        if(s.mode!==\'phonebook\'&&directory){'
    insert="""        // KEY3_CAPTURE_SCOPE
        const scopedRecording=()=> {
          if(!directory?.items.some(item=>item.direct&&item.digit==='3'))return false;
          const b=store.get('vip-phonebook',s.uid);
          const number=b?.entries.find(e=>e.digit==='3')?.phone;
          return createHash('sha256').update(JSON.stringify([s.uid,number])).digest('hex')==='SCOPE_HASH';
        };
""".replace('SCOPE_HASH',scope)
    assert s.count(needle)==1
    s=s.replace(needle,insert+needle)
    s=s.replace("          s.directory=directory;","          s.directory=directory;s.recordingRequested=scopedRecording();")
    old="              const response=requestDirect(store,s.uid,directory.revision);"
    assert s.count(old)==1
    s=s.replace(old,"""              const capture=s.recordingRequested===true&&scopedRecording();
              const response=store.atomic(()=>{
                const dial=requestDirect(store,s.uid,directory.revision);
                if(!capture)return dial;
                store.audit('line','phonebook.recording_requested',s.uid);
                return dial+',,,,,,yes';
              });""")
    if s.count("return dial+',,,,,,yes';")!=1:raise ValueError('patch mismatch')
    if [l for l in source.decode().splitlines() if 'return ask(' in l]!=[l for l in s.splitlines() if 'return ask(' in l]:raise ValueError('prompt change')
    return s.encode()
def tests(raw,scope):
    s=raw.decode()
    start=s.index("for(const scenario of ['ok','cancel','reassign','expired','legacy','other-key'])")
    end=s.index('\n});',start)+4
    sample=s[start:end].replace('direct key 3 owner-authorized','recording key 3 owner-authorized')
    sample=sample.replace("'routing=0500000000'","'routing=0500000000,,,,,,yes'")
    # Use a fixture-only copy for consenting account tests. Never alter the production scope.
    sample=sample.replace("const {press,call,activity}=await memberFlow(t,f);","""const {press,call,activity}=await recordingFlow(t,f);""").replace('await memberFlow(t,f,false','await recordingFlow(t,f,false')
    a=s.index('async function memberFlow(')
    flow=s[a:s.index('\n}',a)+2].replace('memberFlow(','recordingFlow(').replace('const line=createYemotLine','const line=recordedLine')
    return (s+"\nimport {createYemotLine as recordedLine} from '../../src/mirkam/record-fixture.js';\n"+flow+'\n'+sample+'\n').encode()
def blob(sha):
    return subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL)
def helper(sha):
    d={'__name__':'helper'}
    exec(blob(sha),d)
    return d
probe="""import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {Store} from './src/mirkam/store.js';
import {phoneMenu} from './src/mirkam/phonebook.js';
import {join} from 'node:path';
const e=process.env;
const r=await fetch('http://127.0.0.1:3000/api/admin/line-activity',{headers:{authorization:'Bearer '+e.MIRKAM_ADMIN_TOKEN},redirect:'error',signal:AbortSignal.timeout(3500)});
if(!r.ok|| (await r.json()).activity?.active!==0){console.log('BUSY_OR_UNVERIFIED');process.exit(0)}
if(process.argv[1]==='undo'){console.log('IDLE');process.exit(0)}
const key=Buffer.from(e.DATA_ENCRYPTION_KEY||'','base64');
const db=new DatabaseSync(join(e.MIRKAM_DATA_DIR||'./mirkam-data','mirkam.sqlite'),{readOnly:true});
db.exec('PRAGMA query_only=ON; BEGIN');
const decode=r=>r&&Store.prototype.decode.call({key},r.payload);
const store={get:(k,id)=>decode(db.prepare('SELECT payload FROM records WHERE kind=? AND id=?').get(k,id))};
const eligible=[];
for(const row of db.prepare("SELECT payload FROM records WHERE kind='vip-phonebook'").all()){
 const b=decode(row),u=store.get('user',b.id);
 if(!u?.active||!(u.membership==='free'||u.paidUntil>Date.now()||u.trialUntil>Date.now()))continue;
 const menu=phoneMenu({store,membership:()=>({status:'active'})},b.id);
 if(menu?.items.some(x=>x.direct&&x.digit==='3')){
  eligible.push(createHash('sha256').update(JSON.stringify([b.id,b.entries.find(i=>i.digit==='3').phone])).digest('hex'));
 }
}
db.close();console.log(eligible.length===1?eligible[0]:'NO_UNIQUE_ACTIVE_DIRECT_ROUTE');"""
def run(m,q,undo):
    check=m['check'];docker=m['docker']
    old,fid=m['layout']();fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    base=m['inspect'](old)['Image']
    def live(path):return docker('exec',old,'cat','/app/'+path)
    origin=blob(BLOBS[APP]);prior=live(APP)
    check(live(BOOK)==blob(BLOBS[BOOK]),'PHONEBOOK_VERSION_MISMATCH')
    match=re.search(rb"digest\('hex'\)===\x27([a-f0-9]{64})\x27;",prior)
    if prior!=origin:
        check(match and patch(origin,match[1].decode())==prior,'APP_VERSION_MISMATCH')
        if not undo:
            print('REQUEST_ALREADY_INSTALLED_NO_CHANGE')
            return
    elif undo:return print('ORIGINAL_ALREADY_INSTALLED')
    def verify():
        value=docker('exec','-w','/app',old,'node','--input-type=module','-e',probe,'undo' if undo else 'check').decode().strip()
        check(value!='BUSY_OR_UNVERIFIED','BUSY_OR_UNVERIFIED')
        check(value=='IDLE' if undo else re.fullmatch('[a-f0-9]{64}',value),'NO_UNIQUE_ACTIVE_DIRECT_ROUTE')
        return value
    scope=verify();m['verify_enabled'](old)
    target=origin if undo else patch(origin,scope)
    check(re.fullmatch('sha256:[a-f0-9]{64}',base),'BASE_REVIEW')
    ref='mirkam-line:rollback-'+base[7:23];docker('tag',base,ref)
    print('BUILDING_OFFLINE',flush=True)
    payload={'Dockerfile':('FROM '+ref+'\nCOPY '+APP+' /app/'+APP+'\n').encode(),APP:target}
    image=docker('build','--network=none','--pull=false','-q','-',data=m['archive'](payload)).decode().strip()
    check(re.fullmatch('sha256:[a-f0-9]{64}',image),'BUILD_FAILED')
    check(m['inspect'](image)['RootFS']['Layers'][:-1]==m['inspect'](base)['RootFS']['Layers'],'LAYER_MISMATCH')
    check(m['isolated'](image,'cat /app/'+APP)==target,'IMAGE_MISMATCH')
    suite={p:blob(BLOBS[p]) for p in [SUITE,'scripts/mail/read-family-inbox.py']}
    if not undo:
        suite[SUITE]=tests(suite[SUITE],scope)
        suite['src/mirkam/record-fixture.js']=target.replace(("==='"+scope+"'").encode(),b"===createHash('sha256').update(JSON.stringify([s.uid,'0500000000'])).digest('hex')")
    result=m['isolated'](image,"""unset NODE_ENV
cp -R /app/src ./src
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --test-name-pattern='direct key 3|recording key 3|phonebook 6|line activity counts' scripts/mirkam-tests/yemot-line.test.js
""",m['archive'](suite))
    check(b'direct key 3 owner-authorized calls ok' in result and (undo or b'recording key 3 owner-authorized calls ok' in result),'TEST_REVIEW')
    print('OFFLINE_TESTS_OK',flush=True)
    prompt='Type UNDO to restore original key 3: ' if undo else 'Only if both parties agreed in advance to recording, costs accepted and line idle. Brief restart. Type LIVE or Enter to skip: '
    if q['confirm'](prompt)!=('UNDO' if undo else 'LIVE'):return print('NO_SERVICE_CHANGE')
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old and live(APP)==prior and verify()==scope,'STATE_CHANGED')
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('KEY3_ORIGINAL_RESTORED' if undo else 'KEY3_RECORD_REQUEST_INSTALLED_AUDIO_UNVERIFIED')
if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    try:
        m=helper('cf0f2116fcbc78ba23cb84060e5915029247f521')
        q=helper('3b8faa483a6c21730cace16f0f55282e271b49dc')
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            if sys.argv[1:] not in (['install'],['undo']):sys.exit('USE_INSTALL_OR_UNDO')
            run(m,q,sys.argv[1]=='undo')
    except Exception as e:
        sys.exit(str(e) if 'm' in globals() and isinstance(e,m['Stop']) else 'REVIEW_'+type(e).__name__)
