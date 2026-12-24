"""Read one call and correlate by provider ID. No service or account writes."""
import hashlib,json,os,re,subprocess,sys
from pathlib import Path

NODE="""
import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {join} from 'node:path';
import {Store} from './src/mirkam/store.js';
const start=Date.parse('2026-12-24T18:09:20+02:00');
function find(){
 const s=Object.create(Store.prototype);
 s.key=Buffer.from(process.env.DATA_ENCRYPTION_KEY,'base64');
 s.db=new DatabaseSync(join(process.env.MIRKAM_DATA_DIR||'./mirkam-data','mirkam.sqlite'),{readOnly:true});
 try {
  const rows=s.db.prepare("SELECT payload FROM records WHERE kind='call' AND id LIKE 'YM%' AND updated>=?").iterate(start);
  return Array.from(rows,r=>s.decode(r.payload)).filter(c=>c.createdAt>=start&&c.createdAt<start+2000);
 } finally {s.db.close();}
}
console.log(JSON.stringify(find().map(c=>({id:c.id,linked:!!c.userId,seconds:c.endedAt?Math.floor((c.endedAt-c.createdAt)/1000):null}))));
"""
def match(row,target):
    fields=re.findall(r'''(?:^|[%&#,\s|;{?"])(ApiCallId|CallId|uniqueid|ApiPhone|callerIdNum|CallerID)["']?\s*[:=#]\s*["']?([+\w.:-]{1,128})(?=["'&,\s|;}#%]|$)''',row,re.I|re.ASCII)
    ids=[v for k,v in fields if k.lower() in ('apicallid','callid','uniqueid')]
    if len(ids)!=1 or 'YM'+hashlib.sha256(ids[0].encode()).hexdigest()[:32]!=target:return set()
    return {v for k,v in fields if k.lower() in ('apiphone','calleridnum','callerid') and re.fullmatch(r'\+?[0-9]{7,15}',v)}

def read(provider,key,action,path):
    if action not in ('GetIVR2Dir','DownloadFile'):raise ValueError()
    conn=provider['ProviderConnection']('www.call2all.co.il',443,timeout=10)
    try:
        conn.request('POST','/ym/api/'+action,json.dumps({'path':path}).encode(),
                     {'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        res=conn.getresponse()
        raw=res.read(8000001)
        if res.status!=200 or len(raw)>8000000:raise ValueError()
        body=raw.decode('utf-8-sig')
        if action=='GetIVR2Dir':
            data=json.loads(body)
            if data.get('responseStatus')!='OK':raise ValueError()
            return data
        if body.lstrip().startswith(('<','[')) or '"responseStatus"' in body[:200]:raise ValueError()
        return body
    finally:conn.close()

def search(root,target,request):
    if not isinstance(root.get('dirs'),list):return 'ROOT_FORMAT_UNKNOWN'
    todo=[('/',root)]
    partial=False
    candidates={}
    numbers=set()
    checked=0
    for base,listing in todo:
        for d in listing.get('dirs',[]):
            name=d.get('name','')
            if not re.fullmatch('logs?|reports?|logfolderenterexit|logcalls|logapi',name,re.I) or base.count('/')>2:continue
            folder=base+name+'/'
            if len(todo)>=7:partial=True;continue
            try:todo.append((folder,request('GetIVR2Dir',folder.rstrip('/'))))
            except Exception:partial=True
        for f in listing.get('files',[]):
            n=f.get('name','')
            if not re.fullmatch(r'[\w.-]{1,120}\.(ymgr|txt|csv|log|json)',n,re.I) or '..' in n:continue
            if base=='/' and not re.search('call|enter|log|api|did',n,re.I):continue
            if re.search(r'20\d\d',n) and not re.search('2026[-_.]?12|12[-_.]?2026',n):continue
            candidates['ivr2:'+base+n]=('24' in n,'2026' in n)
    if len(candidates)>12:partial=True
    for path in sorted(candidates,key=candidates.get,reverse=True)[:12]:
        try:body=request('DownloadFile',path)
        except Exception:partial=True;continue
        checked+=1
        for row in body.splitlines():
            if len(row)<=16000:numbers.update(match(row,target))
    print('REPORTS_READ',checked)
    if len(numbers)>1:return 'AMBIGUOUS_NUMBERS'
    if len(numbers)==1:return 'PROVIDER_ID_MATCH '+numbers.pop()
    if partial:return 'INCOMPLETE_ARCHIVE'
    return 'NO_VERIFIED_NUMBER' if checked else 'NO_SUPPORTED_REPORT'

def main():
    if os.geteuid()!=0 or Path.cwd()!=Path('/opt/mirkam-line'):sys.exit('WRONG_CONTEXT')
    rows=json.loads(subprocess.check_output(['docker','exec','-i','-w','/app','mirkam-line','node','--input-type=module','-'],input=NODE.encode(),stderr=subprocess.DEVNULL,timeout=25))
    if len(rows)!=1:return 'NO_UNIQUE_RECORD'
    r=rows[0]
    print('ACCOUNT_LINK_RECORDED' if r['linked'] else 'NO_ACCOUNT_LINK_RECORDED')
    if type(r['seconds']) is int:print('SERVER_SESSION_SECONDS',r['seconds'])
    stage={'__name__':'check'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob','d8536d2bf71c3df242535d25aae0a2403cfadc86'],stderr=subprocess.DEVNULL),stage)
    system=stage['SYSTEM']
    provider=stage['load'](stage['READ'])
    key=stage['load'](stage['PROBE'])['saved'](Path('/opt/mirkam-private'),system)
    if provider['query']('GetSession',key).get('username')!=system:return 'ACCOUNT_UNCONFIRMED'
    try:root=provider['query']('GetIVR2Dir',key,'/')
    except Exception:return 'ROOT_READ_FAILED'
    return search(root,r['id'],lambda a,p:read(provider,key,a,p))

if __name__=='__main__':
    try:print(main())
    except Exception:sys.exit('READ_UNAVAILABLE')
