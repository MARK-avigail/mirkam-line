import runpy,unittest
from pathlib import Path
from unittest.mock import Mock
stage=runpy.run_path(str(Path(__file__).with_name('journal-release.py')))['stage']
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
    self.assertEqual(set(self.c['build'].call_args.args[2]),set(['src/mirkam/phonebook.js','src/mirkam/yemot-line.js','src/mirkam/http.js','public/mirkam/app.js']))
    self.m['install'].assert_called_once_with('old','candidate',('fax',1),enable=True,upgrade=True)
 def test_parser_in_both_fresh_archives(self):
    stage(self.c,self.m,self.q)
    parser='scripts/mail/read-family-inbox.py'
    first=self.c['build'].call_args.args[0]['TESTS']
    self.assertEqual(first,[*self.m['TESTS'],parser])
    self.assertIn(parser,self.m['isolated'].call_args.args[2])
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
class Phone(unittest.TestCase):
 raw=b'type=api\r\napi_link=https://mirkam-line.159-195-86-97.sslip.io/api/yemot/line\r\napi_log=no\r\napi_url_post=yes\r\napi_phone_send=no\r\n'
 def test_only_phone(self):
    import tempfile
    new=self.raw.replace(b'phone_send=no',b'phone_send=yes')
    with tempfile.TemporaryDirectory() as d:
        write=Mock()
        self.assertEqual(stage.__globals__['enable_number'](Mock(side_effect=[self.raw,self.raw,new]),write,d),'PHONE_SETTING_VERIFIED')
        write.assert_called_once_with(new)
        self.assertEqual(next(Path(d).iterdir()).read_bytes(),self.raw)
 def test_guard(self):
    for value in [self.raw.replace(b'https:',b'http:'),self.raw+b'api_phone_send=yes',self.raw.replace(b'api_log=no',b'api_log=yes')]:
        with self.assertRaises(ValueError):stage.__globals__['candidate'](value)
 def test_drift(self):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        write=Mock()
        self.assertEqual(stage.__globals__['enable_number'](Mock(side_effect=[self.raw,b'changed']),write,d),'PHONE_SETTING_DRIFT_NO_WRITE')
        write.assert_not_called()
if __name__=='__main__':unittest.main()
