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
    if(!user||(!user.active&&!['revoke','cancelDirect'].includes(data.action)))throw Error('חשבון לא מתאים.');
    if(old.revision!==data.revision)throw Object.assign(Error('הספר השתנה. פתחי את התיק מחדש.'),{status:409});
    const {action,digit}=data;
    let entries=old.entries;
    if(action==='allowRecurring'||action==='cancelDirect'){
      const entry=entries.find(e=>e.digit==='3');
      if(!old.enabled||digit!=='3'||!entry)throw Error('אין יעד שמור במקש 3.');
      if(action==='allowRecurring'){
        if(data.confirm!==true||data.authorized!==true||!canOfferDirect(store,id)||old.recurring===true)
          throw Error('בדקי הרשאת חיוג, מנוי ויעד שמור.');
      }
    }else if(action==='revoke')entries=[];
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
    const fields={...old,id,entries,enabled:action!=='revoke',
      onceUntil:0,recurring:action==='allowRecurring'||
        (old.recurring===true&&['assign','remove'].includes(action)&&digit!=='3')};
    const result=old.revision?store.put(kind,fields):store.create(kind,id,fields);
    store.audit(auth.actor,'phonebook.'+action,id);
    return result;
  });
}
function eligible(user,entry){
  return user?.active&&(!user.oversight||user.combinedLine)&&
    (user.membership==='free'||user.paidUntil>Date.now()||user.trialUntil>Date.now())&&
    /(?:^|\s)(?:מארק|מרק|mark)(?:\s|$)/iu.test(user.name)&&
    entry?.digit==='3'&&entry.name==='מאיה'&&/^05[0-9]{8}$/.test(entry.phone)&&validNumber(entry.phone);
}
export function canOfferDirect(store,id){
  const b=book(store,id);
  try{const routes=JSON.parse(process.env.YEMOT_VIP_ROUTES||'[]');return b.enabled&&eligible(store.get('user',id),b.entries.find(e=>e.digit==='3'))&&
    Array.isArray(routes)&&!routes.length;}
  catch{return false;}
}
// Existing single-use grants retain their original bounds until replaced by the owner.
const authorized=b=>b.recurring===true||b.onceUntil>Date.now();
export function requestDirect(store,id,revision){
  return store.atomic(()=>{
    const b=book(store,id);
    if(b.revision!==revision||!authorized(b)||!canOfferDirect(store,id))throw Error('אין אישור חיוג בתוקף.');
    const entry=b.entries.find(e=>e.digit==='3');
    if(b.recurring!==true)store.put(kind,{...b,onceUntil:0},revision);
    store.audit('line','phonebook.direct_requested',id);
    return 'routing='+entry.phone;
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
  if(!routes.length&&authorized(b)&&canOfferDirect(service.store,id))
    return {revision:b.revision,items:[{digit:'3',title:'מאיה',direct:true}]};
  const items=[];
  for(const e of b.entries){
    const matches=routes.filter(r=>r.userId===id&&r.phone===e.phone&&r.approved===true);
    if(matches.length===1&&validNumber(e.phone))items.push({digit:e.digit,title:e.name,folder:matches[0].folder});
  }
  return items.length?{revision:b.revision,items}:null;
}
