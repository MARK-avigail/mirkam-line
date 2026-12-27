import hashlib,json,os,re,subprocess,sys
from pathlib import Path
def load(sha):
    d={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL),d)
    return d
changes= {'src/mirkam/http.js': [("  return {actor:'owner',role:'owner'};\n", "  return {actor:'owner',role:'owner',bootstrap:true};\n"), ("        if(suffix==='users'&&method==='POST'){if(data.verificationConfirmed!==true)throw Error('יש לאשר שבוצע אימות זהות וזכאות לפני הרישום.');if(data.freeMembership===true&&auth.role!=='owner')throw Error('רק בעלת המערכת יכולה לאשר הטבת מינוי.');return send({ok:true,...service.identity.register(data,actor)});}\n", "        if(suffix==='users'&&method==='POST'){\n          const current=staff(req,service,false);\n          if(current.bootstrap||current.role!=='owner'||current.actor!==actor)\n            return send({ok:false,error:'רק בעלת המערכת בחשבונה האישי יכולה לפתוח מנוי.'},403);\n          if(data.verificationConfirmed!==true||data.prisonerConfirmed!==true)\n            throw Error('נדרש אימות זהות ואישור שהמועמד אסיר כעת.');\n          return send({ok:true,...service.store.atomic(()=>{\n            const result=service.identity.register(data,actor);\n            service.store.audit(actor,'user.current-prisoner-confirmed',result.user.id);\n            return result;\n          })});\n        }\n")], 'public/mirkam/app.js': [(" if(!r.items.length)p.append(node('p','עדיין אין משתמשים. לחצו על משתמש חדש.'));\n", " if(!r.items.length)p.append(node('p','עדיין אין משתמשים.'));\n"), (' search.oninput=render;search.onchange=render;search.onsearch=render;searchForm.onsubmit=event=>{event.preventDefault();render();};render();\n', " search.oninput=render;search.onchange=render;search.onsearch=render;searchForm.onsubmit=event=>{event.preventDefault();render();};render();\n if(adminRole!=='owner')return;\n"), ("  fields.push(['verificationConfirmed','בדקתי את זהות המשתמש ואת זכאותו לשירות','checkbox']);\n", "  fields.push(['verificationConfirmed','בדקתי את זהות המשתמש ואת זכאותו לשירות','checkbox']);\n  fields.push(['prisonerConfirmed','בדקתי שהמועמד אסיר כעת ושמספר האסיר ובית הסוהר תואמים לפרטיו','checkbox']);\n"), ("   if(data.verificationConfirmed!==true)throw Error('יש לאשר שבוצע אימות זהות וזכאות לפני הרישום.');\n", "   if(data.verificationConfirmed!==true||data.prisonerConfirmed!==true)throw Error('יש לאשר אימות זהות ומעמד אסיר לפני הרישום.');\n"), ("  p.append(node('p','המערכת בודקת פורמט וכפילויות; היא אינה מאמתת זהות מול מרשם רשמי. האימות מבוצע על ידי איש הצוות.'));\n", "  p.append(node('p','האימות ידני. אין חיבור למרשם רשמי. האישור נרשם ביומן.'));\n")], 'src/mirkam/ictfax.js': [("  if(!ok)throw Error('לא ניתן לאמת את תוצאת הפקס. יש לבדוק לפני ניסיון נוסף.');\n", "  if(!ok)throw Error('לא ניתן לאמת את תוצאת הפקס. יש לבדוק לפני ניסיון נוסף.');\n}\nfunction singleSuccess(rows,name){\n  const events=rows.filter(r=>r.type==='application'&&r.name===name);\n  return events.length===1&&events[0].data==='success';\n"), ("    check(rows.some(r=>r.type==='application'&&r.name==='fax_send'&&r.data==='success')&&pages.length===1&&id(pages[0].data)==='1');\n", "    check(singleSuccess(rows,'fax_send')&&pages.length===1&&id(pages[0].data)==='1');\n"), ("    check(Array.isArray(rows)&&rows.some(r=>r.type==='application'&&r.name==='fax_receive'&&r.data==='success'));\n", "    check(Array.isArray(rows)&&singleSuccess(rows,'fax_receive'));\n")]}
tests= {'scripts/mirkam-tests/owner.test.js': b"import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport fs from 'node:fs';\nimport os from 'node:os';\nimport path from 'node:path';\nimport {Readable} from 'node:stream';\nimport {Store} from '../../src/mirkam/store.js';\nimport {Mirkam} from '../../src/mirkam/service.js';\nimport {createMirkamServer} from '../../src/mirkam/http.js';\nconst master='c'.repeat(64);process.env.MIRKAM_ADMIN_TOKEN=master;\nfunction fixture(t){const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mirkam-access-')),store=new Store(dir),service=new Mirkam(store),server=createMirkamServer(service);t.after(()=>{server.close();store.close();fs.rmSync(dir,{recursive:true,force:true});});return {store,service,server};}\nfunction request(server,route,method='GET',token='',body={}){return new Promise(resolve=>{const req=Readable.from(method==='GET'?[]:[JSON.stringify(body)]);req.url=route;req.method=method;req.headers={host:'example.test',authorization:'Bearer '+token};req.socket={remoteAddress:'127.0.0.1'};const res={status:200,headers:{},setHeader(k,v){this.headers[k]=v;},writeHead(s,h){this.status=s;Object.assign(this.headers,h);this.headersSent=true;},end(data=''){let body;try{body=JSON.parse(String(data));}catch{}resolve({status:this.status,body,headers:this.headers});}};server.emit('request',req,res);});}\n\nfunction ownerSession(service){const a=service.staff.createOwner('Owner','test','owner');return service.staff.login(a.id,a.password).token;}\nconst enrollment={name:'\xd7\x91\xd7\x93\xd7\x99\xd7\xa7\xd7\x94',identity:'123456789',prison:'\xd7\x91\xd7\x93\xd7\x99\xd7\xa7\xd7\x94',prisonerNumber:'123'};\nfor(const value of [undefined,false,'true',1,null])test(`registration rejects unconfirmed eligibility ${value}`,async t=>{\n const {server,store,service}=fixture(t);const r=await request(server,'/api/admin/users','POST',ownerSession(service),{...enrollment,prisonerConfirmed:true,verificationConfirmed:value});assert.equal(r.status,400);assert.equal(store.list('user').length,0);\n});\ntest('confirmed enrollment creates one account and duplicate does not create another',async t=>{\n const {server,store,service}=fixture(t),session=ownerSession(service);const data={...enrollment,verificationConfirmed:true,prisonerConfirmed:true};const r=await request(server,'/api/admin/users','POST',session,data);assert.equal(r.status,200);assert.match(r.body.pin,/^\\d{6}$/);assert.equal((await request(server,'/api/admin/users','POST',session,data)).status,400);assert.equal(store.list('user').length,1);\n});\ntest('personal owner session and explicit current prisoner check required',async t=>{\n const {service,server,store}=fixture(t),owner=ownerSession(service);\n const send=(token,prisonerConfirmed)=>request(server,'/api/admin/users','POST',token,{...enrollment,verificationConfirmed:true,prisonerConfirmed,role:'owner',actor:'owner'});\n for(const role of ['support','billing']){\n  const r=service.staff.create('staff',role,'owner');\n  assert.equal((await send(service.staff.login(r.id,r.password).token,true)).status,403);\n }\n assert.equal((await send(master,true)).status,403);\n for(const v of [undefined,false,1,'true',null])assert.equal((await send(owner,v)).status,400);\n assert.equal(store.list('user').length,0);\n assert.equal((await send(owner,true)).status,200);\n assert.equal(store.list('audit').filter(e=>e.event==='user.current-prisoner-confirmed'&&e.actor==='Owner').length,1);\n});\n", 'scripts/mirkam-tests/ictfax.test.js': b"import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport {ictRequest,ictTestPilot} from '../../src/mirkam/ictfax.js';\nconst options={accountId:2,testNumber:'+12025550100'};\nconst receipt={account:'2',providerId:'3',program:'4',spool:'5'};\nconst tx={transmission_id:3,program_id:4,account_id:2,direction:'outbound',status:'completed'};\nconst ok=[{spool_id:5,type:'application',name:'fax_send',data:'success'},{spool_id:5,type:'info',name:'pages',data:1}];\nconst pilot=(row,results)=>ictTestPilot(async(method,path)=>{\n assert.equal(method,'GET');\n return path.endsWith('/results')?results:row;\n},options);\ntest('one synthetic PDF, one send, never retried by this pilot',async()=>{\n const calls=[],answers=[1,1,4,3,5];\n const p=ictTestPilot(async(...args)=>{calls.push(args);return answers.shift();},options);\n const first=p.sendSample();await assert.rejects(p.sendSample());\n assert.deepEqual(await first,{...receipt,status:'accepted_by_fax_provider'});\n assert.equal(calls[1][2].subarray(0,5).toString(),'%PDF-');\n assert.equal(calls[3][2].phone,options.testNumber);\n assert.equal(calls[3][2].try_allowed,1);\n assert.equal(calls[4][1],'/transmissions/3/send');\n await assert.rejects(p.sendSample());assert.equal(calls.length,5);\n});\ntest('only a matching successful fax with exactly one page confirms sample delivery',async()=>{\n assert.equal((await pilot(tx,ok).status(receipt)).status,'fax_delivered');\n for(const change of [{direction:'inbound'},{account_id:8},{program_id:6},{transmission_id:9},{status:'done'}])\n   await assert.rejects(pilot({...tx,...change},ok).status(receipt));\n for(const results of [[],[ok[0]],[ok[0],{...ok[1],data:2}],[...ok,{type:'error',spool_id:5}],[{...ok[0],spool_id:6},ok[1]]])\n   await assert.rejects(pilot(tx,results).status(receipt));\n assert.equal((await pilot({...tx,status:'failed'}).status(receipt)).status,'fax_failed');\n assert.equal((await pilot({...tx,status:'pending_retry'}).status(receipt)).status,'accepted_by_fax_provider');\n});\ntest('inbound fixture must match account, direction, result and file signature',async()=>{\n const msg={spool_id:9,type:'message',data:8};\n const rows=[msg,{spool_id:9,type:'application',name:'fax_receive',data:'success'}];\n const sample=(account_id,body)=>ictTestPilot(async(method,path)=>{\n  assert.equal(method,'GET');\n  if(path==='/transmissions/3')return {...tx,account_id,direction:'inbound'};\n  if(path==='/transmissions/3/results')return rows;\n  if(path==='/transmissions/3/spools')return [{transmission_id:3,spool_id:9}];\n  assert.equal(path,'/documents/8/media');return {mime:'application/pdf',content:Buffer.from(body)};\n },options).readSample(3);\n assert.equal((await sample(2,'%PDF-fixture')).mime,'application/pdf');\n await assert.rejects(sample(2,'bad'));await assert.rejects(sample(7,'%PDF-fixture'));\n await assert.rejects(pilot(tx,rows).readSample(3));\n rows.push({...rows[1],data:'failed'});\n await assert.rejects(sample(2,'%PDF-fixture'));\n});\ntest('requires HTTPS and refuses redirects and arbitrary paths',async()=>{\n assert.throws(()=>ictRequest('http://test.invalid','token'));\n const req=ictRequest('https://test.invalid/api','token',async(url,o)=>{\n  assert.equal(url,'https://test.invalid/api/documents');assert.equal(o.redirect,'error');return new Response('1');\n });\n assert.equal(await req('POST','/documents',{}),1);\n await assert.rejects(req('GET','/../private'));\n});\n\ntest('conflicting or duplicated send results do not confirm delivery',async()=>{\n for(const data of ['failed','success'])await assert.rejects(pilot(tx,[...ok,{...ok[0],data}]).status(receipt));\n});\n"}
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
    if b'user.current-prisoner-confirmed' in before['src/mirkam/http.js']:return print('OWNER_RULE_ALREADY_PRESENT')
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
node --check /app/public/mirkam/app.js
node scripts/mirkam-tests/owner.test.js
node scripts/mirkam-tests/ictfax.test.js
""",m['archive'](tests))
    print('OWNER_AND_FAX_TESTS_OK',flush=True)
    if q['confirm']('Only if your personal owner login works and line is idle. Brief restart. Type LIVE or Enter to skip: ')!='LIVE':return print('NO_CHANGE')
    idle()
    m['install'](old,image,fax,enable=True,upgrade=True)
    print('OWNER_ONLY_AND_FAX_CHECK_INSTALLED')
if __name__=='__main__':
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line') or not sys.stdin.isatty():sys.exit('WRONG_CONTEXT')
    m=load('cf0f2116fcbc78ba23cb84060e5915029247f521')
    q=load('3b8faa483a6c21730cace16f0f55282e271b49dc')
    m['external_check']=q['retry_https'](m['external_check'],m['Stop'])
    try:
        with open('/run/lock/mirkam-release.lock','a') as lock:
            q['acquire'](lock,m['Stop'])
            run(m,q)
    except m['Stop'] as e:sys.exit(str(e))
    except Exception as e:sys.exit('CHECK_'+type(e).__name__)
