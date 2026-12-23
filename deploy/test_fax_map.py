import json,runpy,tempfile,subprocess,unittest
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
m=runpy.run_path(str(root/'deploy/fax-map.py'))
class Audit(unittest.TestCase):
    def test_local_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            src="""import {Store} from './src/mirkam/store.js';
const s=new Store(process.argv[1]);
s.create('destination','staff',{active:true,verifiedBy:'owner',fax:'PRIVATE'});
for(const status of ['accepted_by_fax_provider','fax_delivered','fax_failed','delivery_unknown'])
 s.create('delivery','user',{channel:'fax',status});
s.create('delivery','user',{channel:'email',status:'delivery_unknown'});
s.create('fax-incoming','staff',{});
s.close();"""
            def node(code):
                return subprocess.check_output(['node','--input-type=module','-e',code,tmp],cwd=root,env={'PATH':__import__('os').environ['PATH'],'MIRKAM_DATA_DIR':tmp},stderr=subprocess.DEVNULL)
            node(src)
            db=Path(tmp)/'mirkam.sqlite'
            before=db.read_bytes()
            data=json.loads(node(m['SUMMARY'].replace('/data',tmp)))
            self.assertEqual(before,db.read_bytes())
            self.assertFalse(data['ICTFAX_CODE'])
            for k in ('targets','accepted','delivered','failed','unclear','received'):self.assertEqual(data[k],1)
    def test_no_echo(self):
        c={'State':{'Running':True},'Config':{'Env':['ICTFAX_URL=private']},'NetworkSettings':{'Networks':{'private':{}}}}
        with patch.dict(m['report'].__globals__,docker=lambda *args:b'{"PILOT":"private"}'),patch('builtins.print') as p:
            m['report'](c,c)
        self.assertNotIn('private',str(p.call_args_list))
        self.assertIn('APP_DETAIL_INCOMPLETE',str(p.call_args_list))
    def test_stopped(self):
        self.assertEqual(m['health']({'State':{'Running':False}}),'STOPPED')
    def test_only_known_flags(self):
        with patch.dict(m['capabilities'].__globals__,docker=lambda *a:b'CORE\nQUEUE\nSECRET\nHTTP\nCOMPLETE\n'),patch('builtins.print') as p:
            m['capabilities']()
        self.assertNotIn('SECRET',str(p.call_args_list))
        p.assert_any_call('API','CORE','QUEUE')
        p.assert_any_call('LOCAL','HTTP')
    def test_incomplete(self):
        with patch.dict(m['capabilities'].__globals__,docker=lambda *a:b'CORE\n'),patch('builtins.print') as p:
            m['capabilities']()
        p.assert_called_once_with('FAX_PROBE_INCOMPLETE')
    def test_shell(self):
        subprocess.run(['sh','-n','-c',m['PROBE']],check=True)
