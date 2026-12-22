import unittest,runpy
from pathlib import Path
from unittest.mock import Mock,patch
c=runpy.run_path(str(Path(__file__).with_name('court-release.py')))

class Release(unittest.TestCase):
    def setUp(self):
        self.env=['YEMOT_AUDIO_PILOT_CODE=123456']
        self.m=dict(check=self.assertTrue,APP='line',FAX='fax',layout=Mock(return_value=('old','fax')),
                    health=lambda name:('old' if name=='line' else 'fax',1),verify_enabled=Mock(),
                    inspect=lambda _:dict(Image='base',Config=dict(Env=self.env)),
                    git=lambda op,obj:obj.split(':')[0],isolated=Mock(return_value=c['PREV']),install=Mock())
        self.q=dict(account=Mock(),confirm=Mock(return_value='COURTS'))
    def run_update(self):
        with patch.dict(c['update'].__globals__,build=Mock(return_value='verified')):
            c['update'](self.m,self.q)
    def test_install(self):
        self.run_update()
        self.m['install'].assert_called_once_with('old','verified',('fax',1),enable=True,upgrade=True)
    def test_skip(self):
        self.q['confirm'].return_value=''
        self.run_update()
        self.m['install'].assert_not_called()
    def test_changed(self):
        self.m['isolated'].return_value='unexpected'
        with self.assertRaises(AssertionError):self.run_update()
        self.m['install'].assert_not_called()
    def test_drift(self):
        self.m['layout'].side_effect=[('old','fax'),('other','fax')]
        with self.assertRaises(AssertionError):self.run_update()
        self.m['install'].assert_not_called()
    def test_repeat(self):
        self.m['isolated'].return_value=c['REV']
        self.run_update()
        self.q['confirm'].assert_not_called()
        self.m['install'].assert_not_called()
    def test_active_delivery(self):
        self.env.append('YEMOT_MEMBER_DELIVERY=yes')
        with self.assertRaises(AssertionError):self.run_update()
        self.m['install'].assert_not_called()
