import { timingSafeEqual } from 'node:crypto';
import { TextDecoder } from 'node:util';

const maxBody = 8192;
const idPattern = /^[A-Za-z0-9_.:-]{1,128}$/;
const tokenPattern = /^[a-f0-9]{64}$/;
const decoder = new TextDecoder('utf-8', { fatal: true });

function reply(res, status, message = '') {
  res.writeHead(status, {
    'Content-Type': 'text/plain; charset=utf-8',
    'Cache-Control': 'no-store'
  });
  res.end(message);
}

async function form(req,limit=maxBody) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    size += buf.length;
    if (size > limit) {
      req.resume();
      return null;
    }
    chunks.push(buf);
  }
  return new URLSearchParams(decoder.decode(Buffer.concat(chunks)));
}

export async function yemotIncoming(req, res, pilot, line=false) {
  if (req.method !== 'POST') return reply(res, 405);

  const member=line && process.env.YEMOT_MEMBER_MENU_ENABLED==='yes';
  const secret = (member ? process.env.YEMOT_MEMBER_MENU_TOKEN : line ? process.env.YEMOT_LINE_TOKEN : pilot ? process.env.YEMOT_PILOT_TOKEN : process.env.YEMOT_BRIDGE_TOKEN) || '';
  if (line && (!pilot ||
      (member ? (process.env.YEMOT_LINE_TEST_ENABLED==='yes' || process.env.YEMOT_LINE_TEST_USER_ID ||
        secret===process.env.YEMOT_LINE_TOKEN || secret===process.env.YEMOT_LINE_AUDIO_TOKEN)
        : (!process.env.YEMOT_LINE_TEST_USER_ID || process.env.YEMOT_LINE_TEST_ENABLED!=='yes')) || process.env.MIRKAM_ENTRY_PROMPT?.trim() ||
      [process.env.YEMOT_PILOT_TOKEN,process.env.YEMOT_BRIDGE_TOKEN,process.env.YEMOT_API_TOKEN,
       process.env.VOICE_ELEMENTS_BRIDGE_TOKEN,process.env.MIRKAM_ADMIN_TOKEN].includes(secret))) return reply(res,503);
  if (!line && pilot && (!process.env.YEMOT_PILOT_USER_ID || secret === process.env.YEMOT_BRIDGE_TOKEN ||
      secret === process.env.VOICE_ELEMENTS_BRIDGE_TOKEN)) return reply(res, 503);
  if (!tokenPattern.test(secret)) return reply(res, 503);
  const type = req.headers['content-type']?.split(';', 1)[0].trim().toLowerCase();
  if (type !== 'application/x-www-form-urlencoded') return reply(res, 415);

  let params;
  try {
    // The carrier resends earlier fields including URL-encoded Hebrew transcripts.
    params = await form(req,member ? 128*1024 : maxBody);
  } catch {
    return reply(res, 400);
  }
  if (!params) return reply(res, 413);

  const [supplied] = params.getAll('BridgeToken');
  if (params.getAll('BridgeToken').length !== 1 ||
      !tokenPattern.test(supplied ?? '') ||
      !timingSafeEqual(Buffer.from(supplied), Buffer.from(secret))) {
    return reply(res, 403);
  }

  const calls = params.getAll('ApiCallId');
  const digits = params.getAll('MirkamTestDigit');
  const hangup = params.getAll('hangup');
  if (calls.length !== 1 || !idPattern.test(calls[0]) ||
      digits.length > 1 || hangup.length > 1) {
    return reply(res, 400);
  }
  if (pilot) {
    try { return reply(res, 200, await pilot.handle(calls[0], params, member)); }
    catch { return reply(res, 503); }
  }
  if (hangup[0] === 'yes') return reply(res, 200);

  // A connectivity probe only. It takes a single test digit and performs
  // no sign-in, recording, or write to the Mirkam workflow.
  if (!digits.length) {
    return reply(res, 200, 'read=t-זו בדיקת החיבור למרקם ליין, הקישו אחת=MirkamTestDigit,no,1,1,10,No');
  }
  const message = digits[0] === '1'
    ? 'החיבור למרקם ליין הצליח'
    : 'בדיקת החיבור הסתיימה';
  return reply(res, 200, 'id_list_message=t-' + message);
}
