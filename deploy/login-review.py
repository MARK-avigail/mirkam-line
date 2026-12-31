"""Delayed read-only review of member login callbacks and current Yemot root settings.
Run from the deployment directory. No changes to the container or the IVR.
"""
import contextlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys

# Code runs in /app on stdin. Never instantiate Store: its constructor initializes data.
NODE = r"""
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {Store} from './src/mirkam/store.js';

const start=Date.parse(process.argv[2]);
const minute=process.argv[3] || '';
const time=new Intl.DateTimeFormat('en-GB',{
  timeZone:'Asia/Jerusalem',hourCycle:'h23',year:'numeric',month:'2-digit',
  day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',timeZoneName:'shortOffset'
});
const clock=ms=>time.format(ms).replace(',','');
const issues=new Set(['code_empty','code_partial','pin_empty','pin_partial','missing_field','multiple_fields']);
const ends=new Map([['capacity','CAPACITY'],['expired','EXPIRED'],['providerHangup','HANGUP'],['appExit','EXIT']]);
const outcomes=new Map([
 ['complete','full'],['blank','blank'],['timeout_marker','EMPTY'],['partial','short'],
 ['prior','old_field'],['absent','absent'],['multiple','multiple'],['invalid','invalid']
]);
function review(row,store,now){
  const c=store.get('call',row.id);
  const attempts=c?.attempts===undefined?0:c.attempts;
  const rejects=c && Number.isSafeInteger(attempts) && attempts>=0 && attempts<=100 ? attempts:'?';
  const status=row.signedIn===true?'LOGIN_OK':issues.has(row.inputIssue)?row.inputIssue.toUpperCase():
    ends.get(row.reason)||'OPEN_OR_UNKNOWN';
  const events=Array.isArray(row.loginCallbacks)?row.loginCallbacks:[];
  let last=row.entered;
  const trace=events.slice(-32).map(e=>{
    if(!['login-code','login-pin'].includes(e?.stage)||!outcomes.has(e.result)||
       !Number.isSafeInteger(e.at)||e.at<last||e.at>now||
       !Number.isSafeInteger(e.elapsedMs)||e.elapsedMs<0||e.elapsedMs>3600000||
       e.elapsedMs>e.at-row.entered)return '?';
    last=e.at;
    return (e.stage==='login-code'?'CODE':'PIN')+'='+outcomes.get(e.result)+'@'+(e.elapsedMs/1000).toFixed(1)+'s';
  });
  // Only describe the evidence in the journal, never certify the phone or infer missed digits.
  const pair=row.signedIn===true && rejects===0 && events.length===2 &&
    trace[0].startsWith('CODE=full@') && trace[1].startsWith('PIN=full@') &&
    row.firstLoginAttempt!==false && !Object.values(row.loginStats||{}).some(Boolean);
  return [clock(row.entered),row.entered<start?'BEFORE_START':'CURRENT_RUN',status,
    'REJECTS='+rejects,pair?'ONE_PAIR':'',trace.length>=32?'TRACE_LIMIT':'',
    trace.join(' ')||'NO_TIMING_DATA'].filter(Boolean).join(' ');
}
let db;
try {
  if(!Number.isFinite(start))throw Error();
  const src=readFileSync('./src/mirkam/yemot-line.js','utf8');
  const timing=src.includes('logCall(s,{loginCallbacks:s.loginCallbacks})')&&src.includes('s.promptAt=now()');
  const wait=src.includes("s.member&&n===6?'6,1,'+(s.uid?10:15)+',No")?'15':'UNKNOWN';
  console.log('TIMING_CODE',timing?'PRESENT':'NOT_DETECTED','READ_WAIT_SECONDS',wait);
  console.log('STARTED',clock(start),'ISRAEL');
  const key=Buffer.from(process.env.DATA_ENCRYPTION_KEY||'','base64');
  if(key.length!==32)throw Error();
  db=new DatabaseSync(join(process.env.MIRKAM_DATA_DIR||'./mirkam-data','mirkam.sqlite'),{readOnly:true});
  db.exec('PRAGMA query_only=ON; BEGIN');
  const store=Object.assign(Object.create(Store.prototype),{db,key});
  const now=Date.now();
  const rows=store.list('line-journal').filter(r=>Number.isSafeInteger(r.entered)&&
    r.entered>now-7*86400000&&r.entered<=now&&typeof r.id==='string')
    .sort((a,b)=>b.entered-a.entered).slice(0,100);
  const selected=rows.filter(r=>!minute||clock(r.entered).includes(' '+minute+':'));
  const report=selected.map(row=>review(row,store,now));
  db.exec('ROLLBACK');
  console.log('RETAINED',rows.length,'SHOWN',report.length,'SECONDS_FROM_PROMPT');
  if(!report.length)console.log('NO_MATCHING_JOURNAL_ENTRY');
  for(const line of report)console.log(line);
} catch {
  console.log('JOURNAL_UNAVAILABLE');
  process.exitCode=1;
} finally { db?.close(); }
"""

