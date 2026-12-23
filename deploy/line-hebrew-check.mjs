// Run in the application container from /app. Only synthetic data, no account or call.
import {readFileSync} from 'node:fs';
export async function check(p,log=console.log){
  async function attempt(name,operation,valid){
    const start=Date.now();
    try{
      const result=await operation();
      if(!valid(result)){log(name+' UNCONFIRMED');return false;}
      log(name+' OK '+(Date.now()-start)+'ms');
      return result;
    }catch(e){
      const code=e?.providerStatus;
      log(name+' FAILED'+(Number.isInteger(code)&&code>=400&&code<=599?' HTTP_'+code:''));
      return false;
    }
  }
  const reply=await attempt('CHAT_HE',()=>p.chat([{role:'user',text:'מה צבע הדשא הטרי? השב במילה אחת בעברית.'}],{channel:'telephone'}),
    text=>typeof text==='string'&&text.includes('ירוק'));
  const wav=await attempt('SAMPLE',()=>p.speak('היום בבוקר הלכתי לקנות לחם וחלב.'),
    b=>Buffer.isBuffer(b)&&b.length>44&&b.toString('ascii',0,4)==='RIFF'&&b.toString('ascii',8,12)==='WAVE');
  if(!wav){log('TRANSCRIPTION_HE SKIPPED');return false;}
  const transcript=await attempt('TRANSCRIPTION_HE',()=>p.transcribe(wav,'audio/wav'),
    text=>typeof text==='string'&&/לחם/.test(text.normalize('NFD').replace(/\p{M}/gu,''))&&/חלב/.test(text.normalize('NFD').replace(/\p{M}/gu,'')));
  return !!(reply&&transcript);
}
if(process.argv[2]==='--check-hebrew'){
  try{
    const env=process.env;
    const adapter=readFileSync('./src/mirkam/yemot-line.js','utf8');
    console.log('WORKFLOW_CODE',adapter.includes('YEMOT_MEMBER_WORKFLOWS')?'PRESENT':'MISSING');
    console.log('WORKFLOW_FLAG',env.YEMOT_MEMBER_WORKFLOWS==='yes'?'ON':'OFF');
    console.log('AUDIO_DIR',env.YEMOT_LINE_AUDIO_DIR?'SET':'MISSING');
    console.log('AUDIO_TOKEN',env.YEMOT_LINE_AUDIO_TOKEN?'SET':'MISSING');
    const {liveProviders}=await import('./src/mirkam/providers.js');
    const ok=await check(liveProviders());
    console.log(ok?'HEBREW_PROVIDER_CHECK_OK':'HEBREW_PROVIDER_CHECK_INCOMPLETE');
    if(!ok)process.exitCode=1;
  }catch{console.log('CHECK_UNAVAILABLE');process.exitCode=1;}
}
