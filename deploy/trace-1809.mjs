// Run via stdin inside the app. No log contents or tokens leave the process.
import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {join} from 'node:path';
import {Store} from './src/mirkam/store.js';
const start=Date.parse('2026-12-24T18:09:20+02:00');
function find(){
 const s=Object.create(Store.prototype);
 s.key=Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64');
 s.db=new DatabaseSync(join(process.env.MIRKAM_DATA_DIR||'./mirkam-data','mirkam.sqlite'),{readOnly:true});
 try {
  const rows=s.db.prepare("SELECT payload FROM records WHERE kind='call' AND id LIKE 'YM%' AND updated>=?").iterate(start);
  return Array.from(rows,r=>s.decode(r.payload)).filter(c=>c.createdAt>=start&&c.createdAt<start+2000);
 } finally {s.db.close();}
}
async function read(action,path){
 const token=process.env.YEMOT_LINE_AUDIO_TOKEN;
 if(!token)throw Error();
 const r=await fetch('https://www.call2all.co.il/ym/api/'+action,{method:'POST',redirect:'error',
  headers:{Authorization:token},body:new URLSearchParams({path}),signal:AbortSignal.timeout(9000)});
 if(!r.ok)throw Error();
 const parts=[];let size=0;
 for await(const b of r.body){if((size+=b.length)>8000000)throw Error();parts.push(b);}
 return Buffer.concat(parts).toString();
}
function scan(text,target,numbers){
 for(const row of text.split(/\r?\n/)){
  if(row.length>16000)continue;
  const ids=[...row.matchAll(/(?:^|[%&#,\s|;{?"])(?:ApiCallId|CallId|uniqueid)["']?\s*[:=#]\s*["']?([\w.:-]{1,128})(?=["'&,\s|;}#%]|$)/gi)];
  if(ids.length!==1||'YM'+createHash('sha256').update(ids[0][1]).digest('hex').slice(0,32)!==target)continue;
  for(const m of row.matchAll(/(?:^|[%&#,\s|;{?"])(?:ApiPhone|callerIdNum|CallerID|Phone)["']?\s*[:=#]\s*["']?(\+?\d{7,15})(?=["'&,\s|;}#%]|$)/gi))numbers.add(m[1]);
 }
}
async function run(){
 const rows=find();
 if(rows.length!==1)return rows.length?'MULTIPLE_RECORDS':'NO_SAVED_CALL_IN_WINDOW';
 const numbers=new Set();
 console.log('SERVER_RECORD_FOUND');
 const root=JSON.parse(await read('GetIVR2Dir','ivr2:/'));
 if(root.responseStatus!=='OK'||!Array.isArray(root.dirs))return 'DIRECTORY_UNAVAILABLE';
 const paths=root.dirs.map(d=>d.name).filter(n=>/^logs?$/i.test(n));
 let checked=0,partial=false;
 for(const dir of paths){
  const base='ivr2:/'+dir;
  const list=JSON.parse(await read('GetIVR2Dir',base));
  if(list.responseStatus!=='OK'||!Array.isArray(list.files))return 'ARCHIVE_UNAVAILABLE';
  const logs=list.files.map(f=>f.name).filter(n=>/^[\w.-]{1,120}\.(ymgr|txt|csv|log|json)$/i.test(n)&&/call|enter|log|api|did/i.test(n)&&(!/20\d\d/.test(n)||/2026[-_.]?12|12[-_.]?2026/.test(n)));
  if(logs.length>10)partial=true;
  for(const name of logs.sort((a,b)=>Number(b.includes('24'))-Number(a.includes('24'))).slice(0,10)){
   try{scan(await read('DownloadFile',base+'/'+name),rows[0].id,numbers);checked++;}catch{partial=true;}
  }
 }
 if(numbers.size===1)return 'MATCHED_CALL_ID_PROVIDER_NUMBER '+[...numbers][0];
 if(numbers.size>1)return 'AMBIGUOUS_NUMBERS';
 return partial?'INCOMPLETE_ARCHIVE':checked?'NO_VERIFIED_NUMBER':'NO_SUPPORTED_LOG_FOUND';
}
try{console.log(await run());}catch{console.log('READ_UNAVAILABLE');}
