"""Read-only diagnostic by default. Optional confirmed journal upgrade or rollback."""
import os,subprocess,re,sys
from pathlib import Path
def helper(sha):
    obj={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL),obj)
    return obj
def provider():
    b=helper('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    key=helper('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](Path('/opt/mirkam-private'),b['SYSTEM'])
    query=b['load'](b['READ'])['query']
    data=query('GetSession',key)
    if data.get('username')!=b['SYSTEM'] or data.get('responseStatus')!='OK':raise ValueError()
    print(helper('f1c17ff7c9804b7ed67a7f983d7ea6f23ccc1b10')['report'](data,b['SYSTEM']).split('SPEECH_')[0].strip(),flush=True)
    print('EXPIRED',str(data.get('expiredUnits')) if type(data.get('expiredUnits'))==bool else 'UNKNOWN')
    field=query('GetIVR2Dir',key,'/')['extIni']
    print('ROOT_API',field.get('type')=='api' and field.get('api_url_post')=='yes','SEND_NUMBER',field.get('api_phone_send')=='yes',flush=True)
js="""import {DatabaseSync} from 'node:sqlite';
import {Store} from './src/mirkam/store.js';
import {BRANCHES} from './src/mirkam/workflow.js';
import {phoneMenu} from './src/mirkam/phonebook.js';
import {readFileSync} from 'node:fs';
const e=process.env,key=Buffer.from(e.DATA_ENCRYPTION_KEY||'','base64');
if(key.length!==32)throw Error();
const db=new DatabaseSync((e.MIRKAM_DATA_DIR||'./mirkam-data')+'/mirkam.sqlite',{readOnly:true});
db.exec('PRAGMA query_only=ON; BEGIN');
const decode=r=>r&&Store.prototype.decode.call({key},r.payload);
const store={get:(kind,id)=>decode(db.prepare('SELECT payload FROM records WHERE kind=? AND id=?').get(kind,id))};
const start=Date.now()-7*86400000;
const list=k=>db.prepare('SELECT payload FROM records WHERE kind=? AND updated>=? ORDER BY updated DESC LIMIT 500').all(k,start).map(decode);
const journal=list('line-journal').filter(x=>x.entered>=start);
const calls=list('call').filter(c=>c.id.startsWith('YM')&&c.createdAt>=start);
const seen=new Map(journal.map(r=>[r.id,r]));
const merged=new Map(seen);
for(const c of calls)if(!merged.has(c.id))merged.set(c.id,{id:c.id,entered:c.createdAt,reason:'callOnly'});
const rows=[...merged.values()].sort((a,b)=>b.entered-a.entered);
const clock=t=>new Date(t).toLocaleString('en-GB',{timeZone:'Asia/Jerusalem',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
console.log('LAST_7D_SAMPLE JOURNAL',journal.length,'YM_CALLS',calls.length,'CALL_ONLY',merged.size-seen.size);
let books=0,direct=0;
for(const row of db.prepare("SELECT payload FROM records WHERE kind='vip-phonebook'").all()){
 const b=decode(row),u=store.get('user',b.id);
 if(!u?.active||!(u.membership==='free'||u.paidUntil>Date.now()||u.trialUntil>Date.now()))continue;
 const menu=phoneMenu({store,membership:()=>({status:'active'})},b.id);
 if(menu?.items.length)books++;
 if(menu?.items.some(x=>x.direct&&x.digit==='3'))direct++;
}
console.log('MENU_DEFINED',BRANCHES.map(x=>x.digit).filter(d=>/^[1-9]$/.test(d)).join(','),'BOOKS',books,'DIRECT3',direct);
console.log('MEMBER_MENU_ENV',e.YEMOT_MEMBER_MENU_ENABLED==='yes','RECORD_CODE',readFileSync('src/mirkam/yemot-line.js','utf8').includes('KEY3_CAPTURE_SCOPE'));
const aliases=new Map();
for(const r of rows.slice(0,18)){
 const c=store.get('call',r.id),id=c?.userId;
 if(id&&!aliases.has(id))aliases.set(id,'U'+(1+aliases.size));
 const reason=['capacity','transferRequested','providerHangup','expired','appExit','callOnly'].includes(r.reason)?r.reason:'open-or-unknown';
 console.log(clock(r.entered),r.signedIn?'LOGIN_OK':'NO_JOURNAL_LOGIN',aliases.get(id)||'-',r.number?'CID':'NO_CID',reason);
}
db.close();console.log('READ_ONLY_DONE');
"""
def report():
    if Path.cwd()!=Path('/opt/mirkam-line') or os.geteuid()!=0:sys.exit('WRONG_CONTEXT')
    try:provider()
    except Exception:print('PROVIDER_CHECK_INCOMPLETE',flush=True)
    try:subprocess.run(['docker','exec','-i','-w','/app','mirkam-line','node','--input-type=module','-'],input=js.encode(),stderr=subprocess.DEVNULL,timeout=25,check=True)
    except Exception:sys.exit('LOCAL_REPORT_INCOMPLETE')

