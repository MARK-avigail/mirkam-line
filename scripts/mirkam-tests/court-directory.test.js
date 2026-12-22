import test from 'node:test';
import assert from 'node:assert/strict';
import {ui,json} from './ui-harness.js';
test('court search filters by city, preserves the initial zero and requires separate confirmation',async()=>{
 const posts=[];
 const items=[{name:'חיפה',fax:'0747937807',source:'https://www.gov.il/he/test'},{name:'לוד',fax:'0747937821',source:'https://www.gov.il/he/test2'}];
 const u=ui(async(url,options)=>{
  if(url==='/api/staff-login')return json({ok:true,token:'session',role:'owner'});
  if(url==='/api/admin/court-faxes')return json({ok:true,items});
  if(url==='/api/admin/destinations')posts.push(JSON.parse(options.body));
  return json({ok:true});
 });
 await u.submit('staff-login-form');await u.click('admin-destinations');
 const search=u.all.find(n=>n.type==='search');
 search.value='חיפה';search.oninput();
 assert.doesNotMatch(u.text('admin-pane'),/לוד/);
 await u.all.findLast(n=>n.textContent.includes('074-7937807')).onclick();
 const field=title=>u.all.findLast(n=>n.tag==='label'&&n.textContent.startsWith(title)).children[0];
 assert.equal(field('פקס').value,'0747937807');assert.ok(field('פקס').readOnly);
 const save=u.all.findLast(n=>n.textContent==='שמירה');
 await save.onclick();field('בתי סוהר').value='בדיקה';await save.onclick();assert.equal(posts.length,0);
 field('בדקתי').checked=true;await save.onclick();
 assert.deepEqual(posts,[{source:items[0].source,confirmed:true,prisons:['בדיקה']}]);
});
