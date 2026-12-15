import {randomBytes} from 'node:crypto';

const stop = 'id_list_message=t-בדיקת הכניסה הסתיימה';
const menu = 'הכניסה הצליחה. למספר המסמכים ברשימה הקישו אחת. ליציאה הקישו שבע';

// One process, one dummy account. Each prompt expects a fresh field because
// the provider can resend all previous input fields on every callback.
export function createPilot(service, now = Date.now) {
  const calls = new Map();
  function close(c) {
    calls.delete(c.id);
    if (c.token) service.identity.logout(c.token);
  }
  function purge() {
    for (const c of calls.values()) if (now() >= c.until) close(c);
  }
  function ask(c, phase, words, n) {
    c.phase = phase;
    c.field = 'ML' + randomBytes(10).toString('hex');
    c.out = 'read=t-' + words + '=' + c.field + ',,' + n + ',' + n + ',Digits,yes';
    return c.out;
  }
  function handle(id, form) {
    purge();
    let c = calls.get(id);
    const uid = process.env.YEMOT_PILOT_USER_ID;
    if (form.get('hangup') === 'yes' || !uid || (c && c.uid !== uid)) {
      if (c) close(c);
      return '';
    }
    if (!c) {
      if (calls.size >= 32 || [...form.keys()].some(k => /^ML/.test(k))) return stop;
      c = {id,uid,until:now()+180000,attempts:0};
      calls.set(id,c);
      return ask(c,'code','מרקם ליין. בדיקה בלבד. הקישו קוד משתמש לבדיקה בן שש ספרות',6);
    }
    const values = form.getAll(c.field);
    if (!values.length) return c.out;
    const digit = values[0];
    if (values.length !== 1 || !(/^\d{6}$/.test(digit) && c.phase !== 'menu' ||
        /^\d$/.test(digit) && c.phase === 'menu')) {
      close(c);
      return stop;
    }
    try {
      if (c.phase === 'code') {
        c.code = digit;
        return ask(c,'pin','הקישו קוד אישי של חשבון הבדיקה בלבד בן שש ספרות',6);
      }
      if (c.phase === 'pin') {
        const code = c.code;
        delete c.code;
        if (service.identity.user(uid).code === code) {
          c.token = service.identity.login(code,digit,'yemot-pilot').token;
          return ask(c,'menu',menu,1);
        }
        return retry(c);
      }
      if (digit !== '1' || service.identity.authenticate(c.token).user.id !== uid) {
        close(c);
        return stop;
      }
      const count = service.store.list('draft',uid).filter(d=>!['sending','archived','delivery-unknown'].includes(d.stage)).length;
      close(c);
      return 'id_list_message=t-מספר המסמכים ברשימה בחשבון הבדיקה הוא ' + count;
    } catch (error) {
      if (error.code === 'AUTH_INVALID') return retry(c);
      close(c);
      return stop;
    }
  }
  function retry(c) {
    if (++c.attempts < 3) return ask(c,'code','פרטי הכניסה לא התאימו. הקישו שוב קוד משתמש לבדיקה',6);
    close(c);
    return stop;
  }
  return {handle,purge,clear(){ for (const c of calls.values()) close(c); }};
}
