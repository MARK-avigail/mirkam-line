from pathlib import Path
import runpy,tempfile,unittest,json
from unittest.mock import Mock,patch
def module(file):return runpy.run_path(str(Path(__file__).with_name(file+'.py')))
m=module('number-only')
fields=module('yemot-root-settings')['direct_settings']({'type':'menu'},'a'*64,'demo')
raw=''.join(k+'='+v+'\n' for k,v in fields.items()).encode()
new=raw.replace(b'phone_send=no',b'phone_send=yes')
@patch('time.sleep',lambda t:None)
class Check(unittest.TestCase):
 def test_session(self):
    q=Mock(side_effect=[Exception('GetSession_NETWORK'),{'username':'ok'}])
    self.assertIsNone(m['session'](q,'key','ok'))
    self.assertEqual(m['session'](q,'key','ok'),'PHONE_SESSION_UNCONFIRMED_NO_WRITE')
    self.assertEqual(m['session'](lambda *a:{'username':'other'},'key','ok'),'PHONE_ACCOUNT_MISMATCH_NO_WRITE')
 def test_provider(self):
    b=module('yemot-root-backup')
    t=module('yemot-trial')
    class C:
        data=raw
        writes=0
        def __init__(self,*args,**kw):pass
        def request(self,method,path,body,headers):
            obj=json.loads(body)
            if path.endswith('/UploadTextFile'):
                assert obj==dict(what='ivr2:/ext.ini',contents=new.decode())
                C.data=obj['contents'].encode()
                C.writes+=1
                self.result=b'{"responseStatus":"OK"}'
            else:self.result=C.data
        def getresponse(self):return Mock(status=200,read=lambda n:self.result)
        def close(self):pass
    p=dict(ProviderConnection=C,upload_fields=b['upload_fields'])
    read,_=b['provider_io'](p,'test-secret')
    with tempfile.TemporaryDirectory() as d:
        write=lambda v:t['install_once'](p,'test-secret',v)
        self.assertEqual(m['change'](read,write,d),'PHONE_SETTING_VERIFIED')
        self.assertEqual(next(Path(d).iterdir()).read_bytes(),raw)
        self.assertEqual(m['change'](read,write,d),'PHONE_SETTING_ALREADY_YES')
        self.assertEqual(C.writes,1)
 def test_guard(self):
    with tempfile.TemporaryDirectory() as d:
        for seq in [[raw,raw+b'x'],[raw.replace(b'https:',b'http:')],[raw+b'api_phone_send=no']]:
            write=Mock()
            self.assertIn('NO_WRITE',m['change'](Mock(side_effect=seq),write,d))
            write.assert_not_called()
 def test_no_double_write(self):
    with tempfile.TemporaryDirectory() as d:
        write=Mock(side_effect=TimeoutError)
        self.assertEqual(m['change'](Mock(side_effect=[raw,raw,TimeoutError(),new]),write,d),'PHONE_SETTING_VERIFIED')
        write.assert_called_once_with(new)
if __name__=='__main__':unittest.main()
