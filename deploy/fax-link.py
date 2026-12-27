import ipaddress, json, os, re, stat, subprocess, sys
from pathlib import Path
APP="mirkam-line"
FAX="mirkam-ictfax"
def docker(*args):
    return subprocess.run(['docker',*args],check=True,capture_output=True,timeout=18).stdout

def inspect(name):
    return json.loads(docker('inspect','--type','container',name))[0]

def health(container):
    state=container.get('State',{})
    if not state.get('Running'):return 'STOPPED'
    label=state.get('Health',{}).get('Status')
    return label.upper() if label in ('healthy','unhealthy','starting') else 'RUNNING_UNCHECKED'

def yn(value):
    return 'YES' if value else 'NO'

# Only inspect fixed filenames, listening ports and process names inside the fax container.
PROBE=r"""
for root in /usr/ictcore /opt/ictcore /usr/share/ictcore /var/www/ictcore /var/www/html/ictcore /var/www/html /usr/local/ictcore /opt/ictfax/ictcore; do
  api="$root/core/Api"
  [ -f "$api/TransmissionApi.php" ] || continue
  echo CORE
  grep -qF 'POST /authenticate' "$api/Authenticate.php" && echo AUTH
  grep -qF 'PUT /documents/$document_id/media' "$api/Message/DocumentApi.php" && echo UPLOAD
  grep -qF 'GET /documents/$document_id/media' "$api/Message/DocumentApi.php" && echo DOWNLOAD
  grep -qF 'POST /programs/$program_name' "$api/ProgramApi.php" && [ -f "$root/core/Program/Sendfax.php" ] && echo SEND_PROGRAM
  grep -qF 'POST /transmissions/$transmission_id/send' "$api/TransmissionApi.php" && echo QUEUE
  grep -qF 'GET /transmissions/$transmission_id/results' "$api/TransmissionApi.php" && echo RESULTS
  grep -qF 'GET /faxes' "$api/TransmissionApi.php" && [ -f "$root/core/Program/Receivefax.php" ] && echo RECEIVE
  break
done
for file in /proc/[0-9]*/comm; do
  read -r name <"$file" || continue
  case "$name" in freeswitch) echo FS;; asterisk) echo AST;; faxq) echo FAXQ;; esac
done
for pair in 0050:HTTP 01BB:TLS 1F90:HTTP_ALT 20FB:TLS_ALT; do
  grep -Eq "^[ ]*[0-9]+: [0-9A-F]+:${pair%:*} [^ ]+ 0A " /proc/net/tcp /proc/net/tcp6 && echo "${pair#*:}"
done
echo COMPLETE
"""

def capabilities():
    try:
        flags=set(docker('exec',FAX,'sh','-c',PROBE).decode('ascii').splitlines())
        if 'COMPLETE' not in flags:raise ValueError
        for label,keys in [('API','CORE AUTH UPLOAD SEND_PROGRAM QUEUE RESULTS RECEIVE DOWNLOAD'),
                           ('LOCAL','FS AST FAXQ HTTP TLS HTTP_ALT TLS_ALT')]:
            print(label,*[k for k in keys.split() if k in flags] or ['UNCONFIRMED'])
    except Exception:print('FAX_PROBE_INCOMPLETE')

def config():
    needed=['API_URL','API_TOKEN','ACCOUNT_ID','TRIAL_ID','TRIAL_NUMBER']
    root=Path('/opt/mirkam-private')
    for f in (root/'runtime.env', root/'ictfax.env', root/'fax.env', root/'fax-trial.env'):
        if not f.exists():continue
        s=f.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid or s.st_size>524288 or s.st_mode&0o077:
            print(f.name,'NOT_CHECKED')
            continue
        names=set()
        for line in f.read_text().splitlines():
            k,_,v=line.partition('=')
            if v.strip() and v.strip() not in ('""',"''"): names.add(k)
        print(f.name,'ICTFAX_FIELDS',sum('ICTFAX_'+k in names for k in needed),'OF_5')
def link():
    fax,app=inspect(FAX),inspect(APP)
    print('ICTFAX',health(fax))
    print('SHARED_DOCKER_NETWORK',yn(set(fax['NetworkSettings']['Networks']) & set(app['NetworkSettings']['Networks'])-{'none','host'}))
    capabilities()
    check=r"""if command -v fs_cli >/dev/null; then
    fs_cli -x "sofia status gateway" 2>/dev/null | grep -Eq '[[:space:]]REGED([[:space:]]|$)' && echo REGISTERED || echo UNKNOWN
    else echo UNKNOWN; fi"""
    print('FREESWITCH_GATEWAY', 'REGISTERED' if docker('exec',FAX,'sh','-c',check).strip()==b'REGISTERED' else 'UNCONFIRMED')
def reason(body):
    if not isinstance(body,dict):return 'UNKNOWN'
    v=' '.join(str(body.get(k,''))[:512] for k in ('responseStatus','message','responseMessage','error')).lower()
    for pattern,label in [('not found|unknown action|invalid action|unknown command|invalid command','METHOD_OR_RESOURCE'),('permission|unauthorized|forbidden|access denied|הרשאה','PERMISSION'),('missing|required|חסר','PARAMETER'),('token|session','SESSION'),('no sip accounts|no accounts','NO_ACCOUNTS_MESSAGE')]:
        if re.search(pattern,v):return label
    return 'UNKNOWN'
def load(ref):
    ctx={'__name__':'helper'}
    exec(subprocess.check_output(['git','--no-replace-objects','cat-file','blob',ref],stderr=subprocess.DEVNULL),ctx)
    return ctx
def summary(body):
    if not isinstance(body,dict) or body.get('responseStatus')!='OK':
        return 'SIP_RESPONSE_'+reason(body)
    rows=[body[k] for k in ('accounts','sipAccounts','SipAccounts','sip_accounts','sipAccountsInCustomer') if k in body]
    if len(rows)!=1 or not isinstance(rows[0],list) or not all(isinstance(v,dict) for v in rows[0]):
        return 'SIP_COUNT_UNKNOWN'
    return 'SIP_ACCOUNTS_RETURNED '+str(len(rows[0]))
def main():
    b=load('d8536d2bf71c3df242535d25aae0a2403cfadc86')
    lib=load(b['READ'])
    key=load('cdb224d6457fc3e189607c3508821ad0272ab400')['saved'](Path('/opt/mirkam-private'),b['SYSTEM'])
    data=lib['query']('GetSession',key)
    if data.get('username')!=b['SYSTEM'] or data.get('responseStatus')!='OK':
        return 'SESSION_UNCONFIRMED'
    conn=lib['ProviderConnection']('www.call2all.co.il',443,timeout=12)
    try:
        conn.request('POST','/ym/api/GetSipAccountsInCustomer',b'{}',{'Authorization':key,'Content-Type':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        print('SIP_HTTP',int(response.status))
        if response.status!=200:return 'SIP_HTTP_ERROR'
        raw=response.read(1000001)
        return summary(json.loads(raw)) if len(raw)<=1000000 else 'SIP_COUNT_UNKNOWN'
    finally:
        conn.close()
if __name__=='__main__':
    for func,label in [(link,'FAX'),(config,'CONFIG'),(main,'SIP')]:
        try:
            result=func()
            if result:print(result)
        except Exception:print(label+'_INCOMPLETE')
    print('READ_ONLY_DONE')