def run(*args, data=None):
    return subprocess.check_output(args, input=data, stderr=subprocess.DEVNULL, timeout=20)

def review_calls(minute):
    def running():
        return run('docker','inspect','--format','{{.Id}} {{.State.StartedAt}} {{.State.Running}}',
                   'mirkam-line').decode().split()
    cid, started, state = running()
    if state!='true' or not re.fullmatch('[0-9a-f]{64}',cid):
        raise ValueError()
    args=['docker','exec','-i','-w','/app',cid,'node','--no-warnings',
          '--input-type=module','-',started]
    if minute:
        args.append(minute)
    output=run(*args,data=NODE.encode())
    if running()!=[cid,started,state]:
        raise ValueError()
    print(output.decode(),end='',flush=True)

def helper(blob):
    scope={'__name__':'read_only'}
    exec(run('git','--no-replace-objects','cat-file','blob',blob),scope)
    return scope

def settings(query,key,system):
    session=query('GetSession',key)
    if session.get('responseStatus')!='OK' or session.get('username')!=system:
        return 'YEMOT_ACCOUNT_UNCONFIRMED'
    root=query('GetIVR2Dir',key,'/')
    fields=root.get('extIni')
    if (root.get('responseStatus')!='OK' or root.get('thisPath') not in ('/','ivr2:','ivr2:/')
        or not isinstance(fields,dict) or fields.get('type')!='api'
        or fields.get('api_url_post')!='yes'
        or not re.fullmatch(r'https://[^/?#]+/api/yemot/line',fields.get('api_link',''))):
        return 'YEMOT_ROOT_UNCONFIRMED'
    def rate(k):
        if k not in fields:
            return 'NOT_LISTED'
        v=str(fields[k])
        return v if re.fullmatch(r'[+-]?[0-9]{1,2}(?:[.][0-9]{1,2})?',v) else 'UNKNOWN'
    return 'YEMOT_ROOT_FIELDS rate='+rate('rate')+' tts_rate='+rate('tts_rate')

def review_root():
    # Already deployed helpers. Suppress HTTP chatter, credentials and provider bodies.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        system=helper('d8536d2bf71c3df242535d25aae0a2403cfadc86')['SYSTEM']
        saved=helper('cdb224d6457fc3e189607c3508821ad0272ab400')['saved']
        query=helper('a6f71a2cd71cf93ac65d174540733b8816598837')['query']
        key=saved(Path('/opt/mirkam-private'),system)
        return settings(query,key,system)

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):
        sys.exit('WRONG_CONTEXT')
    minute=sys.argv[1] if len(sys.argv)>1 else ''
    if len(sys.argv)>2 or (minute and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',minute)):
        sys.exit('EXPECTED_LOCAL_HH_MM')
    try:
        review_calls(minute)
    except Exception:
        print('JOURNAL_UNAVAILABLE',flush=True)
    try:
        print(review_root())
    except Exception:
        print('YEMOT_SETTINGS_UNAVAILABLE')
    print('READ_ONLY_DONE')

if __name__=='__main__':
    main()
