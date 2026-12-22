"""Read-only inventory. No login, provider traffic, message bodies or config changes."""
import json, subprocess, os, sys

APP='mirkam-line'
FAX='mirkam-ictfax'
SUMMARY=r"""
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {Store} from './src/mirkam/store.js';
const env=process.env;
const source=name=>readFileSync('./src/mirkam/'+name+'.js','utf8');
const result={
  ICTFAX_CODE:/ictfax/i.test(source('providers')+source('fax-inbox')),
  PILOT:!!env.YEMOT_AUDIO_PILOT_CODE,
  SEND_FLAG:env.YEMOT_MEMBER_DELIVERY==='yes',
  SCAN_FLAG:env.MIRKAM_FAX_INBOUND_ENABLED==='true'
};
try {
  if(env.MIRKAM_DATA_DIR!=='/data')throw Error();
  const s=Object.create(Store.prototype);
  s.key=env.DATA_ENCRYPTION_KEY?Buffer.from(env.DATA_ENCRYPTION_KEY,'base64'):readFileSync('/data/encryption.key');
  s.db=new DatabaseSync('/data/mirkam.sqlite',{readOnly:true});
  try {
    const rows=kind=>s.db.prepare('SELECT payload FROM records WHERE kind=?').iterate(kind);
    let targets=0,accepted=0,delivered=0,failed=0,unclear=0;
    for(const row of rows('destination')){
      const t=s.decode(row.payload);
      if(t.active&&t.verifiedBy&&t.fax)targets++;
    }
    for(const row of rows('delivery')){
      const d=s.decode(row.payload);
      if(d.channel!=='fax')continue;
      if(d.status==='fax_delivered')delivered++;
      else if(d.status==='fax_failed')failed++;
      else if(d.status==='accepted_by_fax_provider')accepted++;
      else unclear++;
    }
    const received=s.db.prepare("SELECT COUNT(*) n FROM records WHERE kind='fax-incoming'").get().n;
    Object.assign(result,{targets,accepted,delivered,failed,unclear,received});
  }finally{s.close();}
}catch{}
console.log(JSON.stringify(result));
"""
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

def report(app,fax):
    env=dict(x.split('=',1) for x in app['Config']['Env'] if '=' in x)
    print('APP',health(app),'ICTFAX',health(fax))
    print('ICTFAX_ENV',yn(any('ICTFAX' in k.upper() and v for k,v in env.items())),
          'SHARED_NETWORK',yn(set(app['NetworkSettings']['Networks'])&set(fax['NetworkSettings']['Networks'])))
    if fax.get('State',{}).get('Running'):capabilities()
    print('ICTFAX_MOUNTS',len(fax.get('Mounts',[])))
    try:
        data=json.loads(docker('exec','-w','/app',APP,'node','--input-type=module','-e',SUMMARY))
        keys=['ICTFAX_CODE','PILOT','SEND_FLAG','SCAN_FLAG']
        if any(type(data.get(k)) is not bool for k in keys):raise ValueError
        for group in (keys[:2],keys[2:]):print(' '.join(k+'='+yn(data[k]) for k in group))
        counts=['targets','accepted','delivered','failed','unclear','received']
        if any(type(data.get(k)) is not int or not 0<=data[k]<=999999999 for k in counts):raise ValueError
        print('APP_DB',' '.join(k+'='+str(data[k]) for k in counts))
    except Exception:print('APP_DETAIL_INCOMPLETE')
    print('NO_SEND_NO_CHANGE')
if __name__=='__main__':
    if os.geteuid()!=0:sys.exit('ROOT_REQUIRED')
    try:report(inspect(APP),inspect(FAX))
    except Exception:sys.exit('FAX_LAYOUT_UNCONFIRMED_NO_CHANGE')
