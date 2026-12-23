// A separate, owner-only proof of transport. No caller data or court dispatch.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {ictRequest,ictTestPilot} from './ictfax.js';
import {faxNumber} from './fax.js';
import {createFaxInbox} from './fax-inbox.js';

const digest=values=>createHash('sha256').update(JSON.stringify(values)).digest('hex');
const kind='fax-trial';
export function faxTrial(service,env=process.env,transport=fetch){
 if(env.ICTFAX_TRIAL_ENABLED!=='yes')return null;
 const {ICTFAX_API_URL:base,ICTFAX_ACCOUNT_ID:accountId,ICTFAX_API_TOKEN:token,ICTFAX_TRIAL_ID:trial}=env;
 if(typeof trial!=='string'||!/^[a-zA-Z0-9_-]{8,64}$/.test(trial))throw Error('הגדרת בדיקת הפקס חסרה.');
 const testNumber=faxNumber(env.ICTFAX_TRIAL_NUMBER);
 const courts=JSON.parse(readFileSync(new URL('./court-faxes.json',import.meta.url),'utf8'));
 if(testNumber.startsWith('+9720')||courts.some(c=>faxNumber(c.fax)===testNumber))throw Error('מספר מזכירות אינו יעד בדיקה.');
 const api=ictTestPilot(ictRequest(base,token,transport),{accountId,testNumber});
 const {store}=service,account=digest(['ictfax',new URL(base).href.replace(/\/+$/,''),String(accountId)]);
 const id=digest(['trial',trial]),binding=digest([account,testNumber]);
 function current(){
  const r=store.get(kind,id);
  if(r&&r.binding!==binding)throw Error('הגדרות הבדיקה השתנו. יש לבדוק את השידור הקודם.');
  return r;
 }
 function view(){
  const r=current();
  return {number:testNumber,trial,status:r?.status||'ready',providerId:r?.receipt?.providerId,pages:r?.receipt?.pages};
 }
 async function send(data,actor,validate){
  if(data.confirmed!==true||data.number!==testNumber||data.trial!==trial)throw Error('נדרש אישור למספר הבדיקה ולעלות השידור.');
  let r=store.atomic(()=>{
   if(current())throw Error('הבדיקה כבר החלה. יש לבדוק מצב לפני פעולה נוספת.');
   store.audit(actor,'fax.trial.started',id);
   return store.create(kind,'staff',{id,binding,status:'preparing'});
  });
  try{
   const result=await api.sendSample(receipt=>{
    validate();
    r=store.put(kind,{...r,receipt,status:'delivery_unknown'});
   });
   store.put(kind,{...r,receipt:result,status:result.status});
  }catch{
   if(!r.receipt)store.put(kind,{...r,status:'not_sent'});
   throw Error(r.receipt?'מצב השידור אינו ידוע. יש לבדוק מצב, אין לשלוח שוב.':'הכנת הפקס נעצרה לפני השידור.');
  }
  return view();
 }
 async function refresh(validate){
  const r=current();
  if(!r?.receipt||['fax_delivered','fax_failed'].includes(r.status))return view();
  const receipt=await api.status(r.receipt);
  validate();
  if(current().revision===r.revision)store.put(kind,{...r,receipt,status:receipt.status});
  return view();
 }
 async function receive(transmission,validate){
  if(typeof transmission!=='string'||!(/^[1-9]\d{0,14}$/).test(transmission))throw Error('נדרש מזהה פקס נכנס.');
  const inbox=createFaxInbox(service,{provider:{
   configured:()=>true,account:()=>account,
   list:async()=>[{providerId:transmission}],
   image:async id=>{const image=await api.readSample(id);validate();return image;}
  }});
  try{await inbox.sync();}finally{inbox.close();}
 }
 return {view,send,refresh,receive,checkAccount:api.checkAccount};
}
