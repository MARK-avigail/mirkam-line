// Account audit only. No allocation, purchases, routing, persistence or raw provider output.
// https://developers.telnyx.com/api-reference/phone-numbers/list-phone-numbers
import assert from 'node:assert/strict';
const need = value => { if(!value) throw Error('UNCONFIRMED'); };
async function audit(key,transport=fetch){
 need(typeof key==='string' && key.length>=12 && !/\s/.test(key));
 const seen=new Set(), ids=new Set();
 const counts={owned:0,il:0,activeIL:0,withConnection:0,t38Flag:0,recordFlag:0};
 let total, size;
 for(let page=1;page<=1000;page++){
  const url=new URL('https://api.telnyx.com/v2/phone_numbers');
  url.searchParams.set('page[number]',String(page));
  url.searchParams.set('page[size]','100');
  const response=await transport(url,{method:'GET',headers:{Authorization:'Bearer '+key,Accept:'application/json'},redirect:'error',signal:AbortSignal.timeout(15000)});
  need(response.status===200);
  const {data,meta,errors}=await response.json();
  need(Array.isArray(data)&&meta&&(errors==null||(Array.isArray(errors)&&!errors.length)));
  if(page===1){total=meta.total_results;size=meta.page_size;}
  need(Number.isSafeInteger(total)&&total>=0&&Number.isSafeInteger(size)&&size>0);
  const pages=Math.ceil(total/size);
  need(meta.page_number===page&&meta.page_size===size&&meta.total_results===total);
  need(meta.total_pages===pages||(total===0&&meta.total_pages===1));
  need(data.length===Math.min(size,total-counts.owned));
  for(const row of data){
   const n=row.phone_number;
   need(row.record_type==='phone_number'&&typeof row.id==='string'&&row.id.length>0&&!ids.has(row.id));
   need(typeof n==='string'&&/^\+[1-9]\d{5,14}$/.test(n)&&!seen.has(n));
   need(typeof row.country_iso_alpha2==='string'&&typeof row.status==='string');
   ids.add(row.id);seen.add(n);counts.owned++;
   if(row.country_iso_alpha2!=='IL')continue;
   need(n.startsWith('+972'));counts.il++;
   if(row.status!=='active')continue;
   counts.activeIL++;
   if(typeof row.connection_id==='string'&&/^[1-9]\d*$/.test(row.connection_id))counts.withConnection++;
   if(row.t38_fax_gateway_enabled===true)counts.t38Flag++;
   if(row.call_recording_enabled===true)counts.recordFlag++;
  }
  if(page>=pages){need(counts.owned===total);return counts;}
 }
 throw Error('LIMIT');
}
async function fixtures(){
 const run=(total,modify=()=>{})=>audit('fake-key-local-only',async(url,opts)=>{
  assert.equal(url.origin+url.pathname,'https://api.telnyx.com/v2/phone_numbers');
  assert.equal(opts.method,'GET');assert.equal(opts.redirect,'error');
  const page=Number(url.searchParams.get('page[number]')),start=100*(page-1);
  const data=Array.from({length:Math.min(100,total-start)},(_,i)=>({id:String(start+i),record_type:'phone_number',phone_number:'+972000'+String(start+i).padStart(6,'0'),status:'active',country_iso_alpha2:'IL',connection_id:'1',t38_fax_gateway_enabled:true,call_recording_enabled:false}));
  const body={data,meta:{total_results:total,total_pages:Math.ceil(total/100),page_size:100,page_number:page}};
  modify(body,page);
  return {status:200,json:async()=>body};
 });
 for(const n of [0,10,100,101,1000,20000])assert.deepEqual(await run(n),{owned:n,il:n,activeIL:n,withConnection:n,t38Flag:n,recordFlag:0});
 const mixed=await run(3,x=>{x.data[1].status='pending';x.data[0].connection_id=null;x.data[2].call_recording_enabled=true;});
 assert.deepEqual(mixed,{owned:3,il:3,activeIL:2,withConnection:1,t38Flag:2,recordFlag:1});
 for(const bad of [x=>x.data.pop(),x=>x.errors=[{code:'err'}],x=>x.meta.page_number++,x=>x.data[1].id=x.data[0].id,x=>x.data[1].phone_number=x.data[0].phone_number,(x,p)=>{if(p===2)x.meta.total_results++}])await assert.rejects(run(105,bad));
 for(const status of [401,403,429,500])await assert.rejects(audit('fake-key-local-only',async()=>({status})));
 console.log('OFFLINE_INVENTORY_CHECKS_OK 17');
}
if(process.argv.includes('--self-test'))await fixtures();
else if(!process.env.TELNYX_API_KEY)console.log('NO_TELNYX_KEY_IN_THIS_PROCESS NO_REQUEST_SENT');
else try{console.log('TELNYX_ACCOUNT_COUNTS',JSON.stringify(await audit(process.env.TELNYX_API_KEY)));}
catch{console.log('INVENTORY_UNCONFIRMED NO_COUNTS_PUBLISHED');process.exitCode=1;}