changes={'src/mirkam/yemot-line.js': ('278a7e7c6030829b6ace2c408644c13f07caa134', [(264, 265, "        const uid=ownerDetails&&signedIn?call(id)?.userId:null;\n        const name=uid?store.get('user',uid)?.name:null;\n        return {...(name?{memberName:name}:{}),number,entered,signedIn,ended:ended??(expired?session.until:null),\n"), (257, 258, '  function history(ownerDetails=false){\n')]), 'src/mirkam/http.js': ('f3b38e801dce848eb81fb7f0295c69d522142a6d', [(66, 67, '          return send({ok:true,items:line.history(true)});\n')]), 'public/mirkam/app.js': ('76e54e9195143a4c3edb9fa87250d775555b6f08', [(494, 495, "  for(const [name,value] of [['שיחות בשרת',a.active+' / '+a.limit],['מזוהים כעת',a.users],['כניסות מאז הפעלה',a.admitted],['דחיות עומס',a.rejected]]){\n"), (484, 485, "    item.append(node('hr'),phone,node('span',r.signedIn?' · בוצעה הזדהות'+(r.memberName?' · '+r.memberName:''):' · אין הזדהות רשומה'),\n"), (480, 480, "   const admitted=items.filter(r=>r.reason!=='capacity');\n   log.append(node('p','ביומן השמור · כניסות '+admitted.length+' · עם הזדהות '+admitted.filter(r=>r.signedIn).length+' · דחיות בעומס '+(items.length-admitted.length)));\n   button('רענון היומן',()=>loadLog(++version),log);\n"), (475, 476, "  await loadLog(current);\n };\n async function loadLog(current){\n  log.replaceChildren(node('p','טוענת את היומן…'));\n")]), 'scripts/mirkam-tests/yemot-line.test.js': ('14a76fea98e008793f9fae4f0b1e8e93b610e077', [(1456, 1456, ' assert.ok(another.history(true)[0].memberName);\n'), (1451, 1451, ' assert.ok(line.history(true)[0].memberName);assert.ok(!line.history()[0].memberName);\n')])}
def revised(raw,ops):
    lines=raw.decode().splitlines(True)
    for i,j,s in ops:lines[i:j]=[s]
    return ''.join(lines).encode()
def deploy(m,q,mode):
    prev=helper('80a17947b0cd51ba6615298376f5adebbae5e937')
    docker=m['docker'];check=m['check'];blob=prev['blob']
    old,fid=m['layout']();fax=m['health'](m['FAX'])
    check(fax[0]==fid and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    base=m['inspect'](old)['Image']
    check(re.fullmatch('sha256:[a-f0-9]{64}',base),'IMAGE_UNKNOWN')
    def live(p):return docker('exec',old,'cat','/app/'+p)
    app=prev['APP'];test=prev['SUITE']
    match=re.search(rb"digest\('hex'\)===\x27([a-f0-9]{64})\x27;",live(app))
    check(match,'NEED_KEY3_BASELINE')
    scope=match[1].decode()
    before={p:blob(sha) for p,(sha,ops) in changes.items()}
    after={p:revised(before[p],ops) for p,(sha,ops) in changes.items()}
    for files in [before,after]:files[app]=prev['patch'](files[app],scope)
    tests={test:after.pop(test),'scripts/mail/read-family-inbox.py':blob(prev['BLOBS']['scripts/mail/read-family-inbox.py'])}
    before.pop(test)
    if mode=='undo':before,after=after,before
    if all(live(p)==v for p,v in after.items()):return print('ALREADY_IN_REQUESTED_STATE')
    def idle():
        check(all(live(p)==v for p,v in before.items()),'SOURCE_CHANGED')
        check(docker('exec','-w','/app',old,'node','--input-type=module','-e',prev['probe'],'undo').strip()==b'IDLE','BUSY_OR_UNKNOWN')
    idle();m['verify_enabled'](old)
    ref='mirkam-line:rollback-'+base[7:23];docker('tag',base,ref)
    dockerfile='FROM '+ref+'\n'+''.join('COPY '+p+' /app/'+p+'\n' for p in after)
    image=docker('build','--network=none','--pull=false','-q','-',data=m['archive']({**after,'Dockerfile':dockerfile.encode()})).decode().strip()
    check(re.fullmatch('sha256:[a-f0-9]{64}',image),'BUILD_FAILED')
    for p,v in after.items():check(m['isolated'](image,'cat /app/'+p)==v,'VERIFY_FILE')
    if mode=='undo':tests[test]=blob(changes[test][0])
    result=m['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --check /app/public/mirkam/app.js
node --test-name-pattern='line activity counts' scripts/mirkam-tests/yemot-line.test.js
""",m['archive'](tests))
    check(b'journal events privately across restarts' in result,'CHECK_TESTS')
    print('OFFLINE_OK',flush=True)
    choice='LIVE' if mode=='install' else 'UNDO'
    if q['confirm']('Owner journal only, brief restart. When line idle type '+choice+' or Enter to skip: ')!=choice:return print('NO_CHANGE')
    check(m['layout']()==(old,fid) and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
    idle()
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('JOURNAL_UPDATED' if mode=='install' else 'JOURNAL_RESTORED')
if __name__=='__main__':
    report()
    if len(sys.argv)==1:sys.exit()
    if not sys.stdin.isatty() or sys.argv[1:] not in (['install'],['undo']):sys.exit('NO_CHANGE')
    try:
        m=helper('cf0f2116fcbc78ba23cb84060e5915029247f521')
        q=helper('3b8faa483a6c21730cace16f0f55282e271b49dc')
        m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            deploy(m,q,sys.argv[1])
    except Exception as e:
        sys.exit(str(e) if 'm' in globals() and isinstance(e,m['Stop']) else 'REVIEW_'+type(e).__name__)
