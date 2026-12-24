// Read-only by default. Member recording and delivery require separate server-side flags.
import {createHash,randomBytes} from 'node:crypto';
import {createVoice} from './voice.js';

import {phoneMenu,requestDirect} from './phonebook.js';
import {BRANCHES} from './workflow.js';

// Use the same permissions to announce and dispatch read-only member actions.
const readOnly=(branch,digit)=>['2','4'].includes(branch)?['2','3'].includes(digit):
  branch==='5'&&['1','2'].includes(digit);
// Spell out only keypad instructions. Never rewrite numbers inside a message.
const keyNames=['אפס','אחת','שתיים','שלוש','ארבע','חמש','שש','שבע','שמונה','תשע'];
const menuChoices=items=>items.map(item=>
  item.title.replace(/ AI$/, ' איי איי')+', הקישו '+keyNames[item.digit]);
const field=()=> 'ML'+randomBytes(10).toString('hex');
const stop='go_to_folder=hangup';
const interrupted='id_list_message=t-השיחה הסתיימה&'+stop;
const greetingText='ברוכים הבאים למרקם ליין';
const codeText='לכניסה, הקישו את שש הספרות של קוד המשתמש';
const helpText='להצטרפות או לעזרה בכניסה, הקישו תשע וסולמית';
const accountHelp=['לפתיחת חשבון פנו למשרד החברה, בעצמכם או באמצעות בן משפחה',
  'לאחר ההרשמה תקבלו קוד משתמש וקוד אישי',
  'אם שכחתם את הקוד האישי, המשרד יוכל לאפס אותו לאחר זיהוי'];
