import unittest,runpy
from pathlib import Path
from unittest.mock import Mock
folder=Path(__file__).parent
f=runpy.run_path(str(folder/'voice-test-release.py'))
class TrialRelease(unittest.TestCase):
    def setUp(self):
        self.c=runpy.run_path(str(folder/'court-release.py'))['update'].__globals__
        self.prev=self.c['REV']
        self.c['build']=Mock(return_value='trial')
        self.m=dict(check=self.assertTrue,APP='line',FAX='fax',layout=Mock(return_value=('old','fax')),
           health=lambda name:('old' if name=='line' else 'fax',1),verify_enabled=Mock(),
           inspect=lambda _:dict(Image='base',Config=dict(Env=['YEMOT_AUDIO_PILOT_CODE=123456'])),
           git=lambda op,obj:obj.split(':')[0],isolated=Mock(return_value=self.prev),archive=lambda x:x,install=Mock())
    def stage(self,key):
        self.m['isolated'].side_effect=lambda image,cmd,*args:b'COURTS' if cmd.startswith('if test') else self.m['isolated'].return_value
        f['stage'](self.c,self.m,dict(confirm=lambda _:key,account=Mock()))
    def test_separate_confirmation(self):
        self.stage('COURTS')
        self.m['install'].assert_not_called()
    def test_install(self):
        self.stage('VOICE24')
        self.m['install'].assert_called_once_with('old','trial',('fax',1),enable=True,upgrade=True)
        self.assertIn('fax-trial.test.js',self.m['isolated'].call_args.args[1])
    def test_skip_when_not_courts(self):
        self.m['isolated'].return_value=b'other'
        with self.assertRaises(AssertionError):self.stage('VOICE24')
        self.m['install'].assert_not_called()

    def test_after_fax(self):
        self.m['isolated'].side_effect=lambda image,cmd,*args:b'TRIAL' if cmd.startswith('if test') else f['FAXTEST']
        f['stage'](self.c,self.m,dict(confirm=lambda _:'VOICE24',account=Mock()))
        self.m['install'].assert_called_once()
    def test_wrong_version(self):
        self.m['isolated'].return_value='other'
        with self.assertRaises(AssertionError):self.stage('VOICE24')
        self.m['install'].assert_not_called()
