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
           isolated=Mock(side_effect=[q['DIRECT'],q['DIRECT'],q['DIRECT'],q['DIRECT']]),build=Mock(return_value='image'),install=Mock())
    def run_action(self,key):
        with patch('select.select',return_value=([1],[],[])),patch('sys.stdin.readline',return_value=key):q['update'](self.h)
    def test_upgrade(self):
        self.env.append('YEMOT_PILOT_FAMILY_MAIL=yes')
        self.run_action('CHECK')
        self.assertEqual(self.h['build'].call_args.args[2],{'tests':q['CHECK']})
        self.h['install'].assert_called_once_with('app','image',('fax',1),enable=True,upgrade=True)
    def test_paid_probe_opt_in(self):
        self.h['docker'].return_value=b'ASK_CITED'
        with patch('builtins.print') as log:self.run_action('WEB')
        self.assertEqual(self.h['docker'].call_count,2)
        self.assertIn('ASK_CITED',str(log.call_args_list))
    def test_no_charge_by_default(self):
        self.run_action('CHECK')
        self.h['docker'].assert_called_once()
        self.assertEqual(self.h['docker'].call_args.args[-1],q['ACCOUNT'])
    def test_probe_does_not_print_untrusted_output(self):
        self.h['docker'].return_value=b'private'
        with patch('builtins.print') as log:self.run_action('WEB')
        self.assertNotIn('private',str(log.call_args_list))
        self.assertIn('ASK_UNCONFIRMED',str(log.call_args_list))
    def test_from_browse(self):
        self.h['isolated'].side_effect=[q['BROWSE']]*4
        self.run_action('CHECK')
        self.h['install'].assert_called_once()
    def test_from_legal(self):
        self.h['isolated'].side_effect=[q['LEGAL']]*4
        self.run_action('CHECK')
        self.h['install'].assert_called_once()
    def test_from_ask(self):
        self.h['isolated'].side_effect=[q['ASK']]*4
        self.run_action('CHECK')
        self.h['install'].assert_called_once()
    def test_from_hash(self):
        self.h['isolated'].side_effect=[q['HASH']]*4
        self.h['docker'].return_value=b'PILOT_ACCESS_ACTIVE AI_CONFIG_YES AI_LEFT_9 COURT_MISSING CONTACT_OK MAIL_CONFIG_NO'
        with patch('builtins.print') as log:self.run_action('CHECK')
        self.h['install'].assert_called_once()
        self.assertIn('COURT_MISSING',str(log.call_args_list))
    def test_from_line(self):
        self.h['isolated'].side_effect=[q['LINE']]*4
        self.run_action('CHECK')
        self.h['install'].assert_called_once()
    def test_cancel(self):
        self.run_action('')
        self.h['install'].assert_not_called()
    def test_drift(self):
        self.h['isolated'].side_effect=[q['TALK'],q['DIRECT'],q['TALK'],q['DIRECT']]
        with self.assertRaises(AssertionError):self.run_action('CHECK')
        self.h['install'].assert_not_called()
    def test_restore(self):
        self.h['isolated'].side_effect=[q['CHECK'],q['CHECK'],q['CHECK'],q['CHECK']]
        self.run_action('RESTORE')
        self.assertEqual(self.h['build'].call_args.args[2],{'tests':q['HASH']})
        self.h['install'].assert_called_once()
    def test_metrics(self):
        self.h['isolated'].side_effect=[q['CHECK'],q['CHECK'],q['CHECK'],q['CHECK']]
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
        with self.assertRaises(TimeoutError):self.run_action('CHECK')
        self.assertEqual(q['update'].__globals__['stage'],'MEMBER_AUTH')
        self.h['install'].assert_not_called()

class Lock(unittest.TestCase):
    def test_busy_keeps_other_owner(self):
        import tempfile,fcntl
        with tempfile.NamedTemporaryFile() as first,open(first.name,'a') as second:
            fcntl.flock(first,fcntl.LOCK_EX)
            with self.assertRaisesRegex(RuntimeError,'LOCK_STILL_BUSY_NO_CHANGE'):
                q['acquire'](second,RuntimeError,0.02)
            with self.assertRaises(BlockingIOError):fcntl.flock(second,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def test_wait_then_acquire(self):
        import tempfile,fcntl,threading
        with tempfile.NamedTemporaryFile() as first,open(first.name,'a') as second:
            fcntl.flock(first,fcntl.LOCK_EX)
            task=threading.Timer(.04,lambda:fcntl.flock(first,fcntl.LOCK_UN))
            task.start()
            try:q['acquire'](second,RuntimeError,.25)
            finally:task.join()
            with self.assertRaises(BlockingIOError):fcntl.flock(first,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def test_unanswered_confirmation(self):
        with patch('select.select',return_value=([],[],[])):
            self.assertEqual(q['confirm']('QUIET'),'')
    def test_confirmation(self):
        import io
        with patch('select.select',return_value=([1],[],[])),patch('sys.stdin',io.StringIO('QUIET\n')):
            self.assertEqual(q['confirm']('QUIET'),'QUIET')
