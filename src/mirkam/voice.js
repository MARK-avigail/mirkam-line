import { createHmac,timingSafeEqual,createHash,randomUUID } from 'node:crypto';
import { BRANCHES,TOPICS } from './workflow.js';
import { PROCESSING_FAILURE_PROMPT,DELIVERY_FAILURE_PROMPT } from './speech-cache.js';
import { transcribeTwilio } from '../ivr/stt.js';

function reviewSegments(text){
  const parts=[];
  while(text.length>700){
    const pause=text.slice(0,700).search(/\s+\S*$/);
    const end=pause>350?pause+1:700;
    parts.push(text.slice(0,end));
    text=text.slice(end);
  }
  parts.push(text);
  return parts;
}
const editLabels={
  subject:'נושא העתירה',relief:'הבקשה מבית המשפט',decision:'ההחלטה',decision_date:'תאריך ההחלטה',facts:'העובדות',
  prior_requests:'פניות קודמות',prior_petition:'עתירה קודמת',grounds:'הנימוקים',urgency:'דחיפות',annexes:'מסמכים תומכים'
};
const localDate=new Intl.DateTimeFormat('he-IL',{timeZone:'Asia/Jerusalem',day:'numeric',month:'long',year:'numeric'});
function membershipSpeech(service,uid){
  const m=service.membership(uid);
  if(m.status==='expired')return say('המינוי אינו פעיל. הטיוטות נשמרות בחשבון.');
  const until=m.status==='paid'?m.paidUntil:m.trialUntil;
  const status=m.status==='free'?'המינוי ללא חיוב':(m.status==='paid'?'המינוי פעיל':'תקופת ניסיון בתוקף')+' עד '+localDate.format(until);
  const {remaining,limit}=service.remainingAI(uid);
  return say(status+'.')+say('במכסה היומית נותרו '+remaining+' מתוך '+limit+' פעולות עוזר. תמלול ומענה נספרים בנפרד.');
}
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
const say=s=>`<Say language="he-IL" voice="${escape(process.env.TWILIO_TTS_VOICE||'Google.he-IL-Standard-A')}">${escape(s)}</Say>`;
const deliveryStatus=status=>({accepted_by_mail_server:'שרת המייל קיבל את המסמכים. המסירה לנמען עדיין לא אומתה.',accepted_by_fax_provider:'ספק הפקס קיבל את המסמכים. המסירה עדיין בבדיקה.',fax_delivered:'הפקס נמסר למכשיר היעד. יש לוודא עם המזכירות שהמסמך נקלט בתיק.',fax_failed:'הפקס לא נמסר. יש לפנות למשרד.',delivery_unknown:'מצב המשלוח בבירור מול המשרד.',sending:'המשלוח בטיפול.'}[status]||'מצב המשלוח ייבדק במשרד.');
const redirect=()=>'<Redirect method="POST">/voice/step</Redirect>';
const gatherXml=(text,digits=1)=>`<Gather numDigits="${digits}" finishOnKey="#" action="/voice/step" method="POST" timeout="${digits===6?30:12}">${say(text)}</Gather>${redirect()}`;
export function validVoiceSignature(url,body,signature,secret){if(!secret||typeof signature!=='string')return false;const text=url+Object.keys(body).sort().map(k=>k+body[k]).join(''),expected=createHmac('sha1',secret).update(text).digest('base64');const a=Buffer.from(expected),b=Buffer.from(signature);return a.length===b.length&&timingSafeEqual(a,b);}
export function createVoice(service,transport={}){
  const transcribe=transport.transcribe||transcribeTwilio;
  const retain=transport.retain||((user,providerId,details={})=>service.recordAudio(user,{providerId,sourceId:providerId,...details}));
  const jobs=new Map();
  const store=service.store;
  const reviewHash=(id,user)=>createHash('sha256').update(JSON.stringify([service.package(id,user),service.draft(id,user).attachments])).digest('hex');
  function save(c){return store.put('call',c);}
  function job(c,kind,task){
    const j=store.create('voice-job',c.owner,{callId:c.id,kind,status:'processing',previous:c.phase});
    c=save({...c,phase:'processing',jobId:j.id,processingNotified:false});
    const work=Promise.resolve().then(task).then(result=>store.atomic(()=>{
      store.put('voice-job',{...j,status:'done'});
      const current=store.get('call',c.id);if(current?.jobId!==j.id||current.phase==='ended')return;
      store.put('call',{...current,...result,jobId:null,processingMs:Date.now()-j.createdAt});
     })).catch(error=>store.atomic(()=>{
      const authRejected=error?.providerStatus===401&&['transcribe','coach','clarify'].includes(kind);
      const current=store.get('call',c.id);
      if(current?.jobId===j.id&&current.phase!=='ended')store.put('call',{...current,phase:'job-error',authRejected,retryPhase:j.previous==='draft-clarify'?'draft':(['chat','ticket','family-compose','draft'].includes(j.previous)?j.previous:null),jobId:null,speech:null,error:null,recordNonce:null,retryPresented:false});
      store.put('voice-job',{...j,status:'failed'});
    })).catch(()=>{
      // Persistence may also fail while recording an error. Never let this
      // detached task reject and terminate unrelated requests or calls.
      console.error('Voice job persistence failed; recovery required.');
    }).finally(()=>jobs.delete(j.id));
    jobs.set(j.id,work);
    transport.onJob?.(c.id,j.id,work);
    return c;
  }
  return async function voice(req,res){
    let encoded='';for await(const chunk of req){encoded+=chunk;if(encoded.length>32768){res.writeHead(413);return res.end();}}
    const data=Object.fromEntries(new URLSearchParams(encoded));
    const base=String(process.env.BASE_URL||'').replace(/\/$/,'');
    if(transport.authorize?!transport.authorize(req,data):(!base.startsWith('https://')||!validVoiceSignature(base+req.url,data,req.headers['x-twilio-signature'],process.env.TWILIO_AUTH_TOKEN))){res.writeHead(403);return res.end();}
    if(!(transport.callPattern||/^CA[a-f0-9]{32}$/i).test(data.CallSid||'')){res.writeHead(400);return res.end();}
    let c=store.get('call',data.CallSid),out='';
    const nonce=new URL(req.url,'http://localhost').searchParams;
    const gather=(text,digits=1)=>{c={...c,inputNonce:randomUUID()};return gatherXml(text,digits).replace('<Gather ',['login-code','login-pin','family-review','delivery-confirm','oversight-confirm'].includes(c.phase)?'<Gather clearDigits="true" ':'<Gather ').replace('action="/voice/step"',`action="/voice/step?input=${c.inputNonce}"`);};
    const loginUnavailable=()=>{
      console.error('VOICE_LOGIN_UNAVAILABLE');
      res.writeHead(503,{'Content-Type':'text/xml; charset=utf-8','Cache-Control':'no-store'});
      return res.end('<Response><Hangup/></Response>');
    };
    const endLogin=(text='')=>{c=save({...c,phase:'ended',code:null,inputNonce:null,recordNonce:null});return (text?say(text):'')+'<Hangup/>';};
    const record=(text,maxLength=180)=>{c={...c,inputNonce:randomUUID(),recordNonce:randomUUID()};return `<Gather numDigits="1" finishOnKey="" action="/voice/step?input=${c.inputNonce}" method="POST" timeout="1">${say(text)}</Gather><Record action="/voice/step?record=${c.recordNonce}" method="POST" maxLength="${maxLength}" timeout="5" finishOnKey="#" playBeep="true"/>${redirect()}`;};

    const familyMail=(uid,action='')=>{
      const items=store.list('message',uid).filter(m=>m.direction==='incoming');
      c={...c,phase:'family-inbox'};
      if(!items.length)return gather('אין תשובות חדשות. לחזרה הקישו 8.');
      let index=Math.max(0,items.findIndex(m=>m.id===c.familyReadMessage));
      let part=Number.isSafeInteger(c.familyReadPart)?Math.max(0,c.familyReadPart):0;
      const sections=m=>String(m.text||'').match(/[\s\S]{1,700}/g)||[''];
      if(action==='1'){
        if(part+1<sections(items[index]).length)part++;
        else if(index+1<items.length){index++;part=0;}
      }else if(action==='2'){
        if(part>0)part--;
        else if(index>0){index--;part=sections(items[index]).length-1;}
      }
      const message=items[index],parts=sections(message);part=Math.min(part,parts.length-1);
      const contact=typeof message.contactId==='string'?store.get('contact',message.contactId):null;
      c={...c,familyReadMessage:message.id,familyReadPart:part};
      const last=part===parts.length-1&&index===items.length-1;
      return gather((part===0?'הודעה מ'+(contact?.name||'המשפחה')+'. ':'')+parts[part]+(last?' סוף ההודעות. לשמיעה חוזרת 3.':' להמשך 1. לשמיעה חוזרת 3.')+' לקטע הקודם 2. לתפריט הראשי 8.');
    };
    try{
      if(!c){const entryPrompt=String(process.env.MIRKAM_ENTRY_PROMPT||'').trim().slice(0,500);c=store.create('call','voice',{id:data.CallSid,phase:entryPrompt?'entry':'login-code',entryPrompt,silence:0});}
      if(c.phase==='ended'){res.writeHead(200,{'Content-Type':'text/xml; charset=utf-8'});return res.end('<Response><Hangup/></Response>');}
      let digit=data.Digits||'';
      if(digit&&(!c.inputNonce||nonce.get('input')!==c.inputNonce)){out=c.phase==='entry'?endLogin():say('הבחירה אינה שייכת לשאלה הפעילה. נחזור לשאלה.')+redirect();res.writeHead(200,{'Content-Type':'text/xml; charset=utf-8'});return res.end('<Response>'+out+'</Response>');}
      if(data.RecordingUrl&&(!c.recordNonce||nonce.get('record')!==c.recordNonce)){out=say('ההקלטה אינה שייכת לשאלה הפעילה. העבודה נשמרה.')+redirect();res.writeHead(200,{'Content-Type':'text/xml; charset=utf-8'});return res.end('<Response>'+out+'</Response>');}
      if(digit)c=save({...c,inputNonce:null});if(data.RecordingUrl)c=save({...c,recordNonce:null});
      if(!digit&&!data.RecordingUrl&&c.phase!=='processing')c.silence++;
      else if(digit||data.RecordingUrl)c.silence=0;
      if(c.phase==='entry'){
        if(digit==='#'){
          c=save({...c,phase:'login-code',silence:0,inputNonce:null});
          out=gather('שלום, כאן מרקם ליין, עם עוזר בינה מלאכותית. טוב שאתם כאן. הקישו קוד משתמש, שש ספרות.',6);
        }else if(digit||c.entryPresented){out=endLogin();}
        else{
          c={...c,entryPresented:true};
          out=gather(c.entryPrompt).replace('finishOnKey="#"','finishOnKey=""').replace('timeout="12"','timeout="8"').replace(redirect(),'<Hangup/>');
        }
      }else if(c.phase.startsWith('login-')&&c.silence>2){out=endLogin('לא התקבלה הקשה במשך כמה ניסיונות. נסיים עכשיו, ואפשר להתקשר שוב כשהקודים מוכנים.');}
      else if(c.silence>5){out=say('לא התקבל קלט. העבודה שאושרה נשמרה. להתראות.')+'<Hangup/>';}
      else if(c.phase==='login-code'){
        if(/^\d{6}$/.test(digit)){c=save({...c,code:digit,phase:'login-pin'});out=gather('עכשיו הקישו את הקוד האישי, שש ספרות.',6);}
        else {
          if(digit)c=save({...c,inputErrors:(c.inputErrors||0)+1});
          out=c.inputErrors>=3?endLogin('לא הצלחנו להשלים את הכניסה. אפשר לפנות למשרד לעזרה.'):gather(c.silence>1||digit?'ננסה שוב בנחת. הקישו את קוד המשתמש, שש ספרות.':'שלום, כאן מרקם ליין, עם עוזר בינה מלאכותית. טוב שאתם כאן. הקישו קוד משתמש, שש ספרות.',6);
        }
      }else if(c.phase==='login-pin'){
        if(/^\d{6}$/.test(digit)){
          try{
            let authenticatedCall;
            service.identity.login(c.code,digit,'voice:'+data.CallSid,login=>{
              authenticatedCall=save({...c,token:login.token,code:null,userId:login.user.id,phase:'main',speech:`שלום ${login.user.name.split(/\s+/)[0]}, מה שלומך? אני כאן לעזור.`});
            });
            c=authenticatedCall;
            out=say('קטעי הדיבור שלכם בכל השלוחות מוקלטים ונשמרים לארבעה חודשים. בעלת המערכת יכולה להאזין להם לצורך טיפול ובקרה. הקודים המוקשים אינם מוקלטים.')+redirect();
          }catch(error){
            if(!['AUTH_INVALID','AUTH_LIMITED'].includes(error.code))throw error;
            c=save({...c,attempts:(c.attempts||0)+1,code:null,phase:'login-code'});
            out=c.attempts>=3?endLogin('לא הצלחנו להשלים את הכניסה. אפשר לפנות למשרד לעזרה.'):gather('פרטי הכניסה לא התאימו. הקישו שוב את קוד המשתמש, שש ספרות.',6);
          }
        }else{
          if(digit)c=save({...c,inputErrors:(c.inputErrors||0)+1});
          out=c.inputErrors>=3?endLogin('לא הצלחנו להשלים את הכניסה. אפשר לפנות למשרד לעזרה.'):gather('לא התקבל קוד מלא. זה בסדר, אפשר לנסות שוב בנחת. הקישו את כל שש הספרות של הקוד האישי. יש לכם שלושים שניות.',6);
        }
      }else{
        let user;try{user=service.identity.authenticate(c.token).user;}catch{c=save({...c,token:null,phase:'login-code',code:null});res.writeHead(200,{'Content-Type':'text/xml; charset=utf-8'});return res.end('<Response>'+say('הכניסה הסתיימה או שהחשבון אינו זמין. יש להתקשר מחדש או לפנות למשרד.')+'<Hangup/></Response>');}const uid=user.id,token=c.token,validate=()=>service.identity.authenticate(token);
        if(['delivery-channel','delivery-confirm'].includes(c.phase)&&(c.reviewCompleted!==true||c.reviewHash!==reviewHash(c.draftId,uid))){c=save({...c,phase:'draft',reviewHash:null,reviewCompleted:false,reviewIndex:0});digit='';}
        if(c.phase==='processing'&&['7','8'].includes(digit)){
          // Detach the call from this job. Already approved delivery may finish,
          // but its late result must not move the caller back into the old flow.
          c=save({...c,phase:'main',jobId:null,speech:null,error:null,recordNonce:null,messagePresented:null,deliveryPresented:null});
          out=digit==='7'?say('העבודה שאושרה נשמרה. להתראות.')+'<Hangup/>':redirect();
        }
        else if(c.phase==='processing'){
          c={...c,inputNonce:randomUUID()};
          out=`<Gather numDigits="1" finishOnKey="" timeout="1" action="/voice/step?input=${c.inputNonce}" method="POST">${c.processingNotified?'':say('רק רגע.')}</Gather>`+redirect();
          c={...c,processingNotified:true};
        }
        else if(digit==='7'){c=save({...c,phase:'main',draftId:null});out=say('העבודה שאושרה נשמרה. להתראות.')+'<Hangup/>';}
        else if(digit==='*'){out=gather('לשמירה ויציאה הקישו 7. לחזרה לתפריט הראשי 8. לעזרה 9. לדילוג על פרט רשות 0. בזמן הקלטה סולמית מסיימת את ההקלטה.');}
        else if(digit==='8'){c=save({...c,phase:'main',speech:null,error:null,ticketText:null,ticketPresented:false,recordNonce:null,messagePresented:null,deliveryPresented:null});out=redirect();}
        else if(c.phase==='job-error'){
          // Never replay a failed recording or an approved delivery automatically.
          if(c.authRejected){
            c=save({...c,phase:'main',authRejected:false,retryPhase:null,speech:'שירות העוזר אינו זמין כרגע. נחזור לתפריט הראשי.'});
            out=redirect();
          }else{
          const retry=['chat','ticket','family-compose','draft'].includes(c.retryPhase);
          if(digit==='1'&&retry&&c.retryPresented===true){c=save({...c,phase:c.retryPhase,retryPhase:null,silence:0});out=redirect();}
          else {c={...c,retryPresented:true};out=gather(retry?PROCESSING_FAILURE_PROMPT:DELIVERY_FAILURE_PROMPT);}
          }
        }
        else if(c.phase==='main'){
          const completion=c.speech;c={...c,speech:null};
          if(digit===(transport.oversightDigit||'6')&&user.oversight){c=save({...c,phase:'oversight'});out=redirect();}else {const b=BRANCHES.find(b=>b.digit===digit);if(b){c=save({...c,phase:'branch',branch:b.digit});out=redirect();}else out=gather(BRANCHES.map(b=>`${b.title}, הקישו ${b.digit}`).join('. ')+(user.oversight?'. לפיקוח הקישו '+(transport.oversightDigit||'6')+'.':''));}
          if(completion)out=out.includes('<Gather')?out.replace(/(<Say[^>]*>)/,match=>match+escape(completion)+' '):say(completion)+out;
        }else if(c.phase==='oversight'){
          service.oversight.require(uid);
          if(digit==='1'){const s=service.oversight.summary(uid);out=say(`חשבונות: ${s.accounts}. פעילים: ${s.active}. פניות: ${s.tickets}. בקשות בינה מלאכותית: ${s.aiRequests}. תשלומים מאומתים: ${s.paymentsAgorot/100} שקלים. עלות ספקי השירות בפועל עדיין אינה מסונכרנת. הגדרות בינה מלאכותית: ${s.aiConfigured?'קיימות':'חסרות'}. הגדרות מייל: ${s.emailConfigured?'קיימות':'חסרות'}.`)+gather('לחזרה לתפריט הראשי 8.');}
          else if(['2','3','4','5'].includes(digit)){c=save({...c,phase:'oversight-user',oversightAction:digit});out=gather('הקישו קוד משתמש בן שש ספרות.',6);}
          else out=gather('מצב שירות, שימוש ותשלומים 1. שיחות משתמש 2. מסמכי משתמש 3. חסימת משתמש 4. הסרת חסימה 5.');
        }else if(c.phase==='oversight-user'){
          service.oversight.require(uid);
          if(!/^\d{6}$/.test(digit))out=gather('הקישו קוד משתמש בן שש ספרות.',6);
          else {const target=service.oversight.target(uid,digit);c=save({...c,oversightCode:digit,phase:['4','5'].includes(c.oversightAction)?'oversight-confirm':'oversight-read',oversightPage:0});out=say('חשבון '+target.name)+redirect();}
        }else if(c.phase==='oversight-confirm'){
          const target=service.oversight.target(uid,c.oversightCode);
          if(digit==='1'&&c.oversightPresented===target.id){service.oversight.suspend(uid,c.oversightCode,c.oversightAction==='5');c=save({...c,phase:'oversight',oversightPresented:null});out=say('מצב החשבון עודכן.')+redirect();}
          else{c=save({...c,oversightPresented:target.id});out=gather(`${c.oversightAction==='4'?'לחסום':'להפעיל'} את החשבון של ${target.name}? לאישור 1. לביטול וחזרה 8.`);}
        }else if(c.phase==='oversight-read'){
          const items=service.oversight.read(uid,c.oversightCode,c.oversightAction==='2'?'conversation':'draft');
          const text=items.map(x=>c.oversightAction==='2'?x.name+'. '+x.messages.map(m=>(m.role==='user'?'משתמש: ':'עוזר: ')+m.text).join('. '):Object.values(x.answers||{}).join('. ')).join('. מסמך או שיחה נוספים. ')||'אין פריטים שמורים.';
          const parts=text.match(/[\s\S]{1,600}/g)||[];let page=c.oversightPage||0;if(digit==='1')page=Math.min(page+1,parts.length-1);if(digit==='2')page=Math.max(page-1,0);c=save({...c,oversightPage:page});out=say(parts[page])+gather(`קטע ${page+1} מתוך ${parts.length}. לקטע הבא 1. לקודם 2. לחזרה 8.`);
        }else if(c.phase==='branch'){
          const b=BRANCHES.find(b=>b.digit===c.branch);
          if(!digit)out=gather(b.children.map(s=>`${s.title}, הקישו ${s.digit}`).join('. '));
          else if(b.digit==='1'&&['1','2'].includes(digit)&&service.membership(uid).status==='expired'){
            out=gather('המינוי אינו פעיל כרגע. לחידוש פנו למשרד החברה. לחזרה לתפריט הראשי הקישו שמונה.');
          }
          else if(b.digit==='1'&&['1','2'].includes(digit)){const d=service.createDraft(uid,digit==='1');c=save({...c,draftId:d.id,phase:'draft',courtPage:0,reviewIndex:0,reviewHash:null});out=redirect();}
          else if(b.digit==='2'&&digit==='1'){c=save({...c,phase:'draft-list',listPage:0});out=redirect();}
          else if(b.digit==='2'&&['2','3'].includes(digit)){const items=store.list(digit==='2'?'version':'delivery',uid);out=say(items.length?items.slice(0,8).map((v,i)=>`${i+1}. ${digit==='2'?'גרסת מסמך':deliveryStatus(v.status)}. ${new Date(v.createdAt).toLocaleDateString('he-IL')}`).join('. '):'אין פריטים שמורים.')+gather('לחזרה לתפריט הראשי הקישו 8.');}
          else if((b.digit==='3'||(b.digit==='4'&&digit==='1')||(b.digit==='5'&&digit==='3'))&&service.membership(uid).status==='expired'){
            out=gather('המינוי אינו פעיל כרגע. לחידוש פנו למשרד החברה. לחזרה לתפריט הראשי הקישו שמונה.');
          }
          else if(b.digit==='3'){if(digit==='1'){const conv=service.newConversation(uid,'שיחה '+new Date().toLocaleDateString('he-IL'));c=save({...c,conversationId:conv.id,phase:'chat'});out=redirect();}else if(digit==='2'){c=save({...c,phase:'conversation-list',listPage:0});out=redirect();}else out=redirect();}
          else if(b.digit==='4'&&digit==='1'){
            if(!service.contacts(uid).length)out=gather('עדיין אין אנשי קשר מאושרים. כדי לבקש מהמשרד להוסיף איש קשר, חזרו לתפריט בשמונה, הקישו חמש ואז שלוש.');
            else{c=save({...c,phase:'contact-list',listPage:0,shownItems:null,messageId:null,messagePresented:null});out=redirect();}
          }
          else if(b.digit==='4'&&digit==='2'){c={...c,familyReadMessage:null,familyReadPart:0};out=familyMail(uid);}
          else if(b.digit==='4'&&digit==='3'){out=gather((service.contacts(uid).map(x=>x.name).join('. ')||'אין אנשי קשר מאושרים. אפשר לפנות למשרד.')+ ' לחזרה הקישו 8.');}
          else if(b.digit==='5'&&digit==='1'){out=gather((store.list('announcement','all').filter(a=>a.active).map(a=>a.text).join('. ')||'אין הודעות חדשות.')+ ' לחזרה הקישו 8.');}
          else if(b.digit==='5'&&digit==='2'){out=membershipSpeech(service,uid)+gather('לחזרה הקישו 8.');}
          else if(b.digit==='5'&&digit==='3'){c=save({...c,phase:'ticket',ticketText:null,ticketPresented:false});out=redirect();}else out=redirect();
        }else if(c.phase==='family-inbox'){out=familyMail(uid,digit);
        }else if(['draft-list','conversation-list','contact-list'].includes(c.phase)){
          const items=c.phase==='draft-list'?store.list('draft',uid).filter(d=>!['sending','archived','delivery-unknown'].includes(d.stage)):c.phase==='conversation-list'?store.list('conversation',uid):service.contacts(uid);
          const pages=Math.max(1,Math.ceil(items.length/6));let page=Math.min(c.listPage||0,pages-1);
          if(digit==='0')page=(page+1)%pages;
          c=save({...c,listPage:page});const visible=items.slice(page*6,page*6+6);
          const index=/^[1-6]$/.test(digit)?Number(digit)-1:-1;
          const shownItems=visible.map(x=>x.id+'@'+x.revision);
          const stale=index>=0&&c.shownItems?.[index]!==shownItems[index];
          const chosen=!stale&&visible[index];
          if(chosen){
            let next;
            if(c.phase==='draft-list')next={draftId:chosen.id,phase:'draft',reviewIndex:0,reviewHash:null,reviewCompleted:false,presentedReview:null,courtPage:0};
            else if(c.phase==='conversation-list')next={conversationId:chosen.id,phase:'chat',speech:null};
            else{
              const draft=store.list('message',uid).find(m=>m.direction==='outgoing'&&['review','approved'].includes(m.status)&&m.contactId===chosen.id&&m.contactRevision===chosen.revision);
              next={contactId:chosen.id,contactRevision:chosen.revision,phase:draft?'family-review':'family-compose',messageId:draft?.id||null,messagePresented:null,mailPart:0,speech:null};
            }
            c=save({...c,...next,shownItems:null});out=redirect();
          }else{
            c=save({...c,shownItems});
            const intro=(stale?'הרשימה השתנתה. בחרו שוב. ':'')+(c.phase==='contact-list'?'למי לשלוח מייל? ':'');
            out=items.length?gather(intro+visible.map((x,i)=>`${x.name||x.answers?.subject||'טיוטה שמורה'}, הקישו ${i+1}`).join('. ')+(pages>1?`. עמוד ${page+1} מתוך ${pages}. לרשימה הבאה הקישו 0.`:'')+' לחזרה 8. לשמירה ויציאה 7.'):say('אין פריטים שמורים.')+gather('לחזרה הקישו 8.');
          }
        }else if(c.phase==='draft-edit'){
          const d=service.draft(c.draftId,uid);
          if(d.stage!=='review'||d.revision!==c.editRevision||reviewHash(d.id,uid)!==c.reviewHash){
            c=save({...c,phase:'draft',reviewHash:null,reviewCompleted:false,presentedReview:null});
            out=say('הטיוטה השתנתה. נחזור לנוסח העדכני.')+redirect();
          }else if(digit==='9'){
            c=save({...c,phase:'draft',presentedReview:null});out=redirect();
          }else{
            const page=digit==='0'?(c.editPage+1)%Math.ceil(TOPICS.length/5):c.editPage;
            const items=TOPICS.slice(page*5,page*5+5);
            const selected=c.editPresented===page&&/^[1-5]$/.test(digit)?items[Number(digit)-1]:null;
            if(selected){
              service.edit(d.id,uid,selected.key,d.revision);
              c=save({...c,phase:'draft',reviewHash:null,reviewIndex:0,presentedReview:null,editPresented:null});
              out=redirect();
            }else{
              c=save({...c,editPage:page,editPresented:page});
              out=gather('איזה פרט לתקן? '+items.map((t,i)=>editLabels[t.key]+' להקיש '+(i+1)).join(', ')+', לעוד פרטים הקישו אפס, לחזרה להקראה בלי שינוי הקישו תשע.');
            }
          }
        }else if(c.phase==='draft'){
          const d=service.viewDraft(c.draftId,uid);
          if(d.stage==='profile'){if(digit==='1'){service.confirmProfile(d.id,uid,d.revision);out=redirect();}else out=gather(`שם: ${user.name}. מספר זהות: ${user.identity.split('').join(' ')}. מספר אסיר: ${user.prisonerNumber}. בית סוהר: ${user.prison}. לאישור הפרטים הקישו 1. לתיקון דרך המשרד הקישו 8.`);}
          else if(d.stage==='court'){
            const targets=service.destinations().filter(t=>t.prisons.includes(user.prison)),pages=Math.max(1,Math.ceil(targets.length/6));
            let page=Math.min(c.courtPage||0,pages-1);if(digit==='0')page=(page+1)%pages;
            c=save({...c,courtPage:page});const visible=targets.slice(page*6,page*6+6),target=/^[1-6]$/.test(digit)?visible[Number(digit)-1]:null;
            if(target){service.chooseCourt(d.id,uid,target.id,d.revision);out=redirect();}
            else out=targets.length?gather(visible.map((t,i)=>`${t.name}, הקישו ${i+1}`).join('. ')+(pages>1?`. עמוד ${page+1} מתוך ${pages}. לרשימה הבאה 0.`:'')+' לחזרה 8. לשמירה ויציאה 7.'):say('התאמת בית המשפט עדיין לא אומתה במשרד. הטיוטה נשמרה.')+gather('לחזרה הקישו 8.');
          }
          else if(d.stage==='dialogue'){
            if(digit==='0'&&d.editing){service.cancelEdit(d.id,uid,d.revision);out=redirect();}
            else if(digit==='0'){service.skip(d.id,uid,d.revision);out=redirect();}
            else if(digit==='9'){c=job(c,'coach',async()=>{const result=await service.coach(d.id,uid,'',validate);return {phase:'draft',speech:result.helper};});out=redirect();}
            else if(data.RecordingUrl){const recordingId=data.RecordingSid||data.RecordingUrl;if(c.lastRecording===recordingId)out=redirect();else{c=save({...c,lastRecording:recordingId});c=job(c,'transcribe',async()=>{retain(uid,recordingId);const text=await service.withAIUsage(uid,()=>transcribe(data.RecordingUrl));validate();await service.answerWithCoach(d.id,uid,text,d.revision,validate);return {phase:'draft'};});out=redirect();}}
            else {c={...c,inputNonce:randomUUID(),recordNonce:randomUUID()};out=`<Gather numDigits="1" action="/voice/step?input=${c.inputNonce}" timeout="4">${say((c.speech||'')+d.question+' לעזרה 9, '+(d.editing?'לביטול התיקון ושמירת הנוסח הקודם הקישו אפס':'לדילוג על שדה רשות 0')+', לשמירה ויציאה 7. להקלטה המתינו לצליל. סולמית מסיימת.')}</Gather><Record action="/voice/step?record=${c.recordNonce}" method="POST" maxLength="180" timeout="5" finishOnKey="#" playBeep="true"/>${redirect()}`;}
          }else if(d.stage==='answer-review'){
            if(digit==='0'&&d.editing){service.cancelEdit(d.id,uid,d.revision);out=redirect();}
            else if(['1','2'].includes(digit)){service.confirmAnswer(d.id,uid,digit==='1',d.revision);out=redirect();}
            else if(digit==='4'){c=job(c,'coach',async()=>{const result=await service.coach(d.id,uid,'',validate);return {phase:'draft',speech:result.helper};});out=redirect();}
            else if(digit==='6'){service.restore(d.id,uid,d.revision);out=redirect();}
            else if(digit==='5'){c=save({...c,phase:'draft-clarify'});out=record('אמרו את ההשלמה. סיימו בסולמית.',120);}
            else {
              const notice=transport.authorize?(d.helper?.startsWith('ההפניה המשפטית שמסרתם לא נבדקה')?'ההפניה המשפטית לא נבדקה. ':c.speech||''):d.helper||'';
              c={...c,speech:null};
              out=gather(`${notice} ${d.pending.aiProposal?'הצעת ניסוח, בדקו לפני אישור':'שמעתי'}: ${d.pending.text}. לאישור 1, להקלטה מחדש 2, לשמוע שוב 3, להצעת ניסוח 4, להוספת פרט 5, לחזרה למקור 6.${d.editing?" לביטול התיקון הקישו אפס.":""}`);
            }
          }else if(d.stage==='review'){
            const currentReviewHash=reviewHash(d.id,uid);
            if(c.reviewHash!==currentReviewHash)c=save({...c,reviewHash:currentReviewHash,reviewCompleted:false,reviewIndex:0,presentedReview:null});
            const text=service.package(d.id,uid).map(x=>x.text).join('\n'),parts=reviewSegments(text),index=Math.min(c.reviewIndex||0,parts.length-1);
            if(digit==='2'&&c.presentedReview===index){
              c=save({...c,phase:'draft-edit',editRevision:d.revision,editPage:0,editPresented:null,reviewCompleted:false,nonce:null,deliveryPresented:null});
              out=redirect();
            }else if(digit==='4'&&index>0&&c.presentedReview===index){
              c=save({...c,reviewIndex:index-1,presentedReview:null});out=redirect();
            }else if(digit==='1'&&c.presentedReview===index){c=save({...c,reviewIndex:index+1,presentedReview:null});if(index===parts.length-1){c=save({...c,phase:'delivery-channel',reviewCompleted:true});}out=redirect();}
            else{c=save({...c,presentedReview:index});out=gather(parts[index]+(index===parts.length-1?(transport.draftOnly?' לסיום ההקראה הקישו אחת.':' הסתיימה ההקראה. לאישור החבילה ובחירת ערוץ הקישו 1.'):' להמשך הקישו 1.')+' לתיקון פרט הקישו 2, לשמיעה חוזרת 3.'+(index?' לקטע הקודם 4.':''));}
          }else out=say('המסמך שמור. מצב המשלוח ייבדק במשרד.')+gather('לחזרה הקישו 8.');
        }else if(c.phase==='draft-clarify'){
          if(data.RecordingUrl){const d=service.draft(c.draftId,uid);c=job(c,'clarify',async()=>{retain(uid,data.RecordingSid||data.RecordingUrl);const text=await service.withAIUsage(uid,()=>transcribe(data.RecordingUrl));validate();await service.clarify(d.id,uid,text,d.revision,validate);return {phase:'draft'};});out=redirect();}
          else{c=save({...c,phase:'draft'});out=redirect();}
        }else if(['delivery-channel','delivery-confirm'].includes(c.phase)&&digit==='9'){
          c=save({...c,phase:'draft',reviewIndex:0,presentedReview:null,reviewCompleted:false,deliveryPresented:null,nonce:null});
          out=redirect();
        }else if(c.phase==='delivery-channel'){
          const channel={1:'email',2:'fax'}[digit];if(channel){const d=service.draft(c.draftId,uid),offered=service.offer(d.id,uid,d.court.id,channel,d.revision);c=save({...c,phase:'delivery-confirm',nonce:offered.approval.nonce});out=redirect();}else out=gather('לשליחה במייל הקישו 1. בפקס 2. להקראה ותיקון 9.');
        }else if(c.phase==='delivery-confirm'){
          const d=service.draft(c.draftId,uid),target=service.destination(d.approval.targetId);
          if(digit==='1'&&c.deliveryPresented===c.nonce){const approved=service.approve(d.id,uid,c.nonce,true,d.revision);c=job(c,'delivery',async()=>{const result=await service.send(d.id,uid,approved.revision);return {phase:'main',speech:deliveryStatus(result.status)};});out=redirect();}
          else{c=save({...c,deliveryPresented:c.nonce});out=gather(`החבילה תישלח אל ${target.name}. ${d.approval.channel==='fax'?'בפקס למספר '+String(target.fax).split('').join(' '):'במייל לכתובת '+String(target.email).split('').join(' ')}. לאישור ושליחה הקישו 1. להקראה ותיקון 9. לחזרה בלי שליחה 8.`);}
        }else if(['chat','family-compose','ticket'].includes(c.phase)){
          if(data.RecordingUrl){const phase=c.phase,turn=c;c=job(c,'transcribe',async()=>{const providerId=data.RecordingSid||data.RecordingUrl;retain(uid,providerId,{kind:phase,callId:c.id});const text=await service.withAIUsage(uid,()=>transcribe(data.RecordingUrl));validate();
            if(phase==='chat'&&transport.chatVoiceExit?.(c.id)&&
              /^(?:חזרה לתפריט|חזור לתפריט|תחזור לתפריט|חזרי לתפריט|חזרה לתפריט הראשי|תפריט ראשי)$/u.test(String(text).replace(/[.,!?״"׳]+/gu,'').replace(/\s+/gu,' ').trim()))
              return {phase:'main',speech:null,conversationId:null};
            if(phase==='chat'&&transport.chatVoiceExit?.(c.id)){
              const spoken=String(text).normalize('NFKC').replace(/[\u0591-\u05bd\u05bf\u05c1\u05c2\u05c7]/gu,'').replace(/\s+/gu,' ').trim();
              const rename=spoken.match(/^(?:ליין[, ]+)?(?:(?:קרא|קראי|תקרא|תקראי) לשיחה(?: הזאת| הזו| שלנו)?(?: בשם)?|(?:שמור|שמרי|תשמור|תשמרי)(?: את השיחה(?: הזאת| הזו| שלנו)?)? בשם|(?:שנה|שני|תשנה) את שם השיחה ל)(?:[ ,:]+|$)(.*)$/u);
              if(rename){
                const name=rename[1].replace(/^[״"']+|[״"'.,!?]+$/gu,'').trim();
                const respond=speech=>({phase:'chat',speech});
                if(!/^[א-תa-zA-Z0-9][א-תa-zA-Z0-9 ]{0,49}$/u.test(name))
                  return respond('בחרו שם קצר במילים או בספרות. למשל, שמור בשם לימודי אנגלית.');
                return store.atomic(()=>{
                  service.requireService(uid);
                  const live=store.get('call',c.id);
                  if(!live||live.phase!=='processing'||live.jobId!==c.jobId||live.conversationId!==turn.conversationId||live.token!==token)throw Error();
                  const conv=store.owned('conversation',c.conversationId,uid);
                  if(store.list('conversation',uid).some(x=>x.id!==conv.id&&x.name.toLowerCase()===name.toLowerCase()))
                    return respond('כבר יש לכם שיחה בשם הזה. בחרו שם אחר.');
                  store.put('conversation',{...conv,name},conv.revision);
                  return respond('השיחה נשמרה בשם '+name+'. להמשך בפעם הבאה הקישו שלוש ואז שתיים.');
                });
              }
            }
            if(phase==='chat'){const conv=store.owned('conversation',c.conversationId,uid),r=await service.chat(conv.id,uid,text,conv.revision,validate,{channel:'telephone'});return {phase:'chat',speech:r.messages.at(-1).text};}
            if(phase==='ticket')return {phase:'ticket-review',ticketText:text,ticketPresented:false};
            const contact=store.owned('contact',c.contactId,uid);
            if(contact.revision!==c.contactRevision||!contact.active||!contact.approved)
              return {phase:'main',speech:'פרטי איש הקשר השתנו. ההודעה לא נשלחה.'};
            const message=store.atomic(()=>{
              const created=service.compose(uid,c.contactId,text);
              if(c.messageId){
                const old=store.owned('message',c.messageId,uid);
                if(old.status!=='review'||old.contactId!==c.contactId||old.revision!==c.editMessageRevision)throw Error();
                store.put('message',{...old,status:'replaced'},old.revision);
              }
              return created;
            });
            return {phase:'family-review',messageId:message.id,messagePresented:null,mailPart:0};});out=redirect();}
          else {const completion=c.speech;c={...c,speech:null};out=record(completion|| (c.phase==='chat'?'אני כאן. מה תרצו לשאול?':c.phase==='ticket'?'ספרו מה תרצו להעביר למשרד.':'מה תרצו לכתוב למשפחה? בסיום הקישו סולמית. נשמיע את הנוסח לבדיקה לפני השליחה.'));}
        }else if(c.phase==='ticket-review'){
          if(digit==='1'&&c.ticketPresented&&c.ticketText){
            c=store.atomic(()=>{
              service.ticket(uid,c.ticketText);
              return save({...c,phase:'main',ticketText:null,ticketPresented:false,speech:'הפנייה נשמרה למשרד.'});
            });
            out=redirect();
          }else if(digit==='2'){
            c=save({...c,phase:'ticket',ticketText:null,ticketPresented:false});out=redirect();
          }else{
            c=save({...c,ticketPresented:true});
            out=gather('הפנייה למשרד, '+c.ticketText+', לאישור הקישו אחת, להקלטה מחדש שתיים, לביטול שמונה.');
          }
        }else if(c.phase==='family-review'){
          const m=store.owned('message',c.messageId,uid),contact=store.owned('contact',m.contactId,uid);
          const canSend=service.membership(uid).status!=='expired'&&(transport.familyDelivery?transport.familyDelivery(uid):true);
          const parts=reviewSegments(m.text),stamp=m.id+'@'+m.revision;
          let part=c.messagePresented===stamp?Math.min(c.mailPart||0,parts.length-1):0;
          if(!contact.active||!contact.approved||contact.revision!==m.contactRevision||m.contactId!==c.contactId||!['review','approved'].includes(m.status)||m.direction!=='outgoing'){
            c=save({...c,phase:'main',messagePresented:null,speech:'פרטי ההודעה השתנו. לא בוצעה שליחה נוספת.'});out=redirect();
          }else if(digit==='1'&&c.messagePresented===stamp&&part===parts.length-1&&canSend&&c.mailOffered){
            const approved=m.status==='approved'?m:service.approveMessage(m.id,uid,true,m.revision);
            c=job(c,'family-mail',async()=>{
              validate();
              if(transport.familyDelivery&&!transport.familyDelivery(uid))throw Error('השליחה אינה זמינה כרגע.');
              await service.sendMessage(approved.id,uid,approved.revision);
              return {phase:'main',messagePresented:null,speech:'שרת המייל קיבל את ההודעה. זו אינה הוכחת קריאה.'};
            });out=redirect();
          }else if(digit==='2'&&m.status==='review'&&c.messagePresented===stamp){
            c=save({...c,phase:'family-compose',editMessageRevision:m.revision,messagePresented:null,speech:null});out=redirect();
          }else{
            if(digit==='1'&&c.messagePresented===stamp&&part<parts.length-1)part++;
            const last=part===parts.length-1;
            c=save({...c,messagePresented:stamp,mailPart:part,mailOffered:last&&canSend});
            const action=!last?'להמשך הקישו אחת':canSend?(m.status==='approved'?`לשליחת ההודעה שאושרה אל ${contact.name} הקישו אחת`:`לאישור ושליחה אל ${contact.name} הקישו אחת`):'הטיוטה נשמרה, השליחה אינה זמינה כרגע';
            out=gather(`מייל עבור ${contact.name}, ${parts[part]}, ${action}, ${m.status==='review'?'להקלטה מחדש שתיים, ':''}לשמיעה חוזרת שלוש, לשמירה בלי שליחה שמונה.`);
          }
        }else{c=save({...c,phase:'main'});out=redirect();}
        if(c.error){out=say(c.error)+out;c=save({...c,error:null});}
      }
    }catch(e){
      // Fail closed on technical entry errors; the bridge ends a failed HTTP
      // step. Do not speak internal errors or count them as wrong credentials.
      if(!c||c.phase.startsWith('login-')||c.phase==='entry')return loginUnavailable();
      out=say(transport.authorize?'לא הצלחנו להשלים את הפעולה כעת.':e.message)+gather('אפשר לחזור לתפריט הראשי בהקשה על 8, או לשמור ולצאת בהקשה על 7.');}
    if(c){try{save(c);}catch{
      // Never issue a login question whose nonce was not persisted.
      if(c.phase.startsWith('login-')||c.phase==='entry')return loginUnavailable();
      // Another event won the revision; do not overwrite it.
    }}
    res.writeHead(200,{'Content-Type':'text/xml; charset=utf-8'});res.end('<Response>'+out+'</Response>');
  };
}