const roots=/^YM[a-f0-9]{32}$/;
const clean=s=>s.replace(/&(?:amp|quot|apos|lt|gt|#39);/g,' ')
  .replace(/\*/g,' כוכבית ').replace(/#/g,' סולמית ')
  .replace(/[^א-תa-zA-Z0-9 ,?!]/gu,' ').replace(/\s+/g,' ').trim();
const words=xml=>[...xml.matchAll(/<Say[^>]*>([^<]*)<\/Say>/g)].map(m=>clean(m[1])).join(', ');
const fail=()=>{throw Error('Line check stopped');};
const maxWav=6*1024*1024;

function audioConfig(){
  const dir=process.env.YEMOT_LINE_AUDIO_DIR, token=process.env.YEMOT_LINE_AUDIO_TOKEN;
  if(!/^\/[1-9]\d{0,5}(?:\/\d{1,6})*$/.test(dir||'') ||
     !/^[a-zA-Z0-9_.=-]{25,512}$/.test(token||'') ||
     [process.env.YEMOT_MEMBER_MENU_TOKEN,process.env.YEMOT_LINE_TOKEN,process.env.YEMOT_API_TOKEN,process.env.YEMOT_BRIDGE_TOKEN,
      process.env.YEMOT_PILOT_TOKEN,process.env.VOICE_ELEMENTS_BRIDGE_TOKEN].includes(token))return;
  return {dir,token};
}

// Only fetch a file whose complete path was generated locally for this prompt.
async function download(path,token){
  const r=await fetch('https://www.call2all.co.il/ym/api/DownloadFile',{
    method:'POST',redirect:'error',signal:AbortSignal.timeout(6500),
    headers:{Authorization:token},body:new URLSearchParams({path})});
  if(!r.ok||!r.body||Number(r.headers.get('content-length'))>maxWav)fail();
  const chunks=[];let size=0;
  for await(const chunk of r.body){
    size+=chunk.length;
    if(size>maxWav)fail();
    chunks.push(chunk);
  }
  return Buffer.concat(chunks,size);
}

export function createYemotLine(service,{now=Date.now,getAudio=download,workflows=process.env.YEMOT_MEMBER_WORKFLOWS==='yes'&&!!process.env.OPENAI_API_KEY,delivery=process.env.YEMOT_MEMBER_DELIVERY==='yes'}={}){
  // Deployment must opt in separately to capture and delivery. Never accept flags from a caller.
  // Admission is per process and includes callers still entering their PIN.
  const configured=process.env.YEMOT_MAX_ACTIVE_CALLS;
  const memberLimit=configured===undefined?4:/^[1-8]$/.test(configured)?Number(configured):2;
  let capacityRejects=0,admitted=0,lastRejectedAt=null,lastAdmittedAt=null;
  const startedAt=now();
  let lastExit=null;
  function activity(){
    const stages={},users=new Set(),stamp=now();
    let count=0,exit=lastExit;
    for(const s of active.values()){
      if(s.closed)continue;
      // Expired sessions disappear from the count before the next purge.
      if(s.until<=stamp){
        if(!exit||s.until>exit.at)exit={at:s.until,reason:'expired'};
        continue;
      }
      count++;
      const c=call(s.id);
      const signedIn=s.member&&s.uid&&c?.token&&c.userId===s.uid;
      if(signedIn)users.add(s.uid);
      const phase=c?.phase||'';
      const stage=!s.member?'test':!signedIn?'login':
        s.mode==='audio'?'record':s.mode==='downloading'?'upload':
        phase==='processing'||s.mode==='waiting'?'processing':
        s.mode==='phonebook'?'phonebook':phase==='main'?'menu':
        phase.startsWith('oversight')?'oversight':
        phase.startsWith('ticket')?'ticket':phase.startsWith('draft')?'document':
        phase.startsWith('delivery')?'delivery':phase==='chat'||phase==='conversation-list'?'chat':
        phase.startsWith('family')||phase==='contact-list'?'mail':
        phase==='branch'?({'1':'court','2':'document','3':'chat','4':'mail','5':'service'}[c.branch]||'menu'):'other';
      stages[stage]=(stages[stage]||0)+1;
    }
    return {active:count,users:users.size,limit:memberConfigured()?memberLimit:2,stages,
      admitted,rejected:capacityRejects,lastRejectedAt,lastAdmittedAt,startedAt,lastExit:exit};
  }
  const interactive=workflows===true&&!!audioConfig()&&typeof service.providers.transcribe==='function';
  const pilot=process.env.YEMOT_AUDIO_PILOT_CODE;
  const subscribed=u=>u.membership==='free'||u.paidUntil>Date.now()||u.trialUntil>Date.now();
  const combined=u=>u.oversight===true&&u.combinedLine===true&&subscribed(u);
  const oversightPhases=new Set(['oversight','oversight-user','oversight-read','oversight-confirm']);
  const scoped=/^\d{6}$/.test(pilot||'');
  function settings(){
    const saved=store.get('line-access','owner');
    const same=scoped&&saved?.pilot===pilot;
    return {revision:saved?.revision||0,members:same&&saved.members===true,
      mail:scoped&&(same&&typeof saved.mail==='boolean'?saved.mail:process.env.YEMOT_PILOT_FAMILY_MAIL==='yes')};
  }
  function memberConfigured(){
    const e=process.env,key=e.YEMOT_MEMBER_MENU_TOKEN;
    return e.YEMOT_MEMBER_MENU_ENABLED==='yes'&&/^[a-f0-9]{64}$/.test(key||'')&&
      e.YEMOT_LINE_TEST_ENABLED!=='yes'&&!e.YEMOT_LINE_TEST_USER_ID&&!e.MIRKAM_ENTRY_PROMPT?.trim()&&
      ![e.YEMOT_LINE_TOKEN,e.YEMOT_LINE_AUDIO_TOKEN,e.YEMOT_PILOT_TOKEN,e.YEMOT_BRIDGE_TOKEN,e.YEMOT_API_TOKEN,e.VOICE_ELEMENTS_BRIDGE_TOKEN,e.MIRKAM_ADMIN_TOKEN].includes(key);
  }
  function overview(){
    const policy=settings(),member=memberConfigured(),audio=member&&interactive;
    const activeUsers=store.list('user').filter(u=>u.active&&subscribed(u));
    const users=activeUsers.filter(u=>!u.oversight);
    const primary=users.find(u=>u.code===pilot),regular=users.filter(u=>u!==primary);
    const prisons=new Set(service.destinations().flatMap(t=>t.prisons||[]));
    const grant=store.get('voice-test','single');
    const extra=regular.find(u=>grant?.userId===u.id&&grant.pilot===pilot&&grant.until>now());
    return {policy,scoped,member,audio,activity:activity(),
      capacity:{active:active.size,limit:member?memberLimit:2,rejected:capacityRejects},
      regular:regular.length,regularAudio:audio&&(pilot===undefined||policy.members),
      missingCourt:regular.filter(u=>!prisons.has(u.prison)).length,
      pilotId:primary?.id,extraId:extra?.id,pilotCourt:!!primary&&prisons.has(primary.prison),
      pilotContact:!!primary&&service.contacts(primary.id).length>0,
      pilotMail:!!(primary&&audio&&mailReady(primary.id)),smtp:!!service.providers.supports?.('email'),
      petitionFax:!!(send&&service.providers.supports?.('fax')),petitionEmail:!!(send&&service.providers.supports?.('email')),
      combinedCount:activeUsers.filter(combined).length,
      vip:activeUsers.some(u=>(!u.oversight||combined(u))&&phoneMenu(service,u.id))};
  }
  function regularSpeech(user){
    const grant=store.get('voice-test','single');
    if(combined(user))return true;
    return scoped&&subscribed(user)&&(settings().members||
      (grant?.userId===user.id&&grant.pilot===pilot&&grant.until>now()));
  }
  function memberMail(user){
    if(!scoped||!user||user.code===pilot)return null;
    const grant=store.get('member-mail',user.id);
    const enabled=grant?.pilot===pilot&&grant.enabled===true;
    const reason=user.oversight&&!combined(user)?'פיקוח טלפוני פעיל. חשבון פיקוח אינו יכול להשתמש בקו המנויים':
      !user.active?'החשבון חסום':!subscribed(user)?'נדרש מינוי פעיל':
      !interactive||!memberConfigured()||!regularSpeech(user)?'נדרש אישור דיבור בתוקף':
      !service.contacts(user.id).length?'נדרש איש קשר מאושר':
      typeof service.providers.familyMail!=='function'||service.providers.supports?.('email')!==true?'שירות המייל אינו מוגדר':'';
    return {enabled,reason,revision:grant?.revision||0};
  }
  function configureMemberMail(data,actor){
    if(!scoped||typeof data.userId!=='string'||typeof data.enable!=='boolean'||data.confirmed!==true)
      throw Error('נדרש אישור מפורש למנוי.');
    return store.atomic(()=>{
      const user=store.get('user',data.userId);
      const current=memberMail(user);
      if(!current||data.revision!==current.revision)throw Error('יש לרענן את תיק המשתמש.');
      if(data.enable&&current.reason)throw Error(current.reason);
      const prev=store.get('member-mail',user.id);
      const grant={id:user.id,pilot,enabled:data.enable};
      if(prev)store.put('member-mail',{...prev,...grant});
      else store.create('member-mail','staff',grant);
      store.audit(actor,data.enable?'member-mail.enabled':'member-mail.disabled',user.id);
    });
  }
  function configure(data,actor){
    if(data?.key==='memberMail')return configureMemberMail(data,actor);
    if(!scoped||!['mail','members'].includes(data?.key)||typeof data.enable!=='boolean'||data.confirmed!==true)
      throw Error('נדרש אישור מפורש לשינוי הגדרה אחת.');
    return store.atomic(()=>{
      const state=overview();
      if(data.revision!==state.policy.revision)throw Error('ההגדרות השתנו. יש לרענן את המסך.');
      if(data.enable&&(!state.audio||!state.pilotId||
         (data.key==='mail'&&(!state.smtp||!state.pilotContact||typeof service.providers.familyMail!=='function'))||
         (data.key==='members'&&!state.regular)))throw Error('חסרה הגדרה או הרשאה. בדקו את מצב הקו.');
      const prev=store.get('line-access','owner');
      const next={id:'owner',pilot,mail:state.policy.mail,members:state.policy.members,[data.key]:data.enable};
      if(prev)store.put('line-access',{...prev,...next});else store.create('line-access','staff',next);
      store.audit(actor,'line.'+data.key+(data.enable?'.enabled':'.disabled'),'owner');
    });
  }
  const canRecord=s=>interactive&&(pilot===undefined||s.pilot===true||s.voiceTest===true);
  const send=interactive&&delivery===true&&pilot===undefined;
  // A separate owner opt-in for family mail never enables petition delivery.
  function mailReady(uid){
    if(typeof service.providers.familyMail!=='function'||service.providers.supports?.('email')!==true)return false;
    if(send)return true;
    if(!interactive||!scoped||!uid)return false;
    const user=identity.user(uid);
    if(user.code===pilot)return settings().mail;
    const access=memberMail(user);
    return access.enabled&&!access.reason;
  }
  const available=(s,branch,digit)=>readOnly(branch,digit)||(canRecord(s)&&(
    (['1','3'].includes(branch)&&['1','2'].includes(digit))||
    (['2','4'].includes(branch)&&digit==='1')||(branch==='5'&&digit==='3')));
  const phases=new Set(['main','branch','family-inbox']);
  if(interactive)for(const phase of ['draft-list','draft','draft-edit','draft-clarify','delivery-channel','conversation-list',
    'chat','ticket','ticket-review','processing','job-error','contact-list','family-compose','family-review'])phases.add(phase);
  if(send)phases.add('delivery-confirm');
  const {store,identity}=service, active=new Map(), audio=new Map();
  const call=id=>store.get('call',id);
  const voice=createVoice(service,{
    callPattern:roots,
    draftOnly:!send,
    oversightDigit:'9',
    familyDelivery:mailReady,
    chatVoiceExit:sid=>active.get(sid)?.member===true,
    onJob:(sid,id,work)=>{
      const session=active.get(sid);
      if(session?.member){
        session.work={id,work};
        const timing=session.timing;
        if(timing)work.then(()=>{timing.finished=performance.now();},()=>{});
      }
    },
    authorize:(req,data)=>req.internal===active.get(data.CallSid)&&!!req.internal&&!req.internal.closed,
    retain:(uid,id,details)=>{
      const r=audio.get(id);
      if(!r||uid!==r.uid)fail();
      service.recordAudio(uid,{...details,providerId:'local',sourceId:id,callId:r.callId,
        data:r.wav.toString('base64'),mime:'audio/wav'});
    },
    transcribe:async id=>{
      const r=audio.get(id);
      if(!r)fail();
      audio.delete(id);
      const timing=active.get(r.callId)?.timing;
      if(timing)timing.startStt=performance.now();
      const text=await service.providers.transcribe(r.wav,'audio/wav');
      if(timing)timing.endStt=performance.now();
      return text;
    }
  });
  // Independent encrypted records. Never attach caller numbers to member profiles or metrics.
  const journal='line-journal';
  let nextTrim=0;
  function trimJournal(){
    const cutoff=now()-7*86400000;
    const rows=store.list(journal).sort((a,b)=>b.entered-a.entered);
    rows.forEach((r,i)=>{if(i>=100||r.entered<=cutoff)store.remove(journal,r.id);});
    nextTrim=now()+3600000;
  }
  function logCall(s,patch,form){
    if(!s.member)return;
    try{
      if(form){
        const values=form.getAll('ApiPhone');
        const number=values.length===1&&/^\+?[0-9]{7,15}$/.test(values[0])?values[0]:null;
        const prior=store.get(journal,s.id);
        if(prior?.reason==='capacity'&&!patch.reason)store.remove(journal,s.id);
        if(!prior||(prior.reason==='capacity'&&!patch.reason)){
          store.create(journal,'owner',{id:s.id,number,entered:now(),signedIn:false,...patch});
          trimJournal();
        }
      }else{
        const row=store.get(journal,s.id);
        if(row)store.put(journal,{...row,...patch});
      }
    }catch{console.error('Line journal write unavailable');}
  }
  function history(){
    const stamp=now();
    return store.list(journal).filter(r=>r.entered>stamp-7*86400000)
      .sort((a,b)=>b.entered-a.entered).slice(0,100)
      .map(({id,number,entered,signedIn,ended,reason})=>{
        const session=active.get(id);
        const expired=session&&session.until<=stamp;
        return {number,entered,signedIn,ended:ended??(expired?session.until:null),
          reason:reason||(expired?'expired':session?'active':'unknown')};
      });
  }
  function close(s,reason='appExit'){
    if(s.closed)return;
    const at=reason==='expired'?s.until:now();
    if(!lastExit||at>=lastExit.at)lastExit={at,reason};
    s.closed=true;
    logCall(s,{ended:at,reason});
    s.work=null;s.loading=null;
    s.wake?.();
    active.delete(s.id);
    if(s.record)audio.delete(s.record);
    const c=call(s.id);
    if(!c)return;
    if(c.token)identity.logout(c.token);
    store.put('call',{...c,phase:'ended',token:null,code:null,jobId:null,
      inputNonce:null,recordNonce:null,ticketText:null,speech:null,endedAt:now()});
  }
  const purge=()=>{for(const s of active.values())if(s.until<=now())close(s,'expired');if(now()>=nextTrim){try{trimJournal();}catch{nextTrim=now()+60000;console.error("Line journal cleanup unavailable");}}};
  function ask(s,text,mode,n=1){
    s.field=field();s.mode=mode;s.n=n;
    // Sanitize each utterance before adding the provider's message separator.
    const speech=(Array.isArray(text)?text:[text]).map(clean).filter(Boolean).join('.t-');
    // Collect up to six digits. Let the app handle silence and partial input
    // instead of making the provider repeat its default selection prompt.
    const options=s.member&&n===6?'6,1,10,No,no,no,,,1,Ok,EMPTY,':n+','+n+',30,No';
    s.out='read=t-'+speech+'='+s.field+',no,'+options;
    return s.out;
  }
  function requireUser(s,c){
    if(s.member){
      if(s.closed||s.until<=now())fail();
      if(!c?.token){
        if(s.uid || (c && !['login-code','login-pin','ended'].includes(c.phase)))fail();
        return;
      }
      const {user}=identity.authenticate(c.token);
      const dual=combined(user);
      if(!user.active||(user.oversight&&!dual)||c.userId!==user.id||
         (s.uid && s.uid!==user.id)||!(phases.has(c.phase)||(dual&&oversightPhases.has(c.phase))))fail();
      s.pilot=/^\d{6}$/.test(pilot||'')&&user.code===pilot;
      s.voiceTest=!s.pilot&&regularSpeech(user);
      if(!canRecord(s)&&!oversightPhases.has(c.phase)&&!['main','branch','family-inbox'].includes(c.phase))fail();
      s.uid=user.id;
      return user;
    }
    const user=identity.user(s.uid);
    if(s.closed||s.until<=now()||user.oversight||!user.active||
       process.env.YEMOT_LINE_TEST_USER_ID!==s.uid||
       (c?.token&&identity.authenticate(c.token).user.id!==s.uid))fail();
    return user;
  }
  async function within(s,promise,ms){
    let timer;
    try{
      const result=await Promise.race([promise,new Promise(resolve=>{
        s.wake=resolve;
        timer=setTimeout(resolve,Math.max(0,ms));
      })]);
      if(s.closed)fail();
      return result;
    }finally{clearTimeout(timer);s.wake=null;}
  }
  function waiting(s,mode){
    s.mode=mode;s.field=field();s.n=1;
    // Use the same playable read format as TALK. A standalone noop may not
    // produce a timeout field on the carrier. Never reuse the recording field.
    const prompt=s.followChat?'לתפריט, שמונה':'רק רגע';
    s.out='read=t-'+prompt+'='+s.field+',no,1,1,1,No,no,no,,,1,Ok,WAIT,';
    return s.out;
  }
  function startAudio(s,c,prompt){
    if(s.member&&!canRecord(s))fail();
    const a=audioConfig();
    if(!a||!c.recordNonce||!c.token||!service.providers.transcribe)fail();
    s.dir=a.dir;s.mode='audio';s.nonce=c.recordNonce;s.field=field();
    const file=field();
    s.path='ivr2:'+a.dir+'/'+file+'.wav';
    s.out='read=t-'+clean(prompt)+'='+s.field+',no,record,'+a.dir+','+file+',no,,,1,120';
    return s.out;
  }
  async function advance(s,value){
    // Count the file download against this callback's waiting budget.
    const deadline=performance.now()+2200;
    let c=call(s.id);
    const user=requireUser(s,c);
    let data={CallSid:s.id},suffix='';
    // A status poll belongs to the job, never to the next question or an approval.
    if(s.mode==='waiting'&&!['7','8'].includes(value))value=undefined;
    if((s.mode==='downloading'||(s.mode==='audio'&&s.followChat&&c.phase==='chat'))&&['7','8'].includes(value)){
      s.loading=null;
      s.nonce=c.inputNonce;
      s.mode='keys';
    }
    if(s.mode==='audio'||s.mode==='downloading'){
      if(s.member&&!canRecord(s))fail();
      const a=audioConfig();
      if(!a||a.dir!==s.dir)fail();
      if(s.mode==='audio'){
        if(s.member&&c.token&&c.inputNonce&&c.recordNonce===s.nonce&&['','EMPTY','timeout','NO_RECORD'].includes(value)){
          s.nonce=c.inputNonce;
          return ask(s,'לא התקבלה הקלטה, לניסיון נוסף הקישו אחת, לתפריט שמונה','record-choice');
        }
        if(![s.path,s.path.slice(5),s.path.slice(6)].includes(value))fail();
        // Keep a single download across callbacks, even if the carrier is slow.
        const timing=s.timing=s.member&&c.phase==='chat'?{start:performance.now()}:null;
        s.loading=getAudio(s.path,a.token).then(wav=>{
          if(timing)timing.downloaded=performance.now();
          return {wav};
        },()=>({wav:null}));
      }
      const result=await within(s,s.loading,deadline-performance.now());
      c=call(s.id);requireUser(s,c);
      if(!c.token||!c.recordNonce||c.recordNonce!==s.nonce)fail();
      if(!result)return waiting(s,'downloading');
      s.loading=null;
      const {wav}=result;
      if(!Buffer.isBuffer(wav)||wav.length<44||wav.length>maxWav||
        wav.toString('ascii',0,4)!=='RIFF'||wav.toString('ascii',8,12)!=='WAVE'){
        if(!s.member||!c.inputNonce)fail();
        s.nonce=c.inputNonce;
        return ask(s,'ההקלטה לא התקבלה, להקלטה חדשה הקישו אחת, לתפריט שמונה','record-choice');
      }
      s.record='ym:'+s.id+':'+s.nonce;
      audio.set(s.record,{uid:s.uid,callId:s.id,wav});
      suffix='?record='+s.nonce;
      data.RecordingUrl=s.record;
    }else if(value!==undefined){
      if(!c||!c.inputNonce||s.nonce!==c.inputNonce)fail();
      if(s.member&&c.phase==='main'&&(s.mode==='phonebook'||value==='6')){
        const directory=phoneMenu(service,s.uid);
        if(s.mode!=='phonebook'&&directory){
          s.directory=directory;
          return ask(s,[...menuChoices(directory.items),'לחזרה לתפריט שמונה, לסיום שבע'],'phonebook');
        }
        if(s.mode==='phonebook'&&directory&&JSON.stringify(directory)===JSON.stringify(s.directory)){
          const target=directory.items.find(item=>item.digit===value);
          if(target){
            if(target.direct&&value==='3'){
              const response=requestDirect(store,s.uid,directory.revision);
              close(s,'transferRequested');
              return response;
            }
            store.audit('line','phonebook.transfer_requested',s.uid);
            close(s,'transferRequested');
            return 'go_to_folder='+target.folder;
          }
          if(!['7','8'].includes(value))return ask(s,['בחרו מקש מהרשימה',...menuChoices(directory.items),'לחזרה שמונה'],'phonebook');
        }
        s.directory=null;
        s.mode='keys';
        if(value!=='7')value='8';
      }
      if(s.member&&c.phase==='oversight-user'&&s.n===6&&!/^\d{6}$/.test(value)){
        if(value==='8'||value==='7')s.n=1;
        else return ask(s,'הקישו שש ספרות של קוד המשתמש, לחזרה שמונה וסולמית','keys',6);
      }
      if(s.member&&s.n===6&&(value==='EMPTY'||/^\d{0,5}$/.test(value))){
        if(!['login-code','login-pin'].includes(c.phase))fail();
        // A complete six-digit code (including a leading nine) always goes to authentication.
        if(value==='9'&&c.phase==='login-code'){
          s.helpCount=(s.helpCount||0)+1;
          if(s.helpCount>3){close(s);return stop;}
          return ask(s,[...accountHelp,codeText,'לשמיעה חוזרת הקישו תשע וסולמית'],'keys',6);
        }
        s.incomplete=(s.incomplete||0)+1;
        if(s.incomplete>=3){
          close(s);
          return 'id_list_message=t-לא התקבל קוד מלא, אנא התקשרו שוב&'+stop;
        }
        const reason=value==='EMPTY'||!value?'לא התקבלו הקשות':'התקבלו רק חלק מהספרות';
        const kind=c.phase==='login-pin'?'הקוד האישי':'קוד המשתמש';
        return ask(s,[reason+', הקישו שוב את כל שש הספרות של '+kind,...(c.phase==='login-code'?[helpText]:[])],'keys',6);
      }
      s.incomplete=0;
      if(s.n===6?!/^\d{6}$/.test(value):!/^([0-9*#])$/.test(value))fail();
      if(!s.member){
        if(c.phase==='login-code'&&value!==user.code)fail();
        if(c.phase==='login-pin'&&c.code!==user.code)fail();
      }else if(c.phase==='branch'){
        // Permit only the original menu's read-only actions including family replies and contacts.
        const allowed=available(s,c.branch,value);
        if(!allowed&&!['7','8','*'].includes(value))
          return ask(s,['האפשרות עדיין לא זמינה בקו','לחזרה לתפריט, הקישו שמונה','לסיום, הקישו שבע'],'keys');
      }
      if(s.mode==='no-audio'&&value==='1')
        return ask(s,'הקלטה אינה זמינה, לחזרה הקישו 8 או לסיום 7','no-audio');
      if(s.mode==='record-choice'&&value==='2'&&s.member&&c.phase==='chat')
        return ask(s,'להקלטה הקישו אחת וסיימו בסולמית, לתפריט שמונה','record-choice');
      if(s.mode==='record-choice'&&value==='1'){
        s.followChat=s.member&&c.phase==='chat'?c.conversationId:null;
        return startAudio(s,c,'דברו כעת וסיימו בסולמית');
      }
      // The test line can review a draft but cannot send it or contact a recipient.
      if(s.member&&c.phase==='delivery-channel'&&['1','2'].includes(value)){
        const channel=value==='1'?'email':'fax';
        if(!send||!service.providers.supports?.(channel))
          return ask(s,'הערוץ אינו זמין, המסמך שמור, לחזרה הקישו שמונה','keys');
      }
      const blockDelivery=(!s.member||!send)&&['delivery-channel','delivery-confirm'].includes(c.phase);
      if((blockDelivery||(!s.member&&c.phase==='family-review'))&&!['7','8','9','*'].includes(value))
        return ask(s,'השליחה אינה זמינה כרגע, לחזרה הקישו 8 או לסיום 7','keys');
      suffix='?input='+c.inputNonce;
      data.Digits=value;
    }
    let prefix='';
    for(let i=0;i<10;i++){
      if(s.closed)fail();
      let status,xml;
      const req={internal:s,url:'/voice/step'+suffix,
        async *[Symbol.asyncIterator](){yield new URLSearchParams(data).toString();}};
      await voice(req,{writeHead:n=>{status=n;},end:body=>{xml=body;}});
      if(status!==200||!xml||s.closed)fail();
      c=call(s.id);
      // A completed job wakes this same request. Keep a short fallback for slow providers.
      if(c.phase==='processing'&&s.work?.id===c.jobId&&xml.includes('<Gather')){
        const ms=deadline-performance.now();
        if(ms>0){
          await within(s,s.work.work,ms);
          c=call(s.id);
        }
      }
      // A fast job may finish between rendering the waiting Gather and fetching the call.
      // Discard only that stale response, never replay its originating input.
      if(s.member&&interactive&&c.phase!=='processing'&&xml.includes('<Gather')&&
         xml.includes('timeout="1"')&&!xml.includes('<Record')){
        prefix='';suffix='';data={CallSid:s.id};continue;
      }
      if(c.phase!=='chat'&&c.phase!=='processing'){s.followChat=null;s.timing=null;}
      const signedIn=s.member&&!s.uid&&!!c.token;
      if(c.token)requireUser(s,c);
      // The shared voice engine's recording notice does not apply to this menu.
      if(signedIn){
        logCall(s,{signedIn:true});
        s.welcome=true;
        if(!xml.includes('<Redirect')||c.phase!=='main')fail();
        prefix='';suffix='';data={CallSid:s.id};continue;
      }
      if(c.phase==='entry')fail(); // no unverified mapping of the optional # gate
      const text=[prefix,words(xml)].filter(Boolean).join(', ');
      if(xml.includes('<Hangup')){
        close(s);
        return text?'id_list_message=t-'+text+'&'+stop:stop;
      }
      if(xml.includes('<Gather')){
        s.nonce=c.inputNonce;
        if(!s.nonce)fail();
        if(xml.includes('<Record')){
          if(s.member&&!canRecord(s))fail();
          if(s.member){
            const prompt=text.replace('להקלטה המתינו לצליל','').replace('סולמית מסיימת','');
            if(c.phase==='chat'){
              // One explicit start per conversation. A new file and field for every answer.
              if(s.followChat&&s.followChat===c.conversationId&&prompt.trim()){
                if(service.membership(s.uid).status==='expired')
                  return ask(s,'המינוי הסתיים, לחזרה לתפריט הקישו שמונה','keys');
                const response=startAudio(s,c,prompt);
                const t=s.timing;
                s.timing=null;
                if(t?.finished&&t.endStt){
                  const ms=n=>Math.round(n);
                  console.info('LINE_CHAT_MS',JSON.stringify({
                    download:ms(t.downloaded-t.start),transcription:ms(t.endStt-t.startStt),
                    answerAndSave:ms(t.finished-t.endStt),total:ms(performance.now()-t.start)
                  }));
                }
                return response;
              }
              return ask(s,[
                'אפשר לומר חפש ברשת או שמור בשם',
                'להקלטה הקישו אחת, בסוף כל שאלה הקישו סולמית, לתפריט אמרו חזרה לתפריט'],'record-choice');
            }
            return ask(s,[prompt,'להקלטה הקישו אחת, לחזרה לתפריט שמונה'],'record-choice');
          }
          const ready=audioConfig()&&service.providers.transcribe;
          return ask(s,text+(ready?', להקלטה הקישו 1, לחזרה 8':
            ', ההקלטה אינה זמינה כרגע, לחזרה 8 או לסיום 7'),ready?'record-choice':'no-audio');
        }
        if(s.member&&c.phase==='processing'){
          return waiting(s,'waiting');
        }
        if(s.member&&c.phase==='delivery-channel'){
          const actions=[];
          if(send&&service.providers.supports?.('email'))actions.push('לבחירת מייל, הקישו אחת');
          if(send&&service.providers.supports?.('fax'))actions.push('לבחירת פקס, הקישו שתיים');
          return ask(s,['העתירה שמורה',...(actions.length?actions:['השליחה עדיין אינה זמינה']),
             'להקראה ותיקון הקישו תשע', 'לחזרה לתפריט בלי לשלוח, הקישו שמונה'],'keys');
        }
        if(c.phase==='processing')return ask(s,'עוד רגע, להמשך הקישו 1, לחזרה 8','keys');
        const n=Number(xml.match(/<Gather[^>]*numDigits="([16])"/)?.[1]);
        if(!n||!text)fail();
        if(c.phase==='login-code'&&!s.field)
          return ask(s,s.member?[greetingText,codeText,helpText]:[greetingText,'הקישו קוד משתמש בן שש ספרות'],'keys',6);
        if(s.member&&c.phase==='login-code')
          return ask(s,['פרטי הכניסה לא התאימו',codeText,helpText],'keys',6);
        if(s.member&&c.phase==='login-pin'&&n===6)
          return ask(s,'ועכשיו, הקישו את שש הספרות של הקוד האישי','keys',6);
        if(s.member&&c.phase==='main'&&text.includes(BRANCHES[0].title+', הקישו 1')){
          const greeting=text.slice(0,text.lastIndexOf(BRANCHES[0].title+', הקישו 1')).trim().replace(', מה שלומך? אני כאן לעזור','');
          const open=BRANCHES.filter(b=>b.children.some(item=>available(s,b.digit,item.digit)));
          const intro=s.welcome?'שלום, טוב שאתם כאן':greeting;
          s.welcome=false;
          const extras=[];
          if(phoneMenu(service,s.uid))extras.push('לספר הטלפונים, הקישו שש');
          if(combined(identity.user(s.uid)))extras.push('לפיקוח, הקישו תשע');
          return ask(s,[intro,...menuChoices(open),...extras,'לסיום, הקישו שבע'],'keys',n);
        }
        if(s.member&&c.phase==='branch'&&data.Digits===undefined){
          const branch=BRANCHES.find(b=>b.digit===c.branch);
          const choices=menuChoices(branch.children.filter(item=>available(s,c.branch,item.digit)).map(item=>
            c.branch==='4'&&item.digit==='1'?{...item,title:mailReady(s.uid)?'לכתיבת מייל למשפחה':'לכתיבת טיוטה למשפחה ללא שליחה'}:item));
          if(c.branch==='1'&&choices.length){
            const prison=service.profile(s.uid).prison;
            if(!service.destinations().some(t=>t.prisons?.includes(prison)))
              choices.unshift('טרם אושרה התאמת בית משפט, לפנייה למשרד חזרו לתפריט ובחרו חמש ואז שלוש');
            else if(!send)choices.unshift('ניתן להכין טיוטה ולשמור אותה ללא שליחה');
          }
          if(!choices.length)choices.push('האפשרות עדיין לא זמינה בקו');
          return ask(s,[...choices,'לחזרה לתפריט, הקישו שמונה','לסיום, הקישו שבע'],'keys',n);
        }
        // Keep menu labels and digits from createVoice, with a break after each option.
        if(c.phase==='main')return ask(s,text.split(/(?<=הקישו [1-5]) +/u),'keys',n);
        return ask(s,text,'keys',n);
      }
      if(!xml.includes('<Redirect'))fail();
      prefix=text;suffix='';data={CallSid:s.id};
    }
    fail();
  }
  async function handle(id,form,member=false){
    purge();
    const sid='YM'+createHash('sha256').update(id).digest('hex').slice(0,32);
    let s=active.get(sid);
    if(s&&s.member!==member){close(s);return stop;}
    if(form.get('hangup')==='yes'){if(s)close(s,'providerHangup');return '';}
    if(!s){
      if(call(sid)||[...form.keys()].some(k=>/^ML[0-9a-f]{20}$/.test(k)))return stop;
      if(active.size>=(member?memberLimit:2)){
        capacityRejects++;lastRejectedAt=now();
        logCall({id:sid,member},{reason:'capacity',ended:lastRejectedAt},form);
        return stop;
      }
      s={id:sid,member,uid:member?null:process.env.YEMOT_LINE_TEST_USER_ID,until:now()+15*60_000,limit:now()+55*60_000};
      active.set(sid,s);admitted++;lastAdmittedAt=now();
      logCall(s,{},form);
    }
    // Never replay a prompt after access was revoked or a different test user was selected.
    try {requireUser(s,call(sid));} catch {close(s);return stop;}
    if(s.pending)return s.pending;
    const values=s.field?form.getAll(s.field):[];
    // A missing callback field is safe to interpret as a poll only for
    // authenticated chat in flight. Never infer a digit, audio path or approval.
    if(!values.length&&s.member&&s.followChat&&canRecord(s)&&
       ((s.mode==='waiting'&&s.work)||(s.mode==='downloading'&&s.loading))){
      values.push('WAIT');
      console.info('LINE_CHAT_WAIT_FIELD_MISSING');
    }
    // Allow two transport retries per question. A repeated root callback
    // without an answer must not replay a login or menu prompt forever.
    if(s.field&&!values.length){
      if(s.replays>=2){
        if(s.member&&s.followChat&&s.mode==='audio'&&canRecord(s)){
          const c=call(sid);
          if(c.phase==='chat'&&c.conversationId===s.followChat&&c.inputNonce&&c.recordNonce===s.nonce){
            s.replays=0;s.nonce=c.inputNonce;
            console.info('LINE_CHAT_AUDIO_RETRY');
            return ask(s,'לא התקבל דיבור, לניסיון נוסף הקישו אחת, לתפריט שמונה','record-choice');
          }
        }
        close(s);return stop;
      }
      s.replays++;
      return s.out;
    }
    s.replays=0;
    if(values.length>1){close(s);return stop;}
    if(member&&interactive&&s.uid&&values.length===1&&values[0]!=='WAIT')s.until=Math.min(s.limit,now()+15*60_000);
    s.pending=advance(s,values[0]).catch(()=>{
      if(!s.closed)close(s);
      return s.member?stop:interrupted;
    }).finally(()=>{s.pending=null;});
    return s.pending;
  }
  return {handle,purge,activity,history,overview,configure,memberMail,memberConfigured,clear(){for(const s of active.values())close(s);}};
}
