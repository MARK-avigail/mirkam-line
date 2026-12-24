import unittest,runpy,tempfile
from unittest.mock import Mock,patch
from pathlib import Path
def load(n):return runpy.run_path(str(Path(__file__).with_name(n+'.py')))
run=load('number-directory')['run']
change=load('number-only')['change']
fields=load('yemot-root-settings')['direct_settings']({'type':'menu'},'a'*64,'demo')
def row(**extra):return {'thisPath':'/','extIni':dict(fields,**extra)}
yes=row(api_phone_send='yes')
@patch('time.sleep',lambda n:None)
class Test(unittest.TestCase):
 def attempt(self,reads,write,folder):
    return run(change,Mock(side_effect=reads),'test',fields,folder,write)
 def test_success(self):
    with tempfile.TemporaryDirectory() as d:
        write=Mock(side_effect=TimeoutError)
        self.assertEqual(self.attempt([Exception('GetIVR2Dir_NETWORK'),row(),row(),yes],write,d),'PHONE_SETTING_VERIFIED')
        raw=next(Path(d).iterdir()).read_bytes()
        write.assert_called_once_with(raw.replace(b'api_phone_send=no',b'api_phone_send=yes'))
 def test_no_change(self):
    for seq in [[row(api_link='https://example.org')],[row(api_add_0='redacted')],[row(),row(extra='x')],[row(),yes],[Exception('GetIVR2Dir_HTTP_403')],[yes]]:
        with tempfile.TemporaryDirectory() as d:
            write=Mock()
            result=self.attempt(seq,write,d)
            self.assertTrue(result.endswith('_NO_WRITE') or result=='PHONE_SETTING_ALREADY_YES')
            write.assert_not_called()
 def test_unverified(self):
    with tempfile.TemporaryDirectory() as d:
        write=Mock()
        self.assertEqual(self.attempt([row(),row(),{}, {}, {}],write,d),'PHONE_READBACK_UNKNOWN_DO_NOT_REPEAT')
        self.assertEqual(write.call_count,1)
if __name__=='__main__':unittest.main()
