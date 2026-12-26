"""Read-only preflight for the installed, scoped phonebook entry. No call or permission changes."""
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
js=r"""
import {Store} from './src/mirkam/store.js';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {phoneMenu} from './src/mirkam/phonebook.js';
import {Mirkam} from './src/mirkam/service.js';
import {liveProviders} from './src/mirkam/providers.js';
import {createYemotLine} from './src/mirkam/yemot-line.js';
const e=process.env,s=Object.create(Store.prototype);
s.key=Buffer.from(e.DATA_ENCRYPTION_KEY||'','base64');
if(s.key.length!==32)throw Error();
s.db=new DatabaseSync((e.MIRKAM_DATA_DIR||'./mirkam-data')+'/mirkam.sqlite',{readOnly:true});
s.db.exec('PRAGMA query_only=ON; BEGIN');
const scope=readFileSync('src/mirkam/yemot-line.js','utf8').match(/digest\('hex'\)===['"]([a-f0-9]{64})['"];/)?.[1];
const books=s.list('vip-phonebook').filter(b=>scope&&b.entries.some(x=>x.digit==='3'&&createHash('sha256').update(JSON.stringify([b.id,x.phone])).digest('hex')===scope));
const fmt=t=>new Date(t).toLocaleString('en-GB',{timeZone:'Asia/Jerusalem',dateStyle:'short',timeStyle:'short'});
if(books.length!==1)console.log('SCOPE_UNCONFIRMED');
else{
 const b=books[0],u=s.get('user',b.id);
 const until=Math.max(u?.paidUntil||0,u?.trialUntil||0);
 const active=!!u?.active&&(u.membership==='free'||until>Date.now());
 console.log('ACCOUNT',active?'ACTIVE':'CHECK','UNTIL',u?.membership==='free'?'FREE':fmt(until));
 console.log('BOOK',!!b.enabled,'GRANT',b.recurring===true?'RECURRING':b.onceUntil>Date.now()?'ONCE '+fmt(b.onceUntil):'NONE');
 const service=new Mirkam(s,liveProviders());
 const key=active&&!!phoneMenu(service,u.id)?.items.some(x=>x.direct&&x.digit==='3');
 console.log('DIRECT_6_3',key);
 const line=createYemotLine(service),v=line.overview();
 const speech=active&&v.audio&&(v.regularAudio||v.pilotId===u.id||v.extraId===u.id||(u.oversight&&u.combinedLine===true));
 console.log('MEMBER_MENU',v.member,'SPEECH_CONFIG',!!speech,'APPROVED_CONTACTS',service.contacts(b.id).length);
 if(v.extraId===b.id)console.log('TEST_UNTIL',fmt(s.get('voice-test','single').until));
 const a=s.db.prepare("SELECT payload FROM records WHERE kind='audit' AND updated>=? ORDER BY updated DESC LIMIT 2000").all(Date.now()-7*86400000).map(r=>s.decode(r.payload)).filter(x=>x.target===b.id);
 for(const k of ['direct_requested','recording_requested']){
   const event=a.find(x=>x.event==='phonebook.'+k);
   console.log(k,event?fmt(event.createdAt):'NOT_SEEN');
 }
}
s.db.close();
console.log('READ_ONLY_DONE');
"""
def report():
    if Path.cwd()!=Path('/opt/mirkam-line') or os.geteuid()!=0:sys.exit('WRONG_CONTEXT')
    try:provider()
    except Exception:print('PROVIDER_CHECK_INCOMPLETE',flush=True)
    try:subprocess.run(['docker','exec','-i','-w','/app','mirkam-line','node','--input-type=module','-'],input=js.encode(),stderr=subprocess.DEVNULL,timeout=25,check=True)
    except Exception:sys.exit('LOCAL_REPORT_INCOMPLETE')

if __name__=='__main__':report()
