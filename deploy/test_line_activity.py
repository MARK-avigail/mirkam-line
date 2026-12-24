import runpy,unittest
from pathlib import Path
from unittest.mock import Mock
stage=runpy.run_path(str(Path(__file__).with_name('line-activity.py')))['stage']
class Activity(unittest.TestCase):
 def setUp(self):
    self.rev=stage.__globals__['PREV']
    self.env=['YEMOT_AUDIO_PILOT_CODE=123456']
    self.c={'build':Mock(return_value='candidate')}
    self.q={'confirm':Mock(return_value='LIVE')}
    self.m=dict(TESTS=['scripts/yemot-line-http.mjs','scripts/mirkam-tests/yemot-line.test.js'],APP='app',FAX='fax',check=self.assertTrue,verify_enabled=Mock(),install=Mock(),
      layout=Mock(return_value=('old','fax')),health=lambda k:('old' if k=='app' else 'fax',1),
      inspect=lambda _:dict(Image='base',Config={'Env':self.env}),
      isolated=Mock(side_effect=lambda base,cmd,*args:self.rev+':'+cmd.split('/app/')[-1] if cmd.startswith('cat ') else b''),
      git=lambda cmd,path:path,archive=lambda x:x)
 def test_upgrade(self):
    stage(self.c,self.m,self.q)
    self.assertEqual(set(self.c['build'].call_args.args[2]),set(['src/mirkam/voice.js', 'src/mirkam/yemot-line.js', 'src/mirkam/http.js', 'src/mirkam/staff.js', 'public/mirkam/app.js', 'public/mirkam/style.css']))
    self.m['install'].assert_called_once_with('old','candidate',('fax',1),enable=True,upgrade=True)
 def test_parser_in_both_fresh_archives(self):
    stage(self.c,self.m,self.q)
    parser='scripts/mail/read-family-inbox.py'
    first=self.c['build'].call_args.args[0]['TESTS']
    self.assertEqual(first,[*self.m['TESTS'],parser])
    self.assertIn(parser,self.m['isolated'].call_args.args[2])
 def test_from_activity(self):
    self.rev=stage.__globals__['ACTIVITY']
    self.test_upgrade()
 def test_already(self):
    self.rev=stage.__globals__['REV']
    stage(self.c,self.m,self.q)
    self.m['install'].assert_not_called()
 def test_cancel(self):
    self.q['confirm'].return_value=''
    stage(self.c,self.m,self.q)
    self.m['install'].assert_not_called()
 def test_unknown(self):
    self.rev='unknown'
    with self.assertRaises(AssertionError):stage(self.c,self.m,self.q)
    self.m['install'].assert_not_called()
 def test_drift(self):
    self.m['layout'].side_effect=[('old','fax'),('new','fax')]
    with self.assertRaises(AssertionError):stage(self.c,self.m,self.q)
    self.m['install'].assert_not_called()
if __name__=='__main__':unittest.main()
