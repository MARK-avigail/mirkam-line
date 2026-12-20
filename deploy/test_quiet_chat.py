import unittest,runpy
from pathlib import Path
from unittest.mock import Mock,patch
q=runpy.run_path(str(Path(__file__).with_name('quiet-chat.py')))
class Quiet(unittest.TestCase):
    def setUp(self):
        self.env=['YEMOT_AUDIO_PILOT_CODE=123456','YEMOT_MEMBER_WORKFLOWS=yes','YEMOT_LINE_AUDIO_DIR=/98','YEMOT_LINE_AUDIO_TOKEN=fake']
        self.h=dict(check=self.assertTrue,APP='app',FAX='fax',TESTS=['tests'],layout=lambda:('app','fax'),
           health=lambda name:(name,1),inspect=lambda name:dict(Image='base',Config=dict(Env=self.env)),
           verify_enabled=Mock(),docker=Mock(return_value=b''),git=lambda op,arg:arg.split(':')[0],
           isolated=Mock(return_value=q['TALK']),build=Mock(return_value='image'),install=Mock())
    def run_action(self,key):
        with patch('builtins.input',return_value=key):q['update'](self.h)
    def test_upgrade(self):
        self.env.append('YEMOT_PILOT_FAMILY_MAIL=yes')
        self.run_action('QUIET')
        self.h['install'].assert_called_once_with('app','image',('fax',1),enable=True,upgrade=True)
    def test_cancel(self):
        self.run_action('')
        self.h['install'].assert_not_called()
    def test_drift(self):
        self.h['isolated'].side_effect=[q['TALK'],q['QUIET'],q['TALK']]
        with self.assertRaises(AssertionError):self.run_action('QUIET')
        self.h['install'].assert_not_called()
    def test_restore(self):
        self.h['isolated'].side_effect=[q['TALK'],q['QUIET'],q['QUIET']]
        self.run_action('RESTORE')
        self.assertEqual(self.h['build'].call_args.args[2],{'tests':q['TALK']})
        self.h['install'].assert_called_once()
    def test_metrics(self):
        self.h['isolated'].side_effect=[q['TALK'],q['QUIET'],q['QUIET']]
        self.h['docker'].return_value=b'private\nLINE_CHAT_MS {"private":1,"download":10,"transcription":12,"answerAndSave":19,"total":45}'
        with patch('builtins.print') as log:self.run_action('')
        self.assertNotIn('private',str(log.call_args_list))
        self.assertIn('total=45',str(log.call_args_list))
        self.h['install'].assert_not_called()
    def test_transient_https_retry(self):
        import socket
        probe=Mock(side_effect=[socket.gaierror('hidden'),TimeoutError('hidden'),None])
        with patch('time.sleep'),patch('builtins.print') as out:
            q['retry_https'](probe,RuntimeError)(403)
        self.assertEqual(probe.call_count,3)
        self.assertNotIn('hidden',str(out.call_args_list))
    def test_never_bypass_guard(self):
        import ssl
        for error in (ssl.SSLCertVerificationError(),RuntimeError('HTTPS_GUARD_FAILED')):
            probe=Mock(side_effect=error)
            with self.assertRaises(type(error)):q['retry_https'](probe,RuntimeError)(403)
            probe.assert_called_once_with(403)
    def test_timeout_blocks_install(self):
        self.h['verify_enabled'].side_effect=TimeoutError('private')
        with self.assertRaises(TimeoutError):self.run_action('QUIET')
        self.assertEqual(q['update'].__globals__['stage'],'MEMBER_AUTH')
        self.h['install'].assert_not_called()
