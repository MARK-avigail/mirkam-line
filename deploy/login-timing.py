import hashlib,json,os,re,subprocess,sys
from pathlib import Path
def load(sha):
    d={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL),d)
    return d
# Build only from the installed container, with no provider configuration changes.
changes={'src/mirkam/yemot-line.js':[
    ("const codeText='לכניסה, הקישו את שש הספרות של קוד המשתמש';", "const codeText='הקישו קוד משתמש, שש ספרות ללא סולמית, והמתינו';"),
    ("const helpText='להצטרפות או לעזרה בכניסה, הקישו תשע וסולמית';", "const helpText='להצטרפות או לעזרה, תשע וסולמית';"),
    ("          return ask(s,'ועכשיו, הקישו את שש הספרות של הקוד האישי','keys',6);", "          return ask(s,'הקישו את הקוד האישי, שש ספרות ללא סולמית','keys',6);"),
    ("        return ask(s,[reason+', הקישו שוב את כל שש הספרות של '+kind,...(c.phase==='login-code'?[helpText]:[])],'keys',6);", "        return ask(s,[reason+', הקישו שוב את כל שש הספרות של '+kind+' ללא סולמית'],'keys',6);"),
    ('    s.field=field();s.mode=mode;s.n=n;', '    if(s.member&&!s.uid&&n===6){\n      s.promptAt=now();\n      s.previousLoginField=s.field;\n    }\n    s.field=field();s.mode=mode;s.n=n;'),
    ('    try {requireUser(s,call(sid));}', '    let current;\n    try {current=call(sid);requireUser(s,current);}'),
    ('    const values=s.field?form.getAll(s.field):[];', "    const values=s.field?form.getAll(s.field):[];\n    if(s.member&&!s.uid&&s.field&&s.n===6&&['login-code','login-pin'].includes(current?.phase)){\n      const at=now();\n      const result=values.length>1?'multiple':!values.length?\n        (s.previousLoginField&&form.has(s.previousLoginField)?'prior':'absent'):\n        values[0]==='EMPTY'?'timeout_marker':!values[0]?'blank':\n        /^\\d{6}$/.test(values[0])?'complete':/^\\d{1,5}$/.test(values[0])?'partial':'invalid';\n      const event={at,stage:current.phase,elapsedMs:Math.max(0,at-s.promptAt),result};\n      s.loginCallbacks=[...(s.loginCallbacks||[]),event].slice(-32);\n      logCall(s,{loginCallbacks:s.loginCallbacks});\n    }"),
]}
tests={'scripts/mirkam-tests/input.test.js':'import test from \'node:test\';\nimport assert from \'node:assert/strict\';\nimport fs from \'node:fs\';\nimport os from \'node:os\';\nimport path from \'node:path\';\nimport {Readable} from \'node:stream\';\nimport {Store} from \'../../src/mirkam/store.js\';\nimport {Mirkam} from \'../../src/mirkam/service.js\';\nimport {createMirkamServer} from \'../../src/mirkam/http.js\';\nconst token=\'c\'.repeat(64), end=\'go_to_folder=hangup\';\nconst field=text=>{const m=text.match(/=(ML[a-f0-9]{20}),no,/);assert.ok(m,text);return m[1];};\nfunction setup(t){\n  const dir=fs.mkdtempSync(path.join(os.tmpdir(),\'ym-line-\'));\n  const store=new Store(dir), service=new Mirkam(store), server=createMirkamServer(service);\n  const {user,pin}=service.identity.register({name:\'בדיקה\',identity:\'123456789\',prison:\'בדיקה\',prisonerNumber:\'123\'},\'owner\');\n  const before={...process.env};\n  for(const k of Object.keys(process.env))if(k.startsWith(\'YEMOT_\')||k===\'MIRKAM_ENTRY_PROMPT\')delete process.env[k];\n  Object.assign(process.env,{YEMOT_LINE_TOKEN:token,YEMOT_LINE_TEST_ENABLED:\'yes\',YEMOT_LINE_TEST_USER_ID:user.id});\n  t.after(()=>{server.close();store.close();fs.rmSync(dir,{recursive:true,force:true});process.env=before;});\n  function post(id,fields={},expected=200){\n    return new Promise((resolve,reject)=>{\n      const req=Readable.from([Buffer.from(new URLSearchParams({ApiCallId:id,BridgeToken:token,...fields}).toString())]);\n      Object.assign(req,{url:\'/api/yemot/line\',method:\'POST\',headers:{\'content-type\':\'application/x-www-form-urlencoded\'}});\n      server.emit(\'request\',req,{setHeader(){},writeHead(status,h){this.status=status;this.h=h;},end(text){\n        try{assert.equal(this.status,expected);assert.match(this.h[\'Content-Type\'],/^text\\/plain/);resolve(text);}catch(e){reject(e);}\n      }});\n    });\n  }\n  return {post,store,service,user,pin};\n}\nfunction enableMemberMenu(){\n  delete process.env.YEMOT_LINE_TEST_USER_ID;\n  delete process.env.YEMOT_LINE_TEST_ENABLED;\n  delete process.env.YEMOT_LINE_TOKEN;\n  process.env.YEMOT_MEMBER_MENU_ENABLED=\'yes\';\n  process.env.YEMOT_MEMBER_MENU_TOKEN=token;\n}\n\ntest(\'member retries silence and partial DTMF at the right step without accepting an incomplete credential\',async t=>{\n  const f=setup(t);enableMemberMenu();\n  const form={};\n  let text=await f.post(\'dtmf\');\n  const press=async value=>{\n    assert.match(text,/,6,1,15,No,no,no,,,1,Ok,EMPTY,$/);\n    form[field(text)]=value;\n    return text=await f.post(\'dtmf\',form);\n  };\n  assert.match(await press(\'EMPTY\'),/לא התקבלו הקשות.*קוד המשתמש/);\n  assert.match(await press(\'00001\'),/חלק מהספרות.*קוד המשתמש/);\n  assert.match(await press(f.user.code),/הקוד האישי/);\n  assert.match(await press(\'0\'),/חלק מהספרות.*הקוד האישי/);\n  assert.match(await press(\'EMPTY\'),/לא התקבלו הקשות.*הקוד האישי/);\n  assert.equal(f.store.list(\'token\').length,0);\n  await press(f.pin); assert.equal(f.store.list(\'line-journal\')[0].signedIn,true);\n});\ntest(\'member login exit records only the last input category and stage, without a rejected login\',async t=>{\n  const f=setup(t);enableMemberMenu();\n  for(const kind of [\'code_partial\',\'pin_partial\',\'code_empty\',\'pin_empty\',\'missing_field\']){\n    let text=await f.post(kind);\n    if(kind.startsWith(\'pin_\'))text=await f.post(kind,{[field(text)]:f.user.code});\n    for(let i=0;i<3;i++){\n      text=await f.post(kind,kind===\'missing_field\'?{}:{[field(text)]:kind.endsWith(\'_empty\')?\'EMPTY\':\'57823\'});\n    }\n    assert.ok(text.endsWith(end));\n    const row=f.store.list(\'line-journal\').find(x=>x.inputIssue===kind);\n    assert.equal(row?.reason,\'appExit\');\n    assert.equal(row.signedIn,false);\n    assert.equal(f.store.get(\'call\',row.id).attempts||0,0);\n    assert.ok(!JSON.stringify(row).includes(\'"57823"\'));\n  }\n});\n\nimport {createYemotLine} from \'../../src/mirkam/yemot-line.js\';\ntest(\'late aggregate login callbacks retain only phase, outcome and elapsed time\',async t=>{\n const f=setup(t);enableMemberMenu();\n let at=1000;\n const line=createYemotLine(f.service,{now:()=>at});\n const send=data=>line.handle(\'slow-entry\',new URLSearchParams(data),true);\n let msg=await send({});\n const answer=(value,delay)=>{at+=delay;return send({[field(msg)]:value});};\n msg=await answer(\'EMPTY\',15000);\n msg=await answer(\'\',2100);\n msg=await answer(f.user.code,36000);\n msg=await answer(f.pin,36000);\n const row=f.store.list(\'line-journal\')[0];\n assert.equal(row.signedIn,true);\n assert.deepEqual(row.loginCallbacks,[\n  {at:16000,stage:\'login-code\',result:\'timeout_marker\',elapsedMs:15000},\n  {at:18100,stage:\'login-code\',result:\'blank\',elapsedMs:2100},\n  {at:54100,stage:\'login-code\',result:\'complete\',elapsedMs:36000},\n  {at:90100,stage:\'login-pin\',result:\'complete\',elapsedMs:36000}\n ]);\n assert.equal(line.history()[0].loginCallbacks,undefined);\n});\n'.encode()}
report="import {DatabaseSync} from 'node:sqlite';\nimport {Store} from './src/mirkam/store.js';\nimport {readFileSync} from 'node:fs';\ntry {\n const e=process.env;\n const since=Date.parse(process.argv[2]);\n if(!Number.isFinite(since))throw Error();\n const src=readFileSync('./src/mirkam/yemot-line.js','utf8');\n if(!src.includes('inputIssue'))throw Error();\n const db=new DatabaseSync((e.MIRKAM_DATA_DIR||'./mirkam-data')+'/mirkam.sqlite',{readOnly:true});\n db.exec('PRAGMA query_only=ON; BEGIN');\n const s=Object.assign(Object.create(Store.prototype),{db,key:Buffer.from(e.DATA_ENCRYPTION_KEY||'','base64')});\n const rows=s.list('line-journal').filter(r=>r.entered>=since).sort((a,b)=>b.entered-a.entered).slice(0,8);\n const allowed=new Set(['code_partial','code_empty','pin_partial','pin_empty','missing_field','multiple_fields']);\n const clock=t=>new Date(t).toLocaleString('he-IL',{timeZone:'Asia/Jerusalem'});\n console.log('SINCE_RESTART',clock(since));\n if(!rows.length)console.log('NO_NEW_CALL_IN_JOURNAL');\n for(const r of rows){\n  const c=s.get('call',r.id);\n  const status=r.signedIn?'LOGIN_OK':allowed.has(r.inputIssue)?r.inputIssue.toUpperCase():r.reason==='capacity'?'CAPACITY':!r.ended?'OPEN_OR_UNKNOWN':r.reason==='providerHangup'?'HANGUP':r.reason==='expired'?'EXPIRED':'NO_LOGIN_UNCLASSIFIED';\n  const stats=r.loginStats||r.inputRetries||{};\n  const retries=['code_partial','code_empty','pin_partial','pin_empty','priorField','absentField','multipleFields','limited','rejected']\n    .filter(k=>Number.isSafeInteger(stats[k])&&stats[k]>0&&stats[k]<=100)\n    .map(k=>k.toUpperCase()+'='+stats[k]);\n  console.log(clock(r.entered),status,'AUTH_REJECTS',c?Number(c.attempts||0):'?',...retries);\n  for(const event of Array.isArray(r.loginCallbacks)?r.loginCallbacks.slice(-32):[]){\n   if(!['login-code','login-pin'].includes(event?.stage)||\n      !['timeout_marker','blank','partial','complete','invalid','multiple','absent','prior'].includes(event.result)||\n      !Number.isSafeInteger(event.at)||event.at<r.entered||event.at>Date.now()||\n      !Number.isSafeInteger(event.elapsedMs)||event.elapsedMs<0||event.elapsedMs>3600000)continue;\n   console.log('YEMOT_CALLBACK',clock(event.at),event.stage,event.result,'PROMPT_TO_CALLBACK_MS',event.elapsedMs);\n  }\n }\n db.close();\n} catch {console.error('READ_FAILED');process.exitCode=1}\n"
owner="""import {DatabaseSync} from 'node:sqlite';
import {Store} from './src/mirkam/store.js';
const s=Object.create(Store.prototype);
s.key=Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64');
s.db=new DatabaseSync((process.env.MIRKAM_DATA_DIR||'./mirkam-data')+'/mirkam.sqlite',{readOnly:true});
const owners=s.list('staff').filter(x=>x.role==='owner');
console.log(owners.length===1&&owners[0].active&&owners[0].passwordHash?'OK':'STOP');
s.db.close();"""
def update(src,ops):
    for a,b in ops:
        if src.count(a)!=1:raise ValueError()
        src=src.replace(a,b)
    return src
