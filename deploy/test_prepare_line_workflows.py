import unittest,runpy
from pathlib import Path
from unittest.mock import Mock,patch
mod=runpy.run_path(str(Path(__file__).with_name('prepare-line-workflows.py')))
class Workflows(unittest.TestCase):
    def test_inventory(self):
        root=dict(thisPath='ivr2:/',extIni=dict(type='api'),dirs=[dict(name='98'),dict(name='other',what='ivr2:/97')])
        self.assertEqual(mod['available'](root),'96')
        root['extIni']['type']='menu'
        with self.assertRaises(ValueError):mod['available'](root)
    def setUp(self):
        self.m=dict(REV='baseline',PRIVATE=None,FAX='fax',APP='app',TESTS=['http','tests'],
            check=self.assertTrue,layout=lambda:('app','fax'),health=lambda k:(k,'start'),
            inspect=lambda k:{'Config':{'Env':[]},'Image':'base'},verify_enabled=Mock(),
            isolated=Mock(return_value=b'baseline'),build=Mock(return_value='tested'),install=Mock(),
            git=lambda *args:b'baseline' if args[-1].startswith('baseline:') else b'rejected transcription returns')
        hook=patch.dict(mod['prepare'].__globals__,inventory=Mock())
        hook.start();self.addCleanup(hook.stop)
    def test_skip(self):
        with patch('builtins.input',return_value=''):mod['prepare'](self.m)
        self.m['install'].assert_not_called()
    def test_install(self):
        with patch('builtins.input',return_value='INSTALL'):mod['prepare'](self.m)
        self.m['install'].assert_called_once_with('app','tested',('fax','start'),enable=True,upgrade=True)
    def test_unexpected_version(self):
        self.m['isolated'].return_value=b'other'
        with self.assertRaises(AssertionError):mod['prepare'](self.m)
        self.m['build'].assert_not_called()
    def test_existing_capture(self):
        self.m['inspect']=lambda k:{'Config':{'Env':['YEMOT_MEMBER_WORKFLOWS=yes']}}
        with self.assertRaises(AssertionError):mod['prepare'](self.m)
        self.m['build'].assert_not_called()
