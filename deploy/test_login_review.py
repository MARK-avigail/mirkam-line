"""No network, no production container, no caller data."""
import base64
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

here=Path(__file__).resolve().parent
mod=runpy.run_path(str(here/'login-review.py'))

def node(script, env, *args):
    return subprocess.run(['node','--no-warnings','--input-type=module','-',*args],
        cwd=here.parent,env=env,input=script,text=True,capture_output=True,timeout=25)

class LoginReview(unittest.TestCase):
    def test_delayed(self):
        with tempfile.TemporaryDirectory() as folder:
            env={'PATH':os.environ['PATH'],'MIRKAM_DATA_DIR':folder,
                 'DATA_ENCRYPTION_KEY':base64.b64encode(os.urandom(32)).decode()}
            make=node("""
import {Store} from './src/mirkam/store.js';
const store=new Store(process.env.MIRKAM_DATA_DIR,process.env.DATA_ENCRYPTION_KEY);
const now=Date.now(),start=now-3600000;
const pair=(entered)=>['login-code','login-pin'].map((stage,i)=>({
  at:entered+20000*(i+1),stage,result:'complete',elapsedMs:20000
}));
function add(id,entered,fields,attempts=0) {
  store.create('line-journal','owner',{id,entered,number:'DO_NOT_SHOW',signedIn:true,
    loginCallbacks:pair(entered),...fields});
  if(attempts!==null)store.create('call','voice',{id,attempts,code:'DO_NOT_SHOW'});
}
for(let i=0;i<10;i++)add('fixture'+i,now-(i+1)*60000,{loginCallbacks:undefined});
const before=start-90000;
add('pair',before,{});
add('retry',before-1000,{loginCallbacks:[{at:before,stage:'login-code',result:'timeout_marker',elapsedMs:1000},...pair(before)]});
add('rejected',before-2000,{},1);
add('gone',before-3000,{},null);
add('dirty',before-4000,{loginCallbacks:[{stage:'login-code',result:'DO_NOT_SHOW',at:before,elapsedMs:1000}]},'DO_NOT_SHOW');
add('expired',now-8*86400000,{});
store.close();
console.log(new Date(start).toISOString());
""",env)
            self.assertEqual(make.returncode,0,make.stderr)
            db=Path(folder)/'mirkam.sqlite'
            checksum=lambda:hashlib.sha256(db.read_bytes()).digest()
            before=checksum()
            report=node(mod['NODE'],env,make.stdout.strip(),'')
            self.assertEqual(report.returncode,0,report.stderr)
            out=report.stdout
            self.assertNotIn('DO_NOT_SHOW',out+report.stderr)
            self.assertIn('RETAINED 15 SHOWN 15',out)
            self.assertEqual(out.count('ONE_PAIR'),1)
            self.assertIn('BEFORE_START LOGIN_OK REJECTS=0 ONE_PAIR CODE=full@20.0s PIN=full@20.0s',out)
            self.assertIn('CODE=EMPTY@1.0s',out)
            self.assertIn('REJECTS=?',out)
            self.assertEqual(out.count('NO_TIMING_DATA'),10)
            minute=next(l for l in out.splitlines() if 'ONE_PAIR' in l).split()[1][:5]
            filtered=node(mod['NODE'],env,make.stdout.strip(),minute)
            self.assertIn('ONE_PAIR',filtered.stdout)
            self.assertNotIn('NO_TIMING_DATA',filtered.stdout)
            self.assertEqual(before,checksum())
            wrong=node(mod['NODE'],dict(env,DATA_ENCRYPTION_KEY='wrong'),make.stdout.strip(),'')
            self.assertNotEqual(wrong.returncode,0)
            self.assertNotIn('wrong',wrong.stderr+wrong.stdout)
            self.assertIn('JOURNAL_UNAVAILABLE',wrong.stdout)

    def test_read_only_and_no_provider_data(self):
        calls=[]
        account={'username':'demo','responseStatus':'OK'}
        fields={'type':'api','api_url_post':'yes','api_link':'https://example.test/api/yemot/line',
                'rate':'-2','tts_rate':'DO_NOT_SHOW','api_add_0':'DO_NOT_SHOW'}
        def query(action,token,*path):
            calls.append((action,path))
            if action=='GetSession':return account
            return {'extIni':fields,'thisPath':'/','responseStatus':'OK'}
        self.assertEqual(mod['settings'](query,'private','demo'),'YEMOT_ROOT_FIELDS rate=-2 tts_rate=UNKNOWN')
        self.assertEqual(calls,[('GetSession',()),('GetIVR2Dir',('/',))])
        account['responseStatus']='ERROR'
        self.assertEqual(mod['settings'](query,'private','demo'),'YEMOT_ACCOUNT_UNCONFIRMED')
        self.assertEqual(len(calls),3)
        account['responseStatus']='OK'
        fields['type']='menu'
        self.assertEqual(mod['settings'](query,'private','demo'),'YEMOT_ROOT_UNCONFIRMED')

if __name__=='__main__':unittest.main()
