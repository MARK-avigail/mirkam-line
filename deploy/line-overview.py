"""Read-only deployment flags and account coverage, plus disposable offline calls."""
import json, subprocess, sys
from pathlib import Path

TEST='71a29afb8c0c1c34c33cb393f70788a651e02197'
HELPER='cf0f2116fcbc78ba23cb84060e5915029247f521'
FIELDS='MEMBER PILOT AUDIO ORDINARY_AUDIO PETITION_SEND MAIL_SMTP MAIL_SEND INBOX FAX_SEND FAX_TRIAL VIP PILOT_ACTIVE PILOT_COURT PILOT_CONTACT EXTRA_AUDIO'.split()
COUNTS='regular withCourt withContact'.split()
SUMMARY=r"""
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {Store} from './src/mirkam/store.js';
import {Mirkam} from './src/mirkam/service.js';
import {liveProviders} from './src/mirkam/providers.js';
import {createFamilyInbox} from './src/mirkam/family-inbox.js';
import {BRANCHES} from './src/mirkam/workflow.js';
const e=process.env,dir=e.MIRKAM_DATA_DIR;
if(dir!=='/data')throw Error();
const s=Object.create(Store.prototype);
s.key=e.DATA_ENCRYPTION_KEY?Buffer.from(e.DATA_ENCRYPTION_KEY,'base64'):readFileSync(dir+'/encryption.key');
s.db=new DatabaseSync(dir+'/mirkam.sqlite',{readOnly:true});
try{
 const p=liveProviders(),app=new Mirkam(s,p),key=e.YEMOT_MEMBER_MENU_TOKEN,code=e.YEMOT_AUDIO_PILOT_CODE;
 const secrets=[e.YEMOT_LINE_TOKEN,e.YEMOT_PILOT_TOKEN,e.YEMOT_BRIDGE_TOKEN,e.YEMOT_API_TOKEN,e.VOICE_ELEMENTS_BRIDGE_TOKEN];
 const MEMBER=e.YEMOT_MEMBER_MENU_ENABLED==='yes'&&/^[a-f0-9]{64}$/.test(key||'')&&
   ![...secrets,e.MIRKAM_ADMIN_TOKEN,e.YEMOT_LINE_AUDIO_TOKEN].includes(key)&&!e.YEMOT_LINE_TEST_USER_ID&&
   e.YEMOT_LINE_TEST_ENABLED!=='yes'&&!e.MIRKAM_ENTRY_PROMPT?.trim();
 const PILOT=code!==undefined,at=e.YEMOT_LINE_AUDIO_TOKEN;
 const AUDIO=MEMBER&&e.YEMOT_MEMBER_WORKFLOWS==='yes'&&!!e.OPENAI_API_KEY?.trim()&&typeof p.transcribe==='function'&&
  /^\/[1-9]\d{0,5}(?:\/\d{1,6})*$/.test(e.YEMOT_LINE_AUDIO_DIR||'')&&/^[a-zA-Z0-9_.=-]{25,512}$/.test(at||'')&&![...secrets,key].includes(at);
 const policy=s.get('line-access','owner'),current=PILOT&&policy?.pilot===code;
 const ORDINARY_AUDIO=AUDIO&&(!PILOT||(current&&policy.members===true)),PETITION_SEND=AUDIO&&!PILOT&&e.YEMOT_MEMBER_DELIVERY==='yes';
 const MAIL_SMTP=!!p.supports('email');
 const MAIL_SEND=MAIL_SMTP&&(PETITION_SEND||(AUDIO&&PILOT&&(current?policy.mail===true:e.YEMOT_PILOT_FAMILY_MAIL==='yes')));
 const INBOX=createFamilyInbox(app).status().configured;
 const FAX_SEND=PETITION_SEND&&!!p.supports('fax');
 const FAX_TRIAL=e.ICTFAX_TRIAL_ENABLED==='yes'&&['API_URL','API_TOKEN','ACCOUNT_ID','TRIAL_NUMBER','TRIAL_ID'].every(k=>!!e['ICTFAX_'+k]);
 const VIP=BRANCHES.some(b=>b.digit==='6');
 const users=s.list('user').filter(u=>u.active&&!u.oversight&&app.membership(u.id).status!=='expired');
 const pilot=users.find(u=>u.code===code),others=users.filter(u=>u.code!==code);
 const grant=s.get('voice-test','single');
 const EXTRA_AUDIO=AUDIO&&/^\d{6}$/.test(code||'')&&grant?.pilot===code&&grant.until>Date.now()&&others.some(u=>u.id===grant.userId);
 const prisons=new Set(app.destinations().flatMap(d=>d.prisons||[]));
 const contacts=new Set(s.list('contact').filter(c=>c.active&&c.approved).map(c=>c.owner));
 const court=u=>prisons.has(u.prison),contact=u=>contacts.has(u.id);
 console.log(JSON.stringify({MEMBER,PILOT,AUDIO,ORDINARY_AUDIO,PETITION_SEND,MAIL_SMTP,MAIL_SEND,INBOX,FAX_SEND,FAX_TRIAL,VIP,
  EXTRA_AUDIO,PILOT_ACTIVE:!!pilot,PILOT_COURT:!!pilot&&court(pilot),PILOT_CONTACT:!!pilot&&contact(pilot),
  regular:others.length,withCourt:others.filter(court).length,withContact:others.filter(contact).length}));
}finally{s.close();}
"""
def flags(raw):
    data=json.loads(raw)
    if any(type(data[k])!=bool for k in FIELDS) or any(type(data[k])!=int or not 0<=data[k]<=10**8 for k in COUNTS):
        raise ValueError()
    for keys in [FIELDS[:4],FIELDS[4:8],FIELDS[8:11],FIELDS[11:]]:
        print(' '.join(k+'='+('YES' if data[k] else 'NO') for k in keys))
    print('ACTIVE',' '.join(k+'='+str(data[k]) for k in COUNTS))

def overview(m):
    app=m['inspect'](m['APP'])
    for k,c in [('APP',app),('FAX',m['inspect'](m['FAX']))]:
        print(k,'HEALTHY' if c['State'].get('Health',{}).get('Status')=='healthy' and c['State'].get('Running') else 'UNCONFIRMED')
    try:flags(m['docker']('exec','-w','/app',app['Id'],'node','--input-type=module','-e',SUMMARY))
    except Exception:print('CONFIG_CHECK_INCOMPLETE')
    try:
        test=m['git']('cat-file','blob',TEST)
        out=m['isolated'](app['Image'],"""unset NODE_ENV
ln -s /app/src src
ln -s /app/package.json package.json
tar --no-same-owner -xf -
node --test-name-pattern='regular subscriber outside|guest help before|a different authenticated|one HASH call crosses|5 3 reviews' scripts/mirkam-tests/yemot-line.test.js
""",m['archive']({'scripts/mirkam-tests/yemot-line.test.js':test}))
        if not all(k in out for k in [b'regular subscriber outside',b'guest help before',b'a different authenticated',b'one HASH call crosses',b'5 3 reviews']):raise ValueError
        print('OFFLINE_REGULAR_PILOT_1_5_OK')
    except Exception:print('OFFLINE_CALL_CHECK_INCOMPLETE')
    print('NO_SEND_NO_INSTALL_NO_ROUTING')
if __name__=='__main__':
    if Path.cwd()!=Path('/opt/mirkam-line'):sys.exit('WRONG_CONTEXT')
    m={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',HELPER]),m)
    try:overview(m)
    except Exception:sys.exit('SERVER_LAYOUT_UNCONFIRMED')
