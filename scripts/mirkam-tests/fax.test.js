import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {faxNumber} from '../../src/mirkam/fax.js';
import {Store} from '../../src/mirkam/store.js';
import {Mirkam} from '../../src/mirkam/service.js';
test('national Israeli numbers normalize but ambiguous destinations fail',()=>{assert.equal(faxNumber('031234567'),'+97231234567');for(const n of ['123','+0','031234567,039876543','https://example.test'])assert.throws(()=>faxNumber(n));});
function fixture(t){const dir=fs.mkdtempSync(path.join(os.tmpdir(),'fax-service-'));const store=new Store(dir);t.after(()=>{store.close();fs.rmSync(dir,{recursive:true,force:true});});const service=new Mirkam(store,{faxProviderId:'fixture'});const d=store.create('delivery','owner-a',{channel:'fax',status:'accepted_by_fax_provider',receipt:{provider:'fixture',providerId:'42'}});return {store,service,d};}
test('status refresh enforces ownership and preserves accepted receipt on failure',async t=>{const {service,store,d}=fixture(t);let calls=0;service.providers.faxStatus=async()=>{calls++;throw Error('offline');};await assert.rejects(service.refreshFax(d.id,'owner-b'));assert.equal(calls,0);await assert.rejects(service.refreshFax(d.id,'owner-a'));assert.equal(store.get('delivery',d.id).status,'accepted_by_fax_provider');});
test('revoked access after status request prevents update',async t=>{const {service,store,d}=fixture(t);service.providers.faxStatus=async()=>({providerId:'42',status:'fax_delivered'});await assert.rejects(service.refreshFax(d.id,'owner-a',()=>{throw Error('revoked');}));assert.equal(store.get('delivery',d.id).status,'accepted_by_fax_provider');});
test('final delivery is saved and repeat check does not send or query again',async t=>{const {service,d}=fixture(t);let calls=0;service.providers.faxStatus=async()=>{calls++;return {providerId:'42',status:'fax_delivered',delivered:true};};assert.equal((await service.refreshFax(d.id,'owner-a')).status,'fax_delivered');await service.refreshFax(d.id,'owner-a');assert.equal(calls,1);});
import {liveProviders} from '../../src/mirkam/providers.js';
test('live delivery rejects fax without falling back to mail',async()=>{
 const p=liveProviders();
 assert.equal(p.supports('fax'),false);
 assert.equal(p.faxStatus,undefined);
 assert.throws(()=>p.validateDelivery({channel:'fax'}));
 await assert.rejects(p.deliver({channel:'fax',target:{},documents:[],attachments:[]}),/ערוץ השליחה/);
});
test('a different provider cannot refresh archived receipts',async t=>{
 const {service,d}=fixture(t);
 service.providers.faxProviderId='other';
 let calls=0;
 service.providers.faxStatus=async()=>{calls++;};
 await assert.rejects(service.refreshFax(d.id,'owner-a'));
 assert.equal(calls,0);
});
