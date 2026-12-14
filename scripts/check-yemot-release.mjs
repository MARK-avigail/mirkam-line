import { randomUUID } from 'node:crypto';

const port = Number(process.env.PORT || 3000);
const yemotToken = process.env.YEMOT_BRIDGE_TOKEN || '';
const trialToken = process.env.VOICE_ELEMENTS_BRIDGE_TOKEN || '';

async function run() {
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('port');
  if (!/^[a-f0-9]{64}$/.test(yemotToken) || trialToken.length < 32 || trialToken === yemotToken) {
    throw new Error('bridge credentials');
  }

  const origin = 'http://127.0.0.1:' + port;
  async function request(path, options) {
    return fetch(origin + path, { ...options, redirect: 'error', signal: AbortSignal.timeout(4000) });
  }
  const health = await request('/health');
  if (health.status !== 200 || !(await health.json()).ok) throw new Error('application health');

  const ready = await request('/voice-elements/ready', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + trialToken }
  });
  if (ready.status !== 200 || !(await ready.json()).ok) throw new Error('Voice Elements bridge');

  const form = { ApiCallId: 'release-check-' + randomUUID() };
  async function yemot(data, status) {
    const response = await request('/api/yemot/incoming', {
      method: 'POST',
      body: new URLSearchParams({ ...form, ...data })
    });
    if (response.status !== status ||
        response.headers.get('content-type') !== 'text/plain; charset=utf-8') {
      throw new Error('Yemot HTTP contract');
    }
    return response.text();
  }

  await yemot({ BridgeToken: trialToken }, 403);
  const prompt = await yemot({ BridgeToken: yemotToken }, 200);
  if (!/^read=t-[^\r\n]+=MirkamTestDigit,,1,1,Digits,yes$/.test(prompt)) {
    throw new Error('Yemot digit prompt');
  }
  const answer = await yemot({ BridgeToken: yemotToken, MirkamTestDigit: '1' }, 200);
  if (answer !== 'id_list_message=t-החיבור למרקם ליין הצליח') {
    throw new Error('Yemot digit response');
  }
  console.log('YEMOT_RELEASE_HTTP_OK: both bridges passed locally; live calls unverified.');
}

try {
  await run();
} catch (error) {
  // Do not print provider responses, request bodies or authentication values.
  console.error('YEMOT_RELEASE_HTTP_FAILED: readiness check did not pass.');
  process.exitCode = 1;
}
