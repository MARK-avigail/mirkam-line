// Read-only until an explicit, time-limited owner confirmation for an expired pilot trial.
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {createInterface} from 'node:readline/promises';
const check=ok=>{if(!ok)throw Error('STOP');};
export function inspectPilot(store,env,now=Date.now()){
  const code=env.YEMOT_AUDIO_PILOT_CODE;
  check(/^\d{6}$/.test(code||'')&&env.YEMOT_MEMBER_MENU_ENABLED==='yes'&&
    env.YEMOT_MEMBER_WORKFLOWS==='yes'&&!env.YEMOT_MEMBER_DELIVERY&&env.YEMOT_LINE_AUDIO_DIR==='/98');
  const users=store.list('user').filter(u=>u.code===code);
  check(users.length===1);
  const u=users[0];
  check(u.active&&!u.oversight);
  const rows=store.db.prepare("SELECT payload FROM records WHERE kind='call' AND id LIKE 'YM%' AND updated>=? ORDER BY updated DESC LIMIT 60").all(now-3600000);
  let recent;
  for(const r of rows){
    const c=store.decode(r.payload);
    if(c.userId===u.id){recent=c;break;}
  }
  const stage=!recent?'NO_RECENT_LOGIN':recent.conversationId?'CONVERSATION_CREATED':recent.branch==='3'?'CHAT_MENU':'OTHER_MENU';
  const active=u.membership==='free'||u.trialUntil>now||u.paidUntil>now;
  const first=store.get('pilot-extension',u.id);
  const eligible=!active&&u.membership==='trial'&&!u.paidUntil&&!u.renewalConsent&&
    Number.isSafeInteger(u.trialUntil)&&u.trialUntil>0&&
    !store.db.prepare("SELECT 1 FROM records WHERE kind='payment' AND owner=? LIMIT 1").get(u.id)&&
    !store.get('pilot-week',u.id)&&
    (first ? first.owner===u.id&&first.trialUntil===u.trialUntil : stage==='CHAT_MENU');
  return {stage,active,eligible,user:u,days:first?7:1};
}
export function extend(store,env,prior,confirmation){
  check(confirmation===(prior.days===7?'TEST7':'TEST24')&&prior.eligible);
  return store.atomic(()=>{
    const current=inspectPilot(store,env),u=current.user;
    check(current.eligible&&current.days===prior.days&&u.id===prior.user.id&&u.revision===prior.user.revision);
    const trialUntil=Date.now()+current.days*86400000;
    store.create(current.days===7?'pilot-week':'pilot-extension',u.id,{id:u.id,previous:u.trialUntil,trialUntil});
    store.put('user',{...u,trialUntil},u.revision);
    store.audit('server-owner',current.days===7?'pilot.test-trial-7d':'pilot.test-trial-24h',u.id);
    check(inspectPilot(store,env).active);
  });
}
async function main(){
  const {Store}=await import('./src/mirkam/store.js');
  const env=process.env;
  check(env.MIRKAM_DATA_DIR==='/data');
  const open=readOnly=>{
    const store=Object.create(Store.prototype);
    store.key=env.DATA_ENCRYPTION_KEY?Buffer.from(env.DATA_ENCRYPTION_KEY,'base64'):readFileSync('/data/encryption.key');
    store.db=new DatabaseSync('/data/mirkam.sqlite',{readOnly});
    store.db.exec('PRAGMA busy_timeout=2000');
    return store;
  };
  const read=open(true);
  let prior;
  try{prior=inspectPilot(read,env);}finally{read.close();}
  console.log('PILOT',prior.stage,prior.active?'MEMBERSHIP_ACTIVE':'MEMBERSHIP_INACTIVE');
  if(!prior.eligible||!process.stdin.isTTY)return console.log('NO_CHANGE');
  const rl=createInterface({input:process.stdin,output:process.stdout});
  let answer;
  try{answer=await rl.question(prior.days===7?'Owner only: extend expired test account for 7 days? Type TEST7 or Enter to skip: ':'Owner only: extend this test account trial for 24h? Type TEST24 or Enter to skip: ');}finally{rl.close();}
  if(answer!==(prior.days===7?'TEST7':'TEST24'))return console.log('NO_CHANGE');
  const write=open(false);
  try{extend(write,env,prior,answer);}finally{write.close();}
  console.log(prior.days===7?'TEST_TRIAL_ACTIVE_7D_NO_ROUTING_CHANGE':'TEST_TRIAL_ACTIVE_24H_NO_ROUTING_CHANGE');
}
if(process.argv[1]==='pilot-chat')main().catch(()=>{console.log('PILOT_CHECK_UNCONFIRMED');process.exitCode=1;});
