import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { once } from 'node:events';
import { Store } from '../../src/mirkam/store.js';
import { Mirkam } from '../../src/mirkam/service.js';
import { createMirkamServer } from '../../src/mirkam/http.js';

test('Yemot release check uses the real HTTP routes and preserves the trial bridge', async t => {
  const trial = 'a'.repeat(64), yemot = 'b'.repeat(64);
  process.env.VOICE_ELEMENTS_BRIDGE_TOKEN = trial;
  process.env.YEMOT_BRIDGE_TOKEN = yemot;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mirkam-yemot-release-'));
  const store = new Store(dir);
  const server = createMirkamServer(new Mirkam(store));
  t.after(async () => {
    await new Promise(resolve => server.close(resolve));
    store.close();
    fs.rmSync(dir, { recursive: true, force: true });
    delete process.env.VOICE_ELEMENTS_BRIDGE_TOKEN;
    delete process.env.YEMOT_BRIDGE_TOKEN;
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const port = String(server.address().port);
  async function check(token) {
    const p = spawn(process.execPath, ['scripts/check-yemot-release.mjs'], {
      env: { ...process.env, PORT: port, YEMOT_BRIDGE_TOKEN: token },
      stdio: ['ignore', 'pipe', 'pipe']
    });
    let output = '';
    for (const stream of [p.stdout, p.stderr]) stream.on('data', chunk => { output += chunk; });
    const [code] = await once(p, 'close');
    assert.ok(!output.includes(trial) && !output.includes(yemot) && !output.includes(token));
    return { code, output };
  }
  const ok = await check(yemot);
  assert.equal(ok.code, 0, ok.output);
  assert.match(ok.output, /YEMOT_RELEASE_HTTP_OK/);
  const failed = await check('c'.repeat(64));
  assert.equal(failed.code, 1, failed.output);
  assert.match(failed.output, /YEMOT_RELEASE_HTTP_FAILED/);
  const signedRoute = await fetch('http://127.0.0.1:' + port + '/voice/step', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + yemot },
    body: new URLSearchParams({ CallSid: 'CA' + '1'.repeat(32) })
  });
  assert.equal(signedRoute.status, 403);
  assert.equal(store.list('call').length, 0);
});
