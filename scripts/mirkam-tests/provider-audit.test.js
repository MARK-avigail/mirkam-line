import test from 'node:test';
import assert from 'node:assert/strict';
import {transcribeAudio,transcribeTwilio} from '../../src/ivr/stt.js';
import {liveProviders} from '../../src/mirkam/providers.js';
function setup(t,handler){const original=globalThis.fetch;const env={...process.env};process.env.OPENAI_API_KEY='test-private-key';process.env.TWILIO_ACCOUNT_SID='AC'+'a'.repeat(32);process.env.TWILIO_AUTH_TOKEN='test-token';delete process.env.STT_MODE;globalThis.fetch=handler;t.after(()=>{globalThis.fetch=original;for(const k of Object.keys(process.env))if(!(k in env))delete process.env[k];Object.assign(process.env,env);});}
const replies=[['Hebrew',JSON.stringify({text:' שלום עולם '}),200,true],['empty',JSON.stringify({text:''}),200,false],['missing','{}',200,false],['nontext','{"text":42}',200,false],['html','<html>Login</html>',200,false],['unauthorized','{}',401,false],['quota','{}',429,false],['outage','{}',503,false]];
for(const mime of ['audio/wav','audio/mpeg','audio/webm','audio/mp4','audio/ogg'])for(const [label,body,status,valid] of replies)test(`transcription ${mime}: ${label}`,async t=>{let calls=0;setup(t,async(url,options)=>{calls++;assert.equal(url,'https://api.openai.com/v1/audio/transcriptions');assert.equal(options.body.get('language'),'he');assert.equal(options.redirect,'error');return new Response(body,{status});});const action=transcribeAudio(Buffer.from('test audio'),mime);if(valid)assert.equal(await action,'שלום עולם');else await assert.rejects(action);assert.equal(calls,1);});
const base='https://api.twilio.com/2010-04-01/Accounts/AC'+'a'.repeat(32)+'/Recordings/RE'+'b'.repeat(32);
const badURLs=['http://'+base.slice(8),base.replace('api.twilio.com','evil.test'),base.replace('api.twilio.com','api.twilio.com.evil.test'),base.replace('https://','https://user@'),base.replace('https://','https://user:password@'),base+'?token=x',base+'#fragment',base+'.json',base+'/other',base.replace('AC'+'a'.repeat(32),'AC'+'c'.repeat(32)),base.replace('RE','XX'),base.replace('api.twilio.com','api.twilio.com:8080'),'file:///etc/passwd','http://127.0.0.1/','not a url'];
for(const [i,url] of badURLs.entries())test(`recording URL rejects credential-exfiltration or wrong resource ${i+1}`,async t=>{let calls=0;setup(t,async()=>{calls++;throw Error('must not fetch');});await assert.rejects(transcribeTwilio(url));assert.equal(calls,0);});
for(const status of [400,401,403,404,408,429,500,502,503,504])test(`AI HTTP ${status} never produces successful chat`,async t=>{setup(t,async()=>new Response(JSON.stringify({error:{message:'secret-provider-internal',code:'insufficient_quota'}}),{status}));await assert.rejects(liveProviders().chat([{role:'user',text:'שלום'}]),e=>!e.message.includes('secret-provider-internal'));});
for(const payload of [{},{choices:[]},{choices:[{message:{content:''}}]},{choices:[{message:{content:42}}]}])test(`AI malformed response ${JSON.stringify(payload)}`,async t=>{setup(t,async()=>Response.json(payload));await assert.rejects(liveProviders().chat([{role:'user',text:'שלום'}]));});
test('AI preserves conversation roles and Hebrew context',async t=>{setup(t,async(url,o)=>{const b=JSON.parse(o.body);assert.deepEqual(b.messages.slice(1),[{role:'user',content:'אני דוד'},{role:'assistant',content:'שלום דוד'},{role:'user',content:'מה שמי?'}]);return Response.json({choices:[{message:{content:'דוד'}}]});});assert.equal(await liveProviders().chat([{role:'user',text:'אני דוד'},{role:'assistant',text:'שלום דוד'},{role:'user',text:'מה שמי?'}]),'דוד');});
for(const port of ['25','0','abc','465','587'])test(`SMTP readiness checks TLS port ${port}`,t=>{setup(t,async()=>{throw Error('network not expected');});Object.assign(process.env,{SMTP_HOST:'smtp.gmail.com',SMTP_USER:'test@example.test',SMTP_PASS:'test-only',SMTP_PORT:port});assert.equal(liveProviders().supports('email'),['465','587'].includes(port));assert.equal(liveProviders().supports('fax'),false);});
test('Hebrew transcription uses updated default and context without rewriting returned words',async t=>{
 const previous=process.env.OPENAI_TRANSCRIBE_MODEL;delete process.env.OPENAI_TRANSCRIBE_MODEL;t.after(()=>{if(previous===undefined)delete process.env.OPENAI_TRANSCRIBE_MODEL;else process.env.OPENAI_TRANSCRIBE_MODEL=previous;});
 setup(t,async(url,options)=>{assert.equal(options.body.get('model'),'gpt-4o-transcribe');assert.match(options.body.get('prompt'),/כלא/);return new Response(JSON.stringify({text:'הכל בסדר'}));});
 assert.equal(await transcribeAudio(Buffer.from('audio'),'audio/wav'),'הכל בסדר');
});

