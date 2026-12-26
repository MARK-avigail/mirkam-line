"""Create a private settings snapshot and read the balance. No IVR mutations."""
import hashlib,json,os,re,subprocess,sys,tempfile
from decimal import Decimal
from pathlib import Path
def load(sha):
    env={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',sha],stderr=subprocess.DEVNULL),env)
    return env
def check(ok):
    if not ok:raise ValueError()
def save(folder,payload,read):
    raw=json.dumps(payload,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()
    with tempfile.NamedTemporaryFile(dir=folder,prefix='nitoviya-before-',suffix='.json',delete=False) as f:
        os.fchmod(f.fileno(),0o600)
        f.write(raw);f.flush();os.fsync(f.fileno())
    p=Path(f.name)
    check(p.stat().st_mode&0o777==0o600 and p.read_bytes()==raw)
    check(read()==payload['extIni'])
    return p
def balance(data,system):
    check(data.get('username')==system and data.get('responseStatus')=='OK')
    value=str(data.get('units','')).strip()
    check(re.fullmatch(r'-?[0-9]{1,10}(?:\.[0-9]{1,8})?',value))
    print('GENERAL_UNITS',value)
    if Decimal(value)<=0:return 'STOP_NO_UNITS'
    if str(data.get('expiredUnits')).lower() in ('true','1','yes'):return 'STOP_EXPIRED'
    return 'POSITIVE_BALANCE_ONLY_NO_SWITCH'
def main():
    check(os.geteuid()==0 and Path.cwd()==Path('/opt/mirkam-line'))
    os.umask(0o077)
    route=load('3002918c434b13d3ae7113d023951337ee9e3ef8')
    b=load('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    provider=load(b['READ'])
    system=b['SYSTEM'];private=Path('/opt/mirkam-private')
    token=load('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](private,system)
    session=lambda:provider['query']('GetSession',token)
    check(session().get('username')==system)
    def live():
        return subprocess.check_output(['docker','exec','mirkam-line','cat','/app/src/mirkam/yemot-line.js'],timeout=15,stderr=subprocess.DEVNULL)
    app=live()
    scope=re.search(rb"digest\('hex'\)===\x27([a-f0-9]{64})\x27;",app)[1].decode()
    number=str(10000000+int(hashlib.sha256(('nitoviya-v1:'+scope).encode()).hexdigest(),16)%90000000)
    path='/'+number
    check(b'KEY3_FIXED_SCOPE' in app and ("return 'go_to_folder="+path+"';").encode() in app)
    def read():
        obj=route['request'](provider,token,'GetIVR2Dir',path)
        check(obj.get('thisPath') in (path,'ivr2:'+path,'ivr2:'+number) and not obj.get('dirs'))
        fields=obj['extIni']
        check(fields['type']=='nitoviya' and re.fullmatch('05[0-9]{8}',fields['nitoviya_dial_to']))
        return fields
    fields=read()
    verify="""import {Store} from './src/mirkam/store.js';
import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
const [scope,phone]=JSON.parse(readFileSync(0,'utf8'));
const s=Object.create(Store.prototype);
s.key=Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64');
s.db=new DatabaseSync((process.env.MIRKAM_DATA_DIR||'./mirkam-data')+'/mirkam.sqlite',{readOnly:true});
s.db.exec('PRAGMA query_only=ON');
const matches=s.list('vip-phonebook').filter(b=>b.entries.some(x=>x.digit==='3'&&x.phone===phone)&&createHash('sha256').update(JSON.stringify([b.id,phone])).digest('hex')===scope);
s.db.close();if(matches.length!==1)process.exit(2);
"""
    subprocess.run(['docker','exec','-i','-w','/app','mirkam-line','node','--input-type=module','-e',verify],input=json.dumps([scope,fields['nitoviya_dial_to']]).encode(),capture_output=True,timeout=20,check=True)
    payload={'system':system,'path':path,'extIni':fields,'app_sha256':hashlib.sha256(app).hexdigest()}
    check(token not in json.dumps(payload,ensure_ascii=False))
    p=save(private,payload,read)
    check(live()==app)
    print('NITOVIYA_SETTINGS_BACKUP_VERIFIED',p.name,flush=True)
    print(balance(session(),system))
if __name__=='__main__':
    try:main()
    except Exception:sys.exit('CHECK_INCOMPLETE_NO_SWITCH')
