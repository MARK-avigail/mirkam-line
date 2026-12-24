from pathlib import Path
from unittest.mock import Mock,patch
import runpy,tempfile,json,unittest
def module(n):return runpy.run_path(str(Path(__file__).with_name(n+'.py')))
run=module('phone-field')['run']
cfg=module('yemot-root-settings')['direct_settings']({'type':'menu'},'a'*64,'demo')
before=dict(cfg,title='example')
del before['rate']
after=dict(before,api_phone_send='yes')
@patch('time.sleep',lambda _:None)
class Field(unittest.TestCase):
 def check(self,rows,out,write=False,timeout=False):
    query=Mock(side_effect=[{'thisPath':'/','extIni':f} for f in rows])
    conn=Mock()
    conn.getresponse.return_value.status=200
    conn.getresponse.return_value.read.return_value=b'{"responseStatus":"OK"}'
    if timeout:conn.getresponse.side_effect=TimeoutError
    p=dict(query=query,ProviderConnection=Mock(return_value=conn))
    with tempfile.TemporaryDirectory() as d:
        self.assertEqual(run(p,'key',cfg,Path(d)),out)
        if write:
            args=conn.request.call_args.args
            self.assertEqual(args[:2],('POST','/ym/api/UpdateExtension'))
            self.assertEqual(json.loads(args[2]),dict(path='/',api_phone_send='yes'))
            self.assertEqual(conn.request.call_count,1)
            file=next(Path(d).iterdir())
            self.assertEqual(file.stat().st_mode&0o777,0o600)
            self.assertEqual(json.loads(file.read_bytes()),before)
        else:conn.request.assert_not_called()
 def test_extra_and_missing_optional(self):self.check([before,before,after],'PHONE_SETTING_VERIFIED',True)
 def test_timeout_once(self):self.check([before,before,before,after],'PHONE_SETTING_VERIFIED',True,True)
 def test_drift(self):self.check([before,dict(before,title='new')],'PHONE_DRIFT_NO_WRITE')
 def test_already(self):self.check([after],'PHONE_SETTING_ALREADY_YES')
 def test_other_change(self):self.check([before,before,dict(after,title='new')],'PHONE_READBACK_UNKNOWN_DO_NOT_REPEAT',True)
 def test_target(self):self.check([dict(before,api_link='other')],'CHECK_API_LINK_NO_WRITE')
 def test_token(self):self.check([dict(before,api_add_0='other')],'BRIDGE_UNCONFIRMED_NO_WRITE')
 def test_missing_log(self):self.check([dict(before,api_log='yes')],'CHECK_API_LOG_NO_WRITE')
if __name__=='__main__':unittest.main()
