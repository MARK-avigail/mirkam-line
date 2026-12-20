import test from 'node:test';
import assert from 'node:assert/strict';
import {check} from '../../deploy/line-hebrew-check.mjs';
const wav=Buffer.alloc(80);
wav.write('RIFF');wav.write('WAVE',8);
const fake={chat:async()=> 'ירוק',speak:async()=>wav,transcribe:async b=>{assert.equal(b,wav);return 'לחם וחלב';}};
test('matches expected Hebrew in both stages',async()=>{
  assert.equal(await check(fake,()=>{}),true);
  assert.equal(await check({...fake,transcribe:async()=> 'טקסט אחר'},()=>{}),false);
  assert.equal(await check({...fake,chat:async()=> 'green'},()=>{}),false);
});
test('redacts errors and skips transcription if no sample',async()=>{
  const out=[];
  assert.equal(await check({...fake,speak:async()=>{throw Object.assign(Error('private'),{providerStatus:403});}},line=>out.push(line)),false);
  assert.deepEqual(out.slice(1),['SAMPLE FAILED HTTP_403','TRANSCRIPTION_HE SKIPPED']);
});
