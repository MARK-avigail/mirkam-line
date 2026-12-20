import unittest,runpy
from pathlib import Path
from unittest.mock import Mock,patch
m=runpy.run_path(str(Path(__file__).with_name('line-response-update.py')))
class Update(unittest.TestCase):
    def setUp(self):
        self.env=['YEMOT_AUDIO_PILOT_CODE=123456','YEMOT_MEMBER_WORKFLOWS=yes','YEMOT_LINE_AUDIO_DIR=/98','YEMOT_LINE_AUDIO_TOKEN=fake']
        self.h=dict(check=self.assertTrue,APP='app',FAX='fax',TESTS=['tests'],layout=lambda:('app','fax'),
           health=lambda name:(name,1),inspect=lambda name:dict(Image='base',Config=dict(Env=self.env)),
           verify_enabled=Mock(),docker=Mock(return_value=b'MEMBERSHIP_OK CONTACTS_OK SMTP_CONFIGURED\nMATCH'),git=lambda op,*a:b'new' if op=='show' else b'old',
           isolated=Mock(return_value=b'old'),build=Mock(return_value='image'),install=Mock())
    def test_install(self):
        with patch('builtins.input',return_value='TALK'):m['update'](self.h)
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
    def test_mail(self):
        import tempfile,stat
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            self.h['PRIVATE']=Path(tmp)
            runtime=Path(tmp)/'runtime.env'
            runtime.write_bytes(b'OLD=yes')
            runtime.chmod(0o600)
            def inspect_stage(*args,rotation,**kw):
                staged,settings=rotation
                self.assertEqual(settings,{'YEMOT_PILOT_FAMILY_MAIL':'yes'})
                self.assertEqual(staged.read_bytes(),b'OLD=yes\nYEMOT_PILOT_FAMILY_MAIL=yes\n')
                self.assertEqual(staged.stat().st_mode&0o777,0o600)
            self.h['install'].side_effect=inspect_stage
            with patch.object(Path,'lstat',return_value=SimpleNamespace(st_uid=0,st_mode=stat.S_IFREG|0o600)),patch('builtins.input',return_value='MAIL'):
                m['update'](self.h)
            self.h['install'].assert_called_once()
    def test_already_enabled(self):
        self.env.append('YEMOT_PILOT_FAMILY_MAIL=yes')
        self.h['isolated'].return_value=b'new'
        m['update'](self.h)
        self.h['install'].assert_not_called()
    def test_missing_smtp(self):
        self.h['docker'].return_value=b'MEMBERSHIP_OK NO_CONTACTS SMTP_MISSING\nMATCH'
        with patch('builtins.input',return_value='MAIL'):m['update'](self.h)
        self.h['install'].assert_not_called()
    def test_talk_keeps_mail(self):
        self.env.append('YEMOT_PILOT_FAMILY_MAIL=yes')
        with patch('builtins.input',return_value='TALK'):m['update'](self.h)
        self.h['install'].assert_called_once_with('app','image',('fax',1),enable=True,upgrade=True)
    def test_talk_rejects_mixed_versions(self):
        self.h['git']=lambda op,*a:b'new' if op=='show' else (b'mail' if a[-1] in m['PREVIOUS_MAIL'].values() else b'old')
        self.h['isolated'].side_effect=[b'old',b'mail']
        with self.assertRaises(AssertionError):m['update'](self.h)
        self.h['install'].assert_not_called()
