import unittest,runpy
from pathlib import Path
from unittest.mock import Mock,patch
m=runpy.run_path(str(Path(__file__).with_name('line-response-update.py')))
class Update(unittest.TestCase):
    def setUp(self):
        self.env=['YEMOT_AUDIO_PILOT_CODE=123456','YEMOT_MEMBER_WORKFLOWS=yes','YEMOT_LINE_AUDIO_DIR=/98','YEMOT_LINE_AUDIO_TOKEN=fake']
        self.h=dict(check=self.assertTrue,APP='app',FAX='fax',TESTS=['tests'],layout=lambda:('app','fax'),
           health=lambda name:(name,1),inspect=lambda name:dict(Image='base',Config=dict(Env=self.env)),
           verify_enabled=Mock(),docker=Mock(return_value=b'MATCH'),git=lambda op,*a:b'new' if op=='show' else b'old',
           isolated=Mock(return_value=b'old'),build=Mock(return_value='image'),install=Mock())
    def test_install(self):
        with patch('builtins.input',return_value='DRAFT'):m['update'](self.h)
        self.h['install'].assert_called_once_with('app','image',('fax',1),enable=True,upgrade=True)
    def test_skip(self):
        with patch('builtins.input',return_value=''):m['update'](self.h)
        self.h['install'].assert_not_called()
    def test_scope(self):
        self.env.append('YEMOT_MEMBER_DELIVERY=yes')
        with self.assertRaises(AssertionError):m['update'](self.h)
        self.h['build'].assert_not_called()
    def test_drift(self):
        self.h['isolated'].return_value=b'drift'
        with self.assertRaises(AssertionError):m['update'](self.h)
        self.h['build'].assert_not_called()
