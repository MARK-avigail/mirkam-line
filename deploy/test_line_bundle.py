import unittest,runpy,contextlib,io
from unittest.mock import Mock
from pathlib import Path
folder=Path(__file__).parent
b=runpy.run_path(str(folder/'line-bundle.py'))
class Bundle(unittest.TestCase):
 def setUp(self):
    self.c=runpy.run_path(str(folder/'court-release.py'))['build'].__globals__
    self.c['build']=Mock(return_value='candidate')
    self.rev=b['COURTS']
    self.env=['YEMOT_AUDIO_PILOT_CODE=123456']
    self.q={'confirm':Mock(return_value='DUAL')}
    self.a=dict(SUMMARY='test',flags=Mock())
    self.m=dict(APP='line',FAX='fax',check=self.assertTrue,verify_enabled=Mock(),install=Mock(),docker=Mock(return_value=b'{}'),
        layout=Mock(return_value=('old','fax')),health=lambda k:('old' if k=='line' else 'fax',1),
        inspect=lambda _:dict(Image='base',Config={'Env':self.env}),
        isolated=Mock(side_effect=lambda base,cmd,*args:self.rev+':'+cmd.split('/app/')[-1] if cmd.startswith('cat ') else b''),
        git=lambda cmd,path:path,archive=lambda x:x)
 def check_bundle(self):
    with contextlib.redirect_stdout(io.StringIO()):b['stage'](self.c,self.m,self.q,self.a)
 def test_versions(self):
    for key in ['COURTS','FAXTEST','VOICE24','BUNDLE','MAIL','ACCESS']:
        with self.subTest(key):
            self.setUp();self.rev=b[key];self.check_bundle()
            self.assertIn('src/mirkam/fax-trial.js',self.c['build'].call_args.args[2])
            self.m['install'].assert_called_once_with('old','candidate',('fax',1),enable=True,upgrade=True)
            self.a['flags'].assert_called_once()
            self.assertIn('src/mirkam/phonebook.js',self.c['build'].call_args.args[2])
 def test_no_existing_vip_routes(self):
    self.env.append('YEMOT_VIP_ROUTES=[]')
    with self.assertRaises(AssertionError):self.check_bundle()
    self.m['install'].assert_not_called()
 def test_current(self):
    self.rev=b['REV'];self.check_bundle()
    self.m['install'].assert_not_called();self.q['confirm'].assert_not_called()
 def test_unknown(self):
    self.rev='unknown'
    with self.assertRaises(AssertionError):self.check_bundle()
    self.m['install'].assert_not_called()
 def test_partial(self):
    self.m['isolated'].side_effect=[self.rev+':src/mirkam/http.js',b'',b'',b'drift']
    with self.assertRaises(AssertionError):self.check_bundle()
    self.m['install'].assert_not_called()
 def test_skip(self):
    self.q['confirm'].return_value='VOICE24';self.check_bundle()
    self.m['install'].assert_not_called()
 def test_changed(self):
    self.m['layout'].side_effect=[('old','fax'),('other','fax')]
    with self.assertRaises(AssertionError):self.check_bundle()
    self.m['install'].assert_not_called()
 def test_tests_failed(self):
    self.c['build'].side_effect=ValueError()
    with self.assertRaises(ValueError):self.check_bundle()
    self.q['confirm'].assert_not_called();self.m['install'].assert_not_called()
