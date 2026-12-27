import {allocation,Store} from "./allocation-lab.mjs";
import os from "node:os";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import {Worker,isMainThread,workerData,parentPort} from 'node:worker_threads';
if(isMainThread){
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'race-'));
 try{
  let s=new Store(dir);allocation(s).importPool(['lab-0001']);s.close();
  const gate=new SharedArrayBuffer(4);
  const jobs=[1,2].map(i=>new Worker(new URL(import.meta.url),{workerData:{i,dir,gate}}));
  const read=w=>new Promise((res,rej)=>{w.once('message',res);w.once('error',rej)});
  await Promise.all(jobs.map(read));const out=Promise.all(jobs.map(read));
  Atomics.store(new Int32Array(gate),0,1);Atomics.notify(new Int32Array(gate),0);
  assert.deepEqual((await out).sort(),['NO_CAPACITY','OK']);
  s=new Store(dir);assert.equal(s.list('user').length,1);assert.equal(s.list('lab-line').length,1);s.close();
  console.log('TWO_WORKERS_ONE_LINE_OK');
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}else{
 const {i,dir,gate}=workerData;const s=new Store(dir);const m=allocation(s);
 parentPort.postMessage('ready');Atomics.wait(new Int32Array(gate),0,0,10000);
 try{m.enroll('owner',{identity:String(i).padStart(9,'0'),name:'test',username:'fixture'+i,prison:'test',prisonerNumber:String(i)},{identityChecked:true,currentPrisoner:true,eligible:true});parentPort.postMessage('OK')}catch(e){parentPort.postMessage(e.message)}finally{s.close()}
}
