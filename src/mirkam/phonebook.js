// Private to the owner and the authenticated user. No caller-supplied dial strings.
const kind='vip-phonebook';
const validNumber=n=>/^0(?:[23489]\d{7}|5\d{8}|7\d{8})$/.test(n)&&!['025364265','025364266','025364267','025712978','0772618617'].includes(n);
export function book(store,id){
  return store.get(kind,id)||{enabled:false,revision:0,entries:[]};
}
export function editBook(store,id,auth,data){
  if(auth.role!=='owner')throw Object.assign(Error('נדרשת הרשאת בעלת המערכת.'),{status:403});
  return store.atomic(()=>{
    const user=store.get('user',id),old=book(store,id);
    if(!user||(!user.active&&data.action!=='revoke'))throw Error('חשבון לא מתאים.');
    if(old.revision!==data.revision)throw Object.assign(Error('הספר השתנה. פתחי את התיק מחדש.'),{status:409});
    const {action,digit}=data;
    let entries=old.entries;
    if(action==='revoke')entries=[];
    else if(action==='grant'){
      if(old.enabled||data.confirm!==true)throw Error('נדרש אישור VIP מפורש.');
    }else{
      if(!old.enabled||typeof digit!=='string'||!/^([1-6]|9)$/.test(digit))throw Error('מקש או הרשאה לא תקינים.');
      entries=entries.filter(x=>x.digit!==digit);
      if(action==='assign'){
        const phone=typeof data.phone==='string'?data.phone.replace(/[ -]/g,''):'';
        const name=typeof data.name==='string'?data.name.trim():'';
        if(data.confirm!==true||!validNumber(phone)||!/^[א-תa-zA-Z][א-תa-zA-Z ׳'-]{0,29}$/u.test(name)||
          entries.some(e=>e.phone===phone||e.name===name))throw Error('בדקי שם, מספר ישראלי, כפילות ואישור יעד.');
        entries.push({digit,name,phone});
        entries.sort((a,b)=>Number(a.digit)-Number(b.digit));
      }else if(action!=='remove'||entries.length===old.entries.length)throw Error('פעולה לא תקינה.');
    }
    const fields={...old,id,entries,enabled:action!=='revoke'};
    const result=old.revision?store.put(kind,fields):store.create(kind,id,fields);
    store.audit(auth.actor,'phonebook.'+action,id);
    return result;
  });
}
// Each private carrier extension must be provisioned separately, restricted at
// the carrier to this authorized user and destination, and tested before enabling.
export function phoneMenu(service,id){
  const b=book(service.store,id);
  if(!b.enabled||service.membership(id).status==='expired')return null;
  let routes;
  try{routes=JSON.parse(process.env.YEMOT_VIP_ROUTES||'[]');}catch{return null;}
  if(!Array.isArray(routes)||routes.some(r=>!r||typeof r.folder!=='string'||!/^\/[1-9]\d{2,7}$/.test(r.folder))||
     new Set(routes.map(r=>r.folder)).size!==routes.length)return null;
  const items=[];
  for(const e of b.entries){
    const matches=routes.filter(r=>r.userId===id&&r.phone===e.phone&&r.approved===true);
    if(matches.length===1&&validNumber(e.phone))items.push({digit:e.digit,title:e.name,folder:matches[0].folder});
  }
  return items.length?{revision:b.revision,items}:null;
}