test('telephone answers request concise speech while written answers retain their budget',async t=>{
 const bodies=[];setup(t,async(url,options)=>{bodies.push(JSON.parse(options.body));return new Response(JSON.stringify({choices:[{message:{content:'תשובה לבדיקה'}}]}));});
 const providers=liveProviders();await providers.chat([{role:'user',text:'שלום'}],{channel:'telephone'});await providers.chat([{role:'user',text:'שלום'}]);
 assert.equal(bodies[0].max_tokens,450);assert.match(bodies[0].messages[0].content,/שיחת טלפון/);assert.equal(bodies[1].max_tokens,1200);
});
test('provider error and oversized headers cancel unread response streams',async t=>{
 const {requestBytes}=await import('../../src/providers.js');let cancelled=0;
 setup(t,async()=>new Response(new ReadableStream({cancel(){cancelled++;}}),{status:503}));
 await assert.rejects(requestBytes('https://example.test'));assert.equal(cancelled,1);
 globalThis.fetch=async()=>new Response(new ReadableStream({cancel(){cancelled++;}}),{headers:{'content-length':'999'}});
 await assert.rejects(requestBytes('https://example.test',{},10));assert.equal(cancelled,2);
});


const phone={channel:'telephone'};
const question='מי ראש הממשלה כעת, ביבי או גדי אייזנקוט?';
const publicSource='https://www.gov.il/he/example-test';
function citedResult(url=publicSource){
  return {status:'completed',output:[
    {type:'web_search_call',status:'completed',action:{type:'search',sources:[{type:'url',url}]}},
    {type:'message',role:'assistant',content:[{type:'output_text',text:'ראש הממשלה הוא שם לדוגמה. ([מקור]('+url+'))',annotations:[{type:'url_citation',url}]}]}
  ]};
}
test('telephone checks a public office against official sources and checks again after correction without transmitting call history',async t=>{
  const fetched=[];
  setup(t,async(url,o)=>{fetched.push([url,JSON.parse(o.body)]);return Response.json(citedResult());});
  const messages=[{role:'user',text:'מידע פרטי'},{role:'assistant',text:'תשובה קודמת'},{role:'user',text:question+' מספר תיק 123456'}];
  const p=liveProviders();
  const first=await p.chat(messages,phone);
  assert.match(first,/אתר ממשלת ישראל.*שם לדוגמה/);
  assert.doesNotMatch(first,/http|\[|\]/);
  const again=await p.chat([...messages,{role:'assistant',text:first},{role:'user',text:'אתה טועה תבדוק שוב'}],phone);
  assert.match(again,/אל תסתמך.*אתר ממשלת ישראל/);
  assert.equal(fetched.length,2);
  for(const [url,b] of fetched){
    assert.equal(url,'https://api.openai.com/v1/responses');
    assert.equal(b.store,false);assert.equal(b.tool_choice,'required');
    assert.equal(b.tools[0].type,'web_search');
    assert.ok(b.tools[0].filters.allowed_domains.includes('gov.il'));
    assert.doesNotMatch(JSON.stringify(b),/מידע פרטי|אייזנקוט|ביבי|123456|שם לדוגמה/);
  }
});
for(const issue of ['provider','no search','uncited','mismatched','untrusted','unknown','incomplete']){
  test('current claims fail closed on '+issue,async t=>{
    let calls=0;
    setup(t,async()=>{
      calls++;
      if(issue==='provider')return new Response('failed',{status:401});
      const r=citedResult(issue==='untrusted'?'https://gov.il.example.org/item':publicSource);
      const part=r.output[1].content[0];
      if(issue==='no search')r.output.shift();
      if(issue==='uncited')part.annotations=[];
      if(issue==='mismatched')r.output[0].action.sources=[];
      if(issue==='unknown')part.text='UNKNOWN';
      if(issue==='incomplete')r.status='incomplete';
      return Response.json(r);
    });
    const out=await liveProviders().chat([{role:'user',text:question}],phone);
    assert.match(out,/לא הצלחתי לאמת/);assert.doesNotMatch(out,/שם לדוגמה/);assert.equal(calls,1);
  });
}
test('unverified public office and generic challenge never use a guess',async t=>{
  let requests=0;setup(t,async()=>{requests++;throw Error();});
  const p=liveProviders();
  assert.match(await p.chat([{role:'user',text:'מי ראש העיר עכשיו'}],phone),/לא הצלחתי/);
  assert.match(await p.chat([{role:'user',text:'שאלה אחרת'},{role:'assistant',text:'תגובה'},{role:'user',text:'זה לא נכון'}],phone),/אל תסתמך/);
  assert.equal(requests,0);
});
test('free phone search uses only the public query, gives sources and can request more',async t=>{
  const requests=[];
  setup(t,async(url,o)=>{
    requests.push([url,JSON.parse(o.body)]);
    const result=citedResult('https://www.nasa.gov/example');
    result.output[1].content[0].text='הירח מקיף את כדור הארץ.';
    return Response.json(result);
  });
  const p=liveProviders();
  const history=[{role:'user',text:'מידע פרטי'},{role:'assistant',text:'פרטים קודמים'},
    {role:'user',text:'ליין, חפש לי ברשת איך הירח מקיף את כדור הארץ'}];
  const answer=await p.chat(history,phone);
  assert.match(answer,/nasa נקודה gov.*הירח/);
  assert.equal(requests[0][1].input,'איך הירח מקיף את כדור הארץ');
  assert.equal(requests[0][1].tools[0].filters,undefined);
  await p.chat([...history,{role:'assistant',text:answer},{role:'user',text:'עוד תוצאות'}],phone);
  assert.match(requests[1][1].input,/מקורות נוספים.*הירח/);
  assert.doesNotMatch(JSON.stringify(requests),/מידע פרטי|פרטים קודמים/);
});
test('empty or sensitive search, or no prior topic, never initiates a search',async t=>{
  let calls=0;setup(t,async()=>{calls++;throw Error();});
  for(const phrase of ['חפש ברשת','חפש בגוגל מספר תיק 12345','חפש באינטרנט 050-000-0000','תבדוק לי ברשת user@example.com','עוד תוצאות']){
    const r=await liveProviders().chat([{role:'user',text:phrase}],phone);
    assert.match(r,/פרטי|אמרו חפש/);
  }
  assert.equal(calls,0);
});
