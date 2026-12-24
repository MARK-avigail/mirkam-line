import base64,os,runpy,subprocess,tempfile,unittest
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('vip-three-check.py')))
class Check(unittest.TestCase):
 def test_readonly(self):
    with tempfile.TemporaryDirectory() as folder:
        env=dict(PATH=os.environ['PATH'],MIRKAM_DATA_DIR=folder,DATA_ENCRYPTION_KEY=base64.b64encode(os.urandom(32)).decode(),YEMOT_AUDIO_PILOT_CODE='123456')
        def node(code):
            return subprocess.check_output(['node','--input-type=module','-'],input=code.encode(),env=env,cwd=Path(__file__).resolve().parents[1]).decode().strip()
        node("""import {Store} from './src/mirkam/store.js';
const s=new Store(process.env.MIRKAM_DATA_DIR,process.env.DATA_ENCRYPTION_KEY);
s.create('user','users',{id:'demo',name:'מארק',active:true,membership:'free',code:'123456'});
s.create('vip-phonebook','demo',{id:'demo',enabled:true,entries:[{digit:'3',name:'מאיה',phone:'0500000000'}]});s.close()""")
        db=Path(folder)/'mirkam.sqlite'
        before=db.read_bytes()
        self.assertEqual(node(m['NODE']),'KEY3_DRY_OK PILOT NAME_MATCH')
        env['YEMOT_AUDIO_PILOT_CODE']='000001'
        self.assertEqual(node(m['NODE']),'KEY3_DRY_OK OTHER NAME_MATCH')
        self.assertEqual(before,db.read_bytes())
        node("""import {Store} from './src/mirkam/store.js';
const s=new Store(process.env.MIRKAM_DATA_DIR,process.env.DATA_ENCRYPTION_KEY);
s.create('vip-phonebook','other',{id:'other',enabled:true,entries:[{digit:'3',name:'מאיה',phone:'0500000001'}]});s.close()""")
        self.assertEqual(node(m['NODE']),'KEY3_AMBIGUOUS')
 def test_provider(self):
    root={'thisPath':'/','extIni':{'type':'api'},'dirs':[{'name':'98'},{'name':'123'}]}
    self.assertEqual(m['inventory']({'responseStatus':'OK','username':'0772618617','units':'0'},root),'ACCOUNT_OK GENERAL_UNITS_ZERO TOP_LEVEL_CANDIDATES_1')
    with self.assertRaises(ValueError):m['inventory']({},root)
if __name__=='__main__':unittest.main()