def run(m,q):
    docker=m['docker'];check=m['check']
    old,fid=m['layout']();fax=m['health'](m['FAX'])
    base=m['inspect'](old)['Image']
    check(re.fullmatch('sha256:[a-f0-9]{64}',base),'IMAGE_UNKNOWN')
    def read(p):return docker('exec',old,'cat','/app/'+p)
    before={p:read(p) for p in changes}
    source=before['src/mirkam/yemot-line.js']
    if b's.loginCallbacks' in source:
        print('ALREADY_HAS_CALLBACK_DIAGNOSTICS_NO_RESTART')
        return True
    check(b'inputIssue' in source and b'(s.uid?10:15)' in source,'LOGIN_VERSION_REVIEW')
    check(m['isolated'](base,'cat /app/src/mirkam/yemot-line.js')==before['src/mirkam/yemot-line.js'],'BASE_DRIFT')
    after={}
    for p,ops in changes.items():
        try:after[p]=update(before[p].decode(),ops).encode()
        except ValueError:raise m['Stop']('VERSION_REVIEW_'+Path(p).stem.upper())
    probe=load('80a17947b0cd51ba6615298376f5adebbae5e937')['probe']
    def idle():
        check(m['layout']()==(old,fid) and fax[0]==fid and m['health'](m['FAX'])==fax and m['health'](m['APP'])[0]==old,'HEALTH_CHANGED')
        check(all(read(p)==v for p,v in before.items()),'SOURCE_CHANGED')
        args=['exec','-w','/app',old,'node','--input-type=module','-e']
        check(docker(*args,owner).strip()==b'OK','PERSONAL_OWNER_REQUIRED')
        check(docker(*args,probe,'undo').strip()==b'IDLE','BUSY_OR_UNKNOWN')
    idle()
    m['verify_enabled'](old)
    ref='mirkam-line:rollback-'+base[7:23]
    docker('tag',base,ref)
    df='FROM '+ref+'\n'+''.join('COPY '+p+' /app/'+p+'\n' for p in after)
    image=docker('build','--network=none','--pull=false','-q','-',data=m['archive']({**after,'Dockerfile':df.encode()})).decode().strip()
    check(re.fullmatch('sha256:[a-f0-9]{64}',image),'BUILD_FAILED')
    for p,v in after.items():check(m['isolated'](image,'cat /app/'+p)==v,'IMAGE_MISMATCH')
    m['isolated'](image,"""unset NODE_ENV
ln -s /app/src src
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --check /app/src/mirkam/yemot-line.js
node scripts/mirkam-tests/input.test.js
""",m['archive'](tests))
    print('LOGIN_OFFLINE_TESTS_OK',flush=True)
    if q['confirm']('Only if your personal owner login works and line is idle. Brief restart. Type LIVE or Enter to skip: ')!='LIVE':return print('NO_CHANGE')
    idle()
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('PROMPTS_AND_TIMING_INSTALLED_LIVE_CALL_UNVERIFIED',flush=True)
    return True

def review(m):
    import select
    print('CALL NOW. After hangup press Enter within 5 minutes for masked diagnostics.',flush=True)
    if not select.select([sys.stdin],[],[],300)[0] or not sys.stdin.readline():
        return print('CALL_NOT_VERIFIED')
    cid=m['health'](m['APP'])[0]
    stamp=m['inspect'](cid)['State']['StartedAt']
    output=m['docker']('exec','-i','-w','/app',cid,'node','--no-warnings','--input-type=module','-',stamp,data=report.encode())
    print(output.decode(),flush=True)
if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    m=load('cf0f2116fcbc78ba23cb84060e5915029247f521')
    q=load('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            installed=run(m,q)
        if installed:review(m)
    except m['Stop'] as e:sys.exit(str(e))
    except Exception as e:sys.exit('CHECK_'+type(e).__name__)
