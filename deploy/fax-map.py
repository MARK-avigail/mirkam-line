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
const providers=source('providers'),out=source('fax'),inbox=source('fax-inbox');
const result={
  OUT_INTERFAX:providers.includes('interfaxProvider(')&&out.includes('rest.interfax.net'),
  IN_INTERFAX:inbox.includes('rest.interfax.net'),
  ICTFAX_CODE:/ictfax/i.test(providers+out+inbox),
  PDF_TEST: /renderPdf\(d\.text,\s*\{\s*test:\s*true/.test(providers.split("if(channel==='fax'){").at(-1).split('return fax.send')[0]),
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

def report(app,fax):
    env=dict(x.split('=',1) for x in app['Config']['Env'] if '=' in x)
    provider=env.get('MIRKAM_FAX_PROVIDER','').strip()
    print('APP',health(app),'ICTFAX',health(fax))
    print('PROVIDER',provider.upper() if provider in ('ictfax','interfax') else 'OTHER' if provider else 'UNSET')
    print('ICTFAX_ENV',yn(any('ICTFAX' in k.upper() and v for k,v in env.items())),
          'SHARED_NETWORK',yn(set(app['NetworkSettings']['Networks'])&set(fax['NetworkSettings']['Networks'])))
    print('ICTFAX_MOUNTS',len(fax.get('Mounts',[])))
    print('INTERFAX_KEYS',yn(env.get('INTERFAX_USERNAME') and env.get('INTERFAX_PASSWORD')))
    try:
        data=json.loads(docker('exec','-w','/app',APP,'node','--input-type=module','-e',SUMMARY))
        keys=['OUT_INTERFAX','IN_INTERFAX','ICTFAX_CODE','PDF_TEST','PILOT','SEND_FLAG','SCAN_FLAG']
        if any(type(data.get(k)) is not bool for k in keys):raise ValueError
        for group in (keys[:4],keys[4:]):print(' '.join(k+'='+yn(data[k]) for k in group))
        counts=['targets','accepted','delivered','failed','unclear','received']
        if any(type(data.get(k)) is not int or not 0<=data[k]<=999999999 for k in counts):raise ValueError
        print('APP_DB',' '.join(k+'='+str(data[k]) for k in counts))
    except Exception:print('APP_DETAIL_INCOMPLETE')
    print('NO_SEND_NO_CHANGE')
if __name__=='__main__':
    if os.geteuid()!=0:sys.exit('ROOT_REQUIRED')
    try:report(inspect(APP),inspect(FAX))
    except Exception:sys.exit('FAX_LAYOUT_UNCONFIRMED_NO_CHANGE')
