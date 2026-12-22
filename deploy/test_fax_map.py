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
            self.assertTrue(data['PDF_TEST'] and data['OUT_INTERFAX'] and data['IN_INTERFAX'])
            self.assertFalse(data['ICTFAX_CODE'])
            for k in ('targets','accepted','delivered','failed','unclear','received'):self.assertEqual(data[k],1)
    def test_no_echo(self):
        c={'State':{'Running':True},'Config':{'Env':['MIRKAM_FAX_PROVIDER=private','ICTFAX_URL=private']},'NetworkSettings':{'Networks':{'private':{}}}}
        with patch.dict(m['report'].__globals__,docker=lambda *args:b'{"PILOT":"private"}'),patch('builtins.print') as p:
            m['report'](c,c)
        self.assertNotIn('private',str(p.call_args_list))
        self.assertIn('APP_DETAIL_INCOMPLETE',str(p.call_args_list))
    def test_stopped(self):
        self.assertEqual(m['health']({'State':{'Running':False}}),'STOPPED')
