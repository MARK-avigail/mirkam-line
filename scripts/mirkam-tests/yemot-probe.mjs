import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { Readable } from 'node:stream';
import { yemotIncoming } from '../../src/mirkam/yemot.js';

const formType = 'application/x-www-form-urlencoded';
const secret = createHash('sha256').update('local test only').digest('hex');
process.env.YEMOT_BRIDGE_TOKEN = secret;

async function send(body, method, type, splitAt) {
  const data = Buffer.isBuffer(body) ? body : Buffer.from(body);
  const parts = [data.subarray(0, splitAt), data.subarray(splitAt)];
  const req = Object.assign(Readable.from(parts.filter(part => part.length)), {
    method, headers: { 'content-type': type }
  });
  const res = {
    writeHead(status, headers) { Object.assign(this, { status, headers }); },
    end(text) { this.text = text; }
  };
  await yemotIncoming(req, res);
  assert.equal(res.headers['Content-Type'], 'text/plain; charset=utf-8');
  assert.equal(res.headers['Cache-Control'], 'no-store');
  assert.ok(!res.text.includes(secret));
  return res;
}

const counts = {};
for (let i = 1; i <= 64; i++) {
  const callId = ('call:' + i + '-').padEnd(i * 2, 'x');
  const params = new URLSearchParams({
    BridgeToken: secret, ApiCallId: callId, ApiExtension: '/בדיקה/' + i
  });
  const payload = String(params);
  const otherDigit = String((i % 9) + 2);
  const invalidToken = createHash('sha256').update('bad-token-' + i).digest('hex');
  const atLimit = (payload + '&ignored=').padEnd(8192, 'z');
  const cases = [
    ['prompt', payload, 200, /^read=t-.*=MirkamTestDigit,,1,1,Digits,yes$/],
    ['correct digit', payload + '&MirkamTestDigit=1', 200, 'id_list_message=t-החיבור למרקם ליין הצליח'],
    ['other digit', payload + '&MirkamTestDigit=' + otherDigit, 200, 'id_list_message=t-בדיקת החיבור הסתיימה'],
    ['hangup event', payload + '&hangup=yes&MirkamTestDigit=1', 200, ''],
    ['missing token', 'ApiCallId=' + i, 403, ''],
    ['wrong token', payload.replace(secret, invalidToken), 403, ''],
    ['duplicate token', payload + '&BridgeToken=' + secret, 403, ''],
    ['duplicate call ID', payload + '&ApiCallId=duplicate-' + i, 400, ''],
    ['duplicate digit', payload + '&MirkamTestDigit=1&MirkamTestDigit=0', 400, ''],
    ['duplicate hangup', payload + '&hangup=yes&hangup=no', 400, ''],
    ['invalid call ID', payload.replace(encodeURIComponent(callId), '%0A' + i), 400, ''],
    ['unsupported method', payload, 405, '', i % 2 ? 'GET' : 'PUT'],
    ['unsupported media type', payload, 415, '', 'POST', i % 2 ? 'application/json' : 'text/plain'],
    ['body at limit', atLimit, 200, /^read=/],
    ['oversized body', atLimit + 'z'.repeat(i), 413, ''],
    ['invalid UTF-8', Buffer.concat([Buffer.from(payload + '&extra='), Buffer.from([0xff])]), 400, '']
  ];
  for (const [label, body, status, expected, method = 'POST', type = formType] of cases) {
    const res = await send(body, method, type, i);
    assert.equal(res.status, status, label + ' case ' + i);
    if (expected instanceof RegExp) assert.match(res.text, expected);
    else assert.equal(res.text, expected);
    counts[label] = (counts[label] || 0) + 1;
  }
}
delete process.env.YEMOT_BRIDGE_TOKEN;
assert.equal((await send('', 'POST', formType, 1)).status, 503);
counts['server has no token'] = 1;
console.log(JSON.stringify({
  passed: Object.values(counts).reduce((a, b) => a + b, 0),
  scope: 'local handler, simulated request streams',
  counts
}, null, 2));
