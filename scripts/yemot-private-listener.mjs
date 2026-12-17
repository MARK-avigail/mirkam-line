// Disposable, menu-only instance. No production environment, database or providers.
import http from 'node:http';
import {writeFileSync} from 'node:fs';
import {randomBytes} from 'node:crypto';
import {Store} from '../src/mirkam/store.js';
import {Mirkam} from '../src/mirkam/service.js';
import {createYemotLine} from '../src/mirkam/yemot-line.js';
import {yemotIncoming} from '../src/mirkam/yemot.js';

for(const k of Object.keys(process.env))if(!['PATH','HOME','TMPDIR','LANG'].includes(k))delete process.env[k];
const secret=randomBytes(32).toString('hex');
const store=new Store('/tmp/demo',randomBytes(32).toString('base64'));
const service=new Mirkam(store);
const {user,pin}=service.identity.register({name:'בדיקת קו',identity:'123456789',prison:'בדיקה',prisonerNumber:'123'},'owner');
Object.assign(process.env,{YEMOT_LINE_TEST_ENABLED:'yes',YEMOT_LINE_TEST_USER_ID:user.id,YEMOT_LINE_TOKEN:secret});
const line=createYemotLine(service);
const server=http.createServer({requestTimeout:10000,headersTimeout:5000},async(req,res)=>{
  res.setHeader('Cache-Control','no-store');
  if(req.url!=='/api/yemot/line'||req.method!=='POST'){res.writeHead(404);res.end();return;}
  try{await yemotIncoming(req,res,line,true);}
  catch{if(!res.headersSent)res.writeHead(503);res.end();}
});
server.maxConnections=8;
server.listen(3186,'0.0.0.0',()=>{
  // Available only over local Docker exec by the staging helper. Never log credentials.
  writeFileSync('/tmp/line-ready',JSON.stringify([user.code,pin,secret]),{flag:'wx',mode:0o600});
});
setInterval(()=>line.purge(),15000).unref();
setTimeout(()=>{server.close();server.closeAllConnections();line.clear();store.close();process.exit(0);},7200000);
