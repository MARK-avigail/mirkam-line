import {createHash} from 'node:crypto';
const hash=s=>createHash('sha256').update(s).digest('hex');
const fail=()=>Error('קליטת הפקס לא הושלמה. המסמכים שכבר נקלטו נשמרו; אפשר לבדוק שוב.');
// Archived files and manual assignment remain available without a transport.
const archiveOnly={configured:()=>false,account:()=>null};
export function createFaxInbox(service,{provider=archiveOnly,env=process.env}={}){
 const store=service.store;let running=null,timer=null,closed=false,lastError=null;
 const metadata=()=>store.list('fax-incoming');
 const status=()=>({configured:provider.configured(),running:Boolean(running),error:lastError,items:metadata(),scan:provider.configured()?store.get('fax-scan',provider.account())||null:null});
 async function perform(){
  if(closed||!provider.configured())throw Error('קליטת פקסים חדשים אינה זמינה כרגע.');
  const account=provider.account(),state=store.get('fax-scan',account),rows=await provider.list(state?.cursor||'');
  let imported=0;
  for(const row of rows){
   if(closed)throw fail();const id=hash(account+':'+row.providerId);
   if(store.get('fax-incoming',id))continue;
   const image=await provider.image(row.providerId);if(closed)throw fail();
   store.atomic(()=>{
    store.create('fax-file','staff',{id,mime:image.mime,data:image.content.toString('base64')});
    store.create('fax-incoming','staff',{id,...row,account,mime:image.mime,status:'unassigned',userId:null});
    store.audit('fax-inbox','fax.received',id);
   });imported++;
  }
  if(closed)throw fail();const scan={id:account,cursor:rows.length===10?rows.at(-1).providerId:'',checkedAt:Date.now(),imported,olderPending:rows.length===10};
  if(state)store.put('fax-scan',{...state,...scan});else store.create('fax-scan','staff',scan);
  return status();
 }
 function sync(){if(!running)running=perform().then(result=>{lastError=null;return {...result,error:null};}).catch(error=>{lastError='INBOUND_FAX_UNAVAILABLE';throw error;}).finally(()=>{running=null;});return running;}
 function assign(id,userId,revision,actor){
  const item=store.get('fax-incoming',id);if(!item)throw Error('הפקס לא נמצא.');
  if(!Number.isSafeInteger(revision)||revision<1)throw Error('יש לרענן את רשימת הפקסים לפני השיוך.');
  if(typeof userId!=='string'||!store.get('user',userId))throw Error('יש לבחור משתמש קיים.');
  return store.atomic(()=>{const saved=store.put('fax-incoming',{...item,userId,status:'assigned',assignedBy:actor,assignedAt:Date.now()},revision);store.audit(actor,'fax.assigned',id);return saved;});
 }
 return {status,sync,assign,
  file(id){const r=store.get('fax-file',id);if(!r)throw Error('קובץ הפקס לא נמצא.');return {mime:r.mime,content:Buffer.from(r.data,'base64')};},
  start(){if(timer||!provider.configured()||env.MIRKAM_FAX_INBOUND_ENABLED!=='true')return;timer=setInterval(()=>{if(!closed)sync().catch(()=>{});},60000);timer.unref();},
  close(){closed=true;clearInterval(timer);}
 };
}
