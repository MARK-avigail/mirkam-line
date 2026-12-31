"""Offline provider, Docker and file fixtures for the speech-rate update."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock,patch

m=runpy.run_path(str(Path(__file__).with_name('tts-speed.py')))
Stop=m['Stop']
sample={'type':'api','api_url_post':'yes','api_link':'https://example.test/api/yemot/line',
    'api_add_0':'BridgeToken=PRIVATE','api_log':'no','voice':'Sivan','tts_voice':'Sivan',
    'rate':'-2','tts_rate':'-2','api_phone_send':'yes','title':'PRIVATE'}
fast=dict(sample,rate='1',tts_rate='1')

@patch('time.sleep',lambda _:None)
class TestRate(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.status=sample.copy()
        self.calls=[]
        self.guard=Mock()
        self.output=io.StringIO()
        self.cm=contextlib.redirect_stdout(self.output)
        self.cm.__enter__()
    def tearDown(self):
        self.cm.__exit__(None,None,None)
        self.assertNotIn('PRIVATE',self.output.getvalue())
    def change(self,payload):
        self.calls.append(payload)
        self.status.update(payload)
        return True
    def go(self,write=None,read=None,restore=None):
        return m['transact'](read or (lambda:dict(self.status)),write or self.change,
                             self.guard,self.folder,restore)
    def test_change_idempotence_and_undo(self):
        self.assertEqual(self.go(),'RATE_VERIFIED_LISTEN_TO_CONFIRM')
        self.assertEqual(self.guard.call_count,2)
        self.assertEqual(self.calls,[{'rate':'1','tts_rate':'1'}])
        self.assertEqual(self.status,fast)
        file,=self.folder.iterdir()
        self.assertEqual(file.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(file.read_bytes()),sample)
        self.assertEqual(self.go(),'ALREADY_SET_NO_WRITE')
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.go(restore=file.name),'RESTORE_VERIFIED')
        self.assertEqual(self.status,sample)
        self.assertEqual(len(self.calls),2)
    def test_unchanged_missing_field(self):
        del self.status['rate']
        self.assertEqual(self.go(),'RATE_VERIFIED_LISTEN_TO_CONFIRM')
        self.assertEqual(self.calls,[{'tts_rate':'1'}])
    def test_busy_before_and_at_write(self):
        for results in ([Stop('BUSY')],[None,Stop('BUSY')]):
            self.guard.side_effect=results
            with self.assertRaises(Stop):self.go()
        self.assertFalse(self.calls)
    def test_block_unknown_idle(self):
        app=['f'*64,'now','healthy']
        for reply in (b'BUSY',b'0',b''):
            with patch.dict(m['idle'].__globals__,container=lambda:app, command=lambda *a:reply):
                with self.assertRaises(Stop):m['idle'](app)
    def test_unverified_backup(self):
        with patch.dict(m['transact'].__globals__,load_backup=lambda *a:{}):
            with self.assertRaises(Stop):self.go()
        self.assertFalse(self.calls)
    def test_drift_before_write(self):
        with self.assertRaises(Stop):
            self.go(read=Mock(side_effect=[sample,dict(sample,voice='Changed')]))
        self.assertFalse(self.calls)
    def test_reject_unknown_or_conflicting_rates(self):
        for data in [dict(rate='0'),dict(rate='-999999'),dict(rate=None),
                     dict(rate='4',tts_rate='4'),dict(rate=False,tts_rate=False)]:
            self.status=dict(sample,**data)
            with self.assertRaises(Stop):self.go()
        self.status={}
        with self.assertRaises(Stop):self.go()
        self.assertFalse(self.calls)
    def test_partial_restores_only_our_field(self):
        def partial(payload):
            if not self.calls:
                self.calls.append(payload)
                self.status['rate']='1'
                return True
            return self.change(payload)
        self.assertEqual(self.go(partial),'ROLLBACK_VERIFIED')
        self.assertEqual(self.calls[1],{'rate':'-2'})
        self.assertEqual(self.status,sample)
    def test_busy_during_partial_update_then_manual_restore(self):
        self.guard.side_effect=[None,None,Stop('BUSY')]
        def partial(payload):
            self.calls.append(payload)
            self.status['rate']='1'
            return True
        self.assertEqual(self.go(partial),'UNVERIFIED_REVIEW_BACKUP')
        file,=self.folder.iterdir()
        self.guard.side_effect=None
        self.assertEqual(self.go(restore=file.name),'RESTORE_VERIFIED')
        self.assertEqual(self.calls[1],{'rate':'-2'})
        self.assertEqual(self.status,sample)
    def test_restore_requires_known_rate_values_and_keys(self):
        self.go()
        file,=self.folder.iterdir()
        self.status['rate']='4'
        with self.assertRaises(Stop):self.go(restore=file.name)
        del self.status['rate']
        with self.assertRaises(Stop):self.go(restore=file.name)
        self.assertEqual(len(self.calls),1)
    def test_lost_acknowledgement_restores(self):
        def lost(payload):
            self.change(payload)
            raise TimeoutError()
        self.assertEqual(self.go(lost),'ROLLBACK_VERIFIED')
        self.assertEqual(self.status,sample)
        self.assertEqual(len(self.calls),2)
    def test_no_blind_retry_after_unknown(self):
        writer=Mock(side_effect=TimeoutError())
        self.assertEqual(self.go(writer,Mock(side_effect=[sample,sample]+[TimeoutError()]*3)),
                         'UNVERIFIED_NO_BLIND_RETRY')
        self.assertEqual(writer.call_count,1)
    def test_no_clobber_concurrent_change(self):
        def conflict(payload):
            self.change(payload)
            self.status['voice']='Other'
            return True
        self.assertEqual(self.go(conflict),'CONFLICT_REVIEW_BACKUP')
        self.assertEqual(len(self.calls),1)
    def test_no_clobber_before_rollback(self):
        partial=dict(sample,rate='1')
        self.assertEqual(self.go(read=Mock(side_effect=[sample,sample,partial,partial,partial,fast])),
                         'DRIFT_REVIEW_BACKUP')
        self.assertEqual(len(self.calls),1)
    def test_never_writes_after_reject_unchanged(self):
        writer=Mock(return_value=False)
        self.assertEqual(self.go(writer),'ORIGINAL_VALUES_OBSERVED')
        self.assertEqual(writer.call_count,1)
    def test_provider_guard(self):
        for replacement in [{'api_add_0':'other'},{'api_log':'yes'},{'type':'menu'},
                            {'rate ':'-2'},{'api_link':'https://other.test/'}]:
            with self.assertRaises(Stop):m['validate'](dict(sample,**replacement),sample)
        for replacement in [{'thisPath':'/6'},{'responseStatus':'ERROR'}]:
            root=dict({'responseStatus':'OK','thisPath':'/','extIni':sample},**replacement)
            with self.assertRaises(Stop):m['snapshot']({'query':Mock(return_value=root)},'dummy',sample)
    def test_payload_and_http_status(self):
        conn=Mock()
        provider={'ProviderConnection':Mock(return_value=conn)}
        for code,response,ok in [(200,'ERROR',False),(200,'OK',True),(403,'OK',False)]:
            conn.getresponse.return_value.status=code
            conn.getresponse.return_value.read.return_value=json.dumps({'responseStatus':response}).encode()
            self.assertIs(m['update'](provider,'dummy',{'rate':'1','tts_rate':'1'}),ok)
            args=conn.request.call_args.args
            self.assertEqual(args[:2],('POST','/ym/api/UpdateExtension'))
            self.assertEqual(json.loads(args[2]),{'path':'/','rate':'1','tts_rate':'1'})
        with self.assertRaises(Stop):m['update'](provider,'dummy',{'type':'menu'})
    def test_rollback_file_cannot_be_substituted(self):
        self.go()
        file,=self.folder.iterdir()
        self.status['voice']='someone else'
        with self.assertRaises(Stop):self.go(restore=file.name)
        self.status=fast.copy()
        file.chmod(0o644)
        with self.assertRaises(Stop):self.go(restore=file.name)
        with self.assertRaises(Stop):self.go(restore='../'+file.name)
        self.assertEqual(len(self.calls),1)

if __name__=='__main__':
    unittest.main()
