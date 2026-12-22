// ICTCore b956f92 contract. Not registered as a live transport.
// Only a controlled test fax and a specifically identified incoming test are supported.
import {faxNumber} from './fax.js';
import {renderPdf} from '../documents.js';

function check(ok){
  if(!ok)throw Error('לא ניתן לאמת את תוצאת הפקס. יש לבדוק לפני ניסיון נוסף.');
}
function id(value){
  check(['number','string'].includes(typeof value)&&/^[1-9]\d{0,14}$/.test(String(value)));
  return String(value);
}
function key(result,name){return id(result?.[name]??result);}
export function ictRequest(base,token,transport=fetch){
  const url=new URL(base);
  check(url.protocol==='https:'&&!url.username&&!url.password&&!url.search&&!url.hash&&/^[A-Za-z0-9._~-]+$/.test(token)&&typeof token==='string');
  return async(method,path,data)=>{
    check(/^\/[a-z0-9/]+$/.test(path));
    const pdf=Buffer.isBuffer(data),media=method==='GET'&&path.endsWith('/media');
    const headers={Authorization:'Bearer '+token,Accept:media?'application/pdf, image/tiff':'application/json'};
    if(data!==undefined)headers['Content-Type']=pdf?'application/pdf':'application/json';
    const response=await transport(url.href.replace(/\/$/,'')+path,{method,headers,redirect:'error',
      body:pdf?data:JSON.stringify(data),signal:AbortSignal.timeout(20000)});
    check(response.ok);
    const chunks=[];let size=0;
    for await(const chunk of response.body){
      size+=chunk.length;check(size<=(media?12*1024*1024:512*1024));chunks.push(chunk);
    }
    const content=Buffer.concat(chunks);
    return media?{content,mime:response.headers.get('content-type')?.split(';')[0]}:JSON.parse(content.toString());
  };
}
export function ictTestPilot(request,{accountId,testNumber}){
  const account=id(accountId),phone=faxNumber(testNumber);
  let started=false;
  async function sendSample(beforeSend=()=>{}){
    check(!started);started=true;
    const pdf=await renderPdf('בדיקת פקס מרקם ליין. עמוד אחד. אין צורך בטיפול.',{test:true});
    check(Buffer.isBuffer(pdf)&&pdf.subarray(0,5).toString()==='%PDF-');
    const doc=key(await request('POST','/documents',{name:'Mirkam test'}),'document_id');
    check(key(await request('PUT','/documents/'+doc+'/media',pdf),'document_id')===doc);
    const program=key(await request('POST','/programs/sendfax',{name:'Mirkam test',document_id:doc}),'program_id');
    const transmission=key(await request('POST','/transmissions',{program_id:program,account_id:account,phone,direction:'outbound',try_allowed:1}),'transmission_id');
    beforeSend({providerId:transmission,program,account});
    const spool=key(await request('POST','/transmissions/'+transmission+'/send',{}),'spool_id');
    return {providerId:transmission,spool,program,account,status:'accepted_by_fax_provider'};
  }
  async function status(receipt){
    const path='/transmissions/'+id(receipt.providerId);
    const t=await request('GET',path);
    check(id(t.transmission_id)===receipt.providerId&&id(t.account_id)===account&&receipt.account===account&&
      id(t.program_id)===receipt.program&&t.direction==='outbound');
    if(!receipt.spool){
      const attempts=await request('GET',path+'/spools');
      check(Array.isArray(attempts)&&attempts.length===1&&id(attempts[0].transmission_id)===receipt.providerId);
      receipt={...receipt,spool:id(attempts[0].spool_id)};
    }
    if(['pending','processing','initializing','pending_retry'].includes(t.status))return {...receipt,status:'accepted_by_fax_provider'};
    if(t.status==='failed')return {...receipt,status:'fax_failed'};
    check(t.status==='completed');
    const rows=await request('GET',path+'/results');
    check(Array.isArray(rows)&&rows.every(r=>id(r.spool_id)===receipt.spool&&r.type!=='error'));
    const pages=rows.filter(r=>r.type==='info'&&r.name==='pages');
    check(rows.some(r=>r.type==='application'&&r.name==='fax_send'&&r.data==='success')&&pages.length===1&&id(pages[0].data)==='1');
    return {...receipt,status:'fax_delivered',pages:1};
  }
  async function readSample(transmission){
    const path='/transmissions/'+id(transmission);
    const t=await request('GET',path);
    check(id(t.transmission_id)===id(transmission)&&id(t.account_id)===account&&t.direction==='inbound'&&t.status==='completed');
    const rows=await request('GET',path+'/results');
    check(Array.isArray(rows)&&rows.some(r=>r.type==='application'&&r.name==='fax_receive'&&r.data==='success'));
    const docs=rows.filter(r=>r.type==='message');
    check(docs.length===1&&rows.every(r=>id(r.spool_id)===id(docs[0].spool_id)&&r.type!=='error'));
    const attempts=await request('GET',path+'/spools');
    check(Array.isArray(attempts)&&attempts.length===1&&id(attempts[0].transmission_id)===id(transmission)&&id(attempts[0].spool_id)===id(docs[0].spool_id));
    const {content,mime}=await request('GET','/documents/'+id(docs[0].data)+'/media');
    check(Buffer.isBuffer(content)&&((mime==='application/pdf'&&content.subarray(0,5).toString()==='%PDF-')||
      (mime==='image/tiff'&&['49492a00','4d4d002a'].includes(content.subarray(0,4).toString('hex')))));
    return {content,mime};
  }
  async function checkAccount(){
    const info=await request('GET','/accounts/'+account);
    check(id(info.account_id)===account);
  }
  return {checkAccount,sendSample,status,readSample};
}
