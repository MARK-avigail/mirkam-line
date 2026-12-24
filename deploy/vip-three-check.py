"""Read-only, key 3 phonebook check. Never dial or provision a guessed extension."""
from pathlib import Path
import re,os,sys,subprocess,contextlib,io,decimal
NODE=r"""
import {DatabaseSync} from 'node:sqlite';
import {join} from 'node:path';
import {Store} from './src/mirkam/store.js';
import {phoneMenu} from './src/mirkam/phonebook.js';
function check(store){
 const books=store.list('vip-phonebook').filter(b=>b.enabled&&b.entries.some(e=>e.digit==='3'&&e.name==='מאיה'));
 if(!books.length)return 'KEY3_MISSING';
 if(books.length!==1)return 'KEY3_AMBIGUOUS';
 const book=books[0],u=store.get('user',book.id);
 if(!u||u.id!==book.id)return 'KEY3_REVIEW';
 if(!u.active)return 'ACCOUNT_INACTIVE';
 if(u.oversight&&!u.combinedLine)return 'OVERSIGHT_ONLY';
 if(!(u.membership==='free'||u.paidUntil>Date.now()||u.trialUntil>Date.now()))return 'MEMBERSHIP_REVIEW';
 const role=u.code===process.env.YEMOT_AUDIO_PILOT_CODE?'PILOT':'OTHER';
 const name=/(?:^|\s)(?:מארק|מרק|mark)(?:\s|$)/iu.test(u.name)?'NAME_MATCH':'NAME_REVIEW';
 const entries=book?.enabled&&book.entries.filter(e=>e.digit==='3');
 if(!entries||entries.length!==1||entries[0].name!=='מאיה'||!/^05\d{8}$/.test(entries[0].phone))return 'KEY3_REVIEW';
 const service={store,membership:()=>({status:'active'})};
 if(phoneMenu(service,u.id)?.items.some(i=>i.digit==='3'))return 'KEY3_ALREADY_MAPPED';
 if(JSON.parse(process.env.YEMOT_VIP_ROUTES||'[]').length!==0)return 'OTHER_ROUTES_REVIEW';
 // Only in this short-lived process. No output of this object or destination.
 process.env.YEMOT_VIP_ROUTES=JSON.stringify([{userId:u.id,approved:true,phone:entries[0].phone,folder:'/99999999'}]);
 const menu=phoneMenu(service,u.id);
 return menu?.items.length===1&&menu.items[0].digit==='3'?'KEY3_DRY_OK '+role+' '+name:'KEY3_REVIEW';
}
const store=Object.create(Store.prototype);
store.key=Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64');
store.db=new DatabaseSync(join(process.env.MIRKAM_DATA_DIR||'./mirkam-data','mirkam.sqlite'),{readOnly:true});
try{console.log(check(store))}finally{store.db.close()}
"""
def inventory(session,root):
    if session.get('username')!='0772618617' or session.get('responseStatus')!='OK':raise ValueError
    if root.get('thisPath') not in ('/','ivr2:/','ivr2:') or root['extIni']['type']!='api':raise ValueError
    dirs=root['dirs']
    if not isinstance(dirs,list):raise ValueError
    candidates=[x for x in dirs if re.fullmatch('[1-9][0-9]{2,7}',x['name'])]
    try:
        units=decimal.Decimal(str(session['units']))
        credit=('POSITIVE' if units>0 else 'ZERO' if units==0 else 'NEGATIVE') if units.is_finite() else 'UNKNOWN'
    except Exception:credit='UNKNOWN'
    return 'ACCOUNT_OK GENERAL_UNITS_'+credit+' TOP_LEVEL_CANDIDATES_'+str(len(candidates))
def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):sys.exit('SERVER_ONLY')
    try:
        status=subprocess.check_output(['docker','exec','-i','-w','/app','mirkam-line','node','--input-type=module','-'],input=NODE.encode(),stderr=subprocess.DEVNULL,timeout=15).decode().strip()
        if not re.fullmatch('KEY3_DRY_OK (PILOT|OTHER) NAME_(MATCH|REVIEW)',status) and status not in ('KEY3_MISSING','KEY3_AMBIGUOUS','ACCOUNT_INACTIVE','OVERSIGHT_ONLY','MEMBERSHIP_REVIEW','KEY3_REVIEW','KEY3_ALREADY_MAPPED','OTHER_ROUTES_REVIEW','KEY3_MATCH_DRY_RUN_OK'):raise ValueError
        print(status,flush=True)
    except Exception:print('BOOK_CHECK_UNAVAILABLE')
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            env={'__name__':'helper'}
            exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob','d8536d2bf71c3df242535d25aae0a2403cfadc86'],stderr=subprocess.DEVNULL),env)
            key=env['load'](env['PROBE'])['saved'](Path('/opt/mirkam-private'),env['SYSTEM'])
            query=env['load'](env['READ'])['query']
            session=query('GetSession',key)
            if session.get('username')!=env['SYSTEM']:raise ValueError
            summary=inventory(session,query('GetIVR2Dir',key,'/'))
        print(summary)
    except Exception:print('PROVIDER_CHECK_UNAVAILABLE')
    print('READ_ONLY_NO_CALL_NO_CHANGE')
if __name__=='__main__':main()
