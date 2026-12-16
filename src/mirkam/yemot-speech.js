// Yemot returns a transcript in the named read field. Never interpolate raw
// model text into a command: punctuation can introduce another IVR operation.
export function spoken(value) {
  return String(value).replace(/[^א-תa-zA-Z0-9 ,?!]/gu,' ').replace(/\s+/g,' ').trim().slice(0,600);
}

export function speechEnabled(service) {
  return process.env.YEMOT_PILOT_SPEECH === 'yes' && typeof service.providers.chat === 'function';
}

export function requestSpeech(c, ask) {
  return ask(c,'speech','אמרו שאלה קצרה לבדיקה בלי פרטים אישיים',0);
}

export async function answerSpeech(service,c,text,validate,ask,close) {
  let timer;
  try {
    validate();
    if (!speechEnabled(service) || !text.trim() || text.length>600 || /\d{6}/.test(text))
      throw Error('Invalid pilot input');
    c.thread ??= service.newConversation(c.uid,'בדיקת שיחה עם ליין');
    const chat = service.chat(c.thread.id,c.uid,text.trim(),c.thread.revision,validate,{channel:'telephone'});
    const timeout = new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(Error('Pilot timeout')),7000);
    });
    c.thread=await Promise.race([chat,timeout]);
    validate();
    const reply=spoken(c.thread.messages.at(-1).text);
    if(!reply) throw Error('Empty spoken answer');
    return ask(c,'menu',reply+', לשאלה נוספת הקישו שתיים, לסיום הקישו שבע',1);
  } catch {
    if (c.closed) return '';
    close(c);
    return 'id_list_message=t-לא התקבלה תשובה והשיחה הסתיימה';
  } finally {
    clearTimeout(timer);
    c.pending=null;
  }
}
