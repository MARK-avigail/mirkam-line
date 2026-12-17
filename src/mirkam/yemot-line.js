// Isolated acceptance route. No public routing, provisioning or outbound delivery.
import {createHash,randomBytes} from 'node:crypto';
import {createVoice} from './voice.js';

const field=()=> 'ML'+randomBytes(10).toString('hex');
const stop='go_to_folder=hangup';
const interrupted='id_list_message=t-בדיקת הקו הסתיימה&'+stop;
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
     [process.env.YEMOT_LINE_TOKEN,process.env.YEMOT_API_TOKEN,process.env.YEMOT_BRIDGE_TOKEN,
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

export function createYemotLine(service,{now=Date.now,getAudio=download}={}){
  const {store,identity}=service, active=new Map(), audio=new Map();
  const call=id=>store.get('call',id);
  const voice=createVoice(service,{
    callPattern:roots,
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
      return service.providers.transcribe(r.wav,'audio/wav');
    }
  });
  function close(s){
    s.closed=true;
    active.delete(s.id);
    if(s.record)audio.delete(s.record);
    const c=call(s.id);
    if(!c)return;
    if(c.token)identity.logout(c.token);
    store.put('call',{...c,phase:'ended',token:null,code:null,jobId:null,
      inputNonce:null,recordNonce:null,speech:null,endedAt:now()});
  }
  const purge=()=>{for(const s of active.values())if(s.until<=now())close(s);};
  function ask(s,text,mode,n=1){
    s.field=field();s.mode=mode;s.n=n;
    // Sanitize each utterance before adding the provider's message separator.
    const speech=(Array.isArray(text)?text:[text]).map(clean).filter(Boolean).join('.t-');
    s.out='read=t-'+speech+'='+s.field+',no,'+n+','+n+',30,No';
    return s.out;
  }
  function requireUser(s,c){
    const user=identity.user(s.uid);
    if(s.closed||s.until<=now()||user.oversight||!user.active||
       process.env.YEMOT_LINE_TEST_USER_ID!==s.uid||
       (c?.token&&identity.authenticate(c.token).user.id!==s.uid))fail();
    return user;
  }
  async function advance(s,value){
    let c=call(s.id);
    const user=requireUser(s,c);
    let data={CallSid:s.id},suffix='';
    if(s.mode==='audio'){
      const a=audioConfig();
      if(!a||a.dir!==s.dir||![s.path,s.path.slice(5),s.path.slice(6)].includes(value))fail();
      const wav=await getAudio(s.path,a.token);
      if(!Buffer.isBuffer(wav)||wav.length<44||wav.length>maxWav||
        wav.toString('ascii',0,4)!=='RIFF'||wav.toString('ascii',8,12)!=='WAVE')fail();
      c=call(s.id);requireUser(s,c);
      if(!c.token||!c.recordNonce||c.recordNonce!==s.nonce)fail();
      s.record='ym:'+s.id+':'+s.nonce;
      audio.set(s.record,{uid:s.uid,callId:s.id,wav});
      suffix='?record='+s.nonce;
      data.RecordingUrl=s.record;
    }else if(value!==undefined){
      if(!c||!c.inputNonce||s.nonce!==c.inputNonce)fail();
      if(s.n===6?!/^\d{6}$/.test(value):!/^([0-9*#])$/.test(value))fail();
      if(c.phase==='login-code'&&value!==user.code)fail();
      if(c.phase==='login-pin'&&c.code!==user.code)fail();
      if(s.mode==='no-audio'&&value==='1')
        return ask(s,'הקלטה אינה זמינה, לחזרה הקישו 8 או לסיום 7','no-audio');
      if(s.mode==='record-choice'&&value==='1'){
        const a=audioConfig();
        if(!a||!c.recordNonce||!c.token||!service.providers.transcribe)fail();
        s.dir=a.dir;s.mode='audio';s.nonce=c.recordNonce;s.field=field();
        const file=field();
        s.path='ivr2:'+a.dir+'/'+file+'.wav';
        s.out='read=t-דברו כעת וסיימו בסולמית='+s.field+',no,record,'+a.dir+','+file+',no,,,1,120';
        return s.out;
      }
      // The test line can review a draft but cannot send it or contact a recipient.
      if(['delivery-channel','delivery-confirm','family-review'].includes(c.phase)&&!['7','8','9','*'].includes(value))
        return ask(s,'שליחה חסומה בבדיקה, לחזרה הקישו 8 או לסיום 7','keys');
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
      if(c.token)requireUser(s,c);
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
          const ready=audioConfig()&&service.providers.transcribe;
          return ask(s,text+(ready?', להקלטת דוגמה הקישו 1, לחזרה 8':
            ', ההקלטה כבויה בבדיקה, לחזרה 8 או לסיום 7'),ready?'record-choice':'no-audio');
        }
        if(c.phase==='processing')return ask(s,'העיבוד נמשך, לבדיקה הקישו 1, לחזרה 8','keys');
        const n=Number(xml.match(/<Gather[^>]*numDigits="([16])"/)?.[1]);
        if(!n||!text)fail();
        if(c.phase==='login-code'&&!s.field)
          return ask(s,['שלום, הגעתם למרקם ליין','זו שיחת ניסיון עם עוזר בינה מלאכותית',
            'הקישו קוד משתמש לבדיקה בלבד, שש ספרות'],'keys',n);
        // Keep menu labels and digits from createVoice, with a break after each option.
        if(c.phase==='main')return ask(s,text.split(/(?<=הקישו [1-5]) +/u),'keys',n);
        return ask(s,text,'keys',n);
      }
      if(!xml.includes('<Redirect'))fail();
      prefix=text;suffix='';data={CallSid:s.id};
    }
    fail();
  }
  async function handle(id,form){
    purge();
    const sid='YM'+createHash('sha256').update(id).digest('hex').slice(0,32);
    let s=active.get(sid);
    if(form.get('hangup')==='yes'){if(s)close(s);return '';}
    if(!s){
      if(call(sid)||active.size>=2||[...form.keys()].some(k=>/^ML[0-9a-f]{20}$/.test(k)))return stop;
      s={id:sid,uid:process.env.YEMOT_LINE_TEST_USER_ID,until:now()+15*60_000};
      active.set(sid,s);
    }
    // Never replay a prompt after access was revoked or a different test user was selected.
    try {requireUser(s,call(sid));} catch {close(s);return stop;}
    if(s.pending)return s.pending;
    const values=s.field?form.getAll(s.field):[];
    // Allow two transport retries per question. A repeated root callback
    // without an answer must not replay a login or menu prompt forever.
    if(s.field&&!values.length){
      if(s.replays>=2){close(s);return stop;}
      s.replays++;
      return s.out;
    }
    s.replays=0;
    if(values.length>1){close(s);return stop;}
    s.pending=advance(s,values[0]).catch(()=>{
      if(!s.closed)close(s);
      return interrupted;
    }).finally(()=>{s.pending=null;});
    return s.pending;
  }
  return {handle,purge,clear(){for(const s of active.values())close(s);}};
}
