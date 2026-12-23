import runpy, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock

def module(name):
    return runpy.run_path(str(Path(__file__).with_name(name+'.py')))

p = module('yemot-permanent')
b = module('yemot-root-backup')
raw = b'type=menu\ndigits=1\n'
fields = module('yemot-root-settings')['direct_settings'](b['original'](raw),'a'*64,'dummy')
live = ''.join(k+'='+v+'\n' for k,v in fields.items()).encode()

class Permanent(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.current = raw
        self.path = b['save'](Path(temp.name),lambda:raw)
        self.write = Mock(side_effect=lambda data:setattr(self,'current',data))
        self.verify = Mock()
        self.ask = Mock(return_value='LIVE')

    def switch(self, action='--connect'):
        p['transact'](action,b,self.path,live,lambda:self.current,self.write,self.write,
                      self.verify,self.ask,lambda:None)

    def test_persists_and_repeat(self):
        self.switch()
        self.assertEqual(self.current,live)
        self.switch()
        self.write.assert_called_once_with(live)
        self.assertEqual(self.ask.call_count,1)

    def test_restore_offline(self):
        self.current = live
        self.ask.return_value = 'RESTORE'
        self.verify.side_effect = TimeoutError
        self.switch('--restore')
        self.write.assert_called_once_with(raw)

    def test_failure_restores(self):
        self.verify.side_effect = [None,None,TimeoutError]
        with self.assertRaises(TimeoutError): self.switch()
        self.assertEqual(self.current,raw)
        self.assertEqual(self.write.call_count,2)

    def test_drift(self):
        self.ask.side_effect = lambda _:setattr(self,'current',b'changed') or 'LIVE'
        with self.assertRaises(ValueError): self.switch()
        self.write.assert_not_called()

    def test_concurrent_edit_after_write(self):
        self.write.side_effect = lambda _:setattr(self,'current',b'changed')
        with self.assertRaises(ValueError): self.switch()
        self.write.assert_called_once_with(live)

    def test_cancel(self):
        self.ask.return_value = 'START'
        with self.assertRaises(ValueError): self.switch()
        self.write.assert_not_called()

    def test_bad_prompt_closes(self):
        send = Mock(side_effect=[(200,'text/plain',b'bad'),(200,'text/plain',b'')])
        with self.assertRaises(ValueError): p['probe']({'https':send,'PATH':'/'},'dummy')
        self.assertEqual(send.call_args.args[-1]['hangup'],'yes')

class Direct(module('test_member_relay')['Relay']):
    def test_direct(self):
        import http.client, urllib.parse
        def send(method,path,proof,form):
            conn = http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
            try:
                conn.request(method,path,urllib.parse.urlencode(form),
                             {'Content-Type':'application/x-www-form-urlencoded'})
                response = conn.getresponse()
                return response.status,response.getheader('Content-Type'),response.read()
            finally:
                conn.close()
        for _ in range(3):
            p['probe']({'https':send,'PATH':'/api/yemot/line'},'a'*64,True)

class EntryAudit(unittest.TestCase):
    def test_classifies_without_writing(self):
        from unittest.mock import patch
        audit = p['audit_entry']
        for root,expected in [(live,'ROOT_DIRECT_API_MATCH'),(raw,'ROOT_ORIGINAL_MENU_FOUND'),
                              (b'unexpected','ROOT_DIFFERENT_REVIEW_REQUIRED')]:
            report = Mock()
            with patch.dict(audit.__globals__,report=report):
                audit(lambda:root,raw,live,lambda:None)
            self.assertEqual(report.call_args_list[0].args,(expected,))
        with self.assertRaisesRegex(ValueError,'ROOT_CHANGED_NO_WRITE'):
            audit(Mock(side_effect=[live,raw]),raw,live,lambda:None)
    def test_prepend_gate_fails(self):
        text='read=t-לכניסה הקישו 1.t-תפריט מידע בלבד=ML'+'a'*20+',no,6,1,10,No,no,no,,,1,Ok,EMPTY,'
        send=Mock(side_effect=[(200,'text/plain',text.encode()),(200,'text/plain',b'')])
        with self.assertRaisesRegex(ValueError,'GREETING_DIFFERS'):
            p['probe']({'https':send,'PATH':'/'},'dummy',True)
        self.assertEqual(send.call_count,2)
