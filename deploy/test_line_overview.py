import json,os,runpy,subprocess,tempfile,unittest,io,contextlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
r=runpy.run_path(str(root/'deploy/line-overview.py'))
class Overview(unittest.TestCase):
 def test_separate_accounts_no_side_effects(self):
  with tempfile.TemporaryDirectory() as d:
   env={'PATH':os.environ['PATH'],'MIRKAM_DATA_DIR':d,'YEMOT_MEMBER_MENU_ENABLED':'yes','YEMOT_MEMBER_MENU_TOKEN':'a'*64,'YEMOT_MEMBER_WORKFLOWS':'yes','YEMOT_LINE_AUDIO_TOKEN':'b'*44,'YEMOT_LINE_AUDIO_DIR':'/98','YEMOT_AUDIO_PILOT_CODE':'123456','OPENAI_API_KEY':'fake'}
   def node(src):return subprocess.check_output(['node','--input-type=module','-e',src],cwd=root,env=env)
   node("""import {Store} from './src/mirkam/store.js';
const s=new Store(process.env.MIRKAM_DATA_DIR);
for(const code of ['123456','654321'])s.create('user','users',{code,active:true,prison:code,membership:'free'});
s.create('destination','staff',{verifiedBy:'owner',prisons:['654321'],active:true});
s.close();""")
   db=Path(d)/'mirkam.sqlite'
   before=db.read_bytes()
   for pilot in [True,False]:
    if not pilot:env.pop('YEMOT_AUDIO_PILOT_CODE')
    raw=node(r['SUMMARY'].replace('/data',d));obj=json.loads(raw)
    self.assertTrue(obj['AUDIO'])
    self.assertEqual(obj['ORDINARY_AUDIO'],not pilot)
    self.assertFalse(obj['PILOT_COURT'])
    self.assertEqual(obj['regular'],1 if pilot else 2)
    self.assertEqual(obj['withCourt'],1)
    with contextlib.redirect_stdout(io.StringIO()) as log:r['flags'](raw)
    self.assertNotIn('123456',log.getvalue())
    self.assertEqual(db.read_bytes(),before)
 def test_reject_unknown_payload(self):
  with self.assertRaises((KeyError,ValueError)):r['flags']('{"MEMBER":"secret"}')
