import {DatabaseSync} from 'node:sqlite';
import {Store} from './src/mirkam/store.js';
import {readFileSync} from 'node:fs';
try {
 const e=process.env;
 const since=Date.parse(process.argv[2]);
 if(!Number.isFinite(since))throw Error();
 const src=readFileSync('./src/mirkam/yemot-line.js','utf8');
 if(!src.includes('inputIssue'))throw Error();
 const db=new DatabaseSync((e.MIRKAM_DATA_DIR||'./mirkam-data')+'/mirkam.sqlite',{readOnly:true});
 db.exec('PRAGMA query_only=ON; BEGIN');
 const s=Object.assign(Object.create(Store.prototype),{db,key:Buffer.from(e.DATA_ENCRYPTION_KEY||'','base64')});
 const rows=s.list('line-journal').filter(r=>r.entered>=since).sort((a,b)=>b.entered-a.entered).slice(0,8);
 const allowed=new Set(['code_partial','code_empty','pin_partial','pin_empty','missing_field','multiple_fields']);
 const clock=t=>new Date(t).toLocaleString('he-IL',{timeZone:'Asia/Jerusalem'});
 console.log('SINCE_RESTART',clock(since));
 if(!rows.length)console.log('NO_NEW_CALL_IN_JOURNAL');
 for(const r of rows){
  const c=s.get('call',r.id);
  const status=r.signedIn?'LOGIN_OK':allowed.has(r.inputIssue)?r.inputIssue.toUpperCase():r.reason==='capacity'?'CAPACITY':!r.ended?'OPEN_OR_UNKNOWN':r.reason==='providerHangup'?'HANGUP':r.reason==='expired'?'EXPIRED':'NO_LOGIN_UNCLASSIFIED';
  console.log(clock(r.entered),status,'AUTH_REJECTS',c?Number(c.attempts||0):'?');
 }
 db.close();
} catch {console.error('READ_FAILED');process.exitCode=1}
