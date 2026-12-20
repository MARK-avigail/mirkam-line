import runpy,unittest
from pathlib import Path
from unittest.mock import Mock
p=Path(__file__).parent
a=runpy.run_path(str(p/'check-audio-access.py'))
provider=runpy.run_path(str(p/'connect-yemot.py'))
class Check(unittest.TestCase):
    def test_denied(self):
        self.assertEqual(a['classify'](403,b'private',provider['reason']),'DENIED')
        self.assertEqual(a['classify'](200,b'{"message":"permission denied private"}',provider['reason']),'PROVIDER_ACCESS')
    def test_flag(self):
        self.assertEqual(a['classify'](200,b'type=api\napi_link=https://private',provider['reason']),'ROOT_READ_OK_LOG_SETTING_REVIEW')
    def test_types(self):
        for form in [True,False]:
            c=Mock()
            c.getresponse.return_value.status=200
            c.getresponse.return_value.read.return_value=b'type=api\r\napi_link=https://private\r\napi_log=no\r\n'
            r=a['probe'](dict(provider,ProviderConnection=Mock(return_value=c)),'test',form)
            self.assertEqual(r,'ROOT_READ_OK')
            method,url,body,headers=c.request.call_args.args
            self.assertEqual((method,url),('POST','/ym/api/DownloadFile'))
            self.assertEqual(body,b'path=ivr2%3A%2Fext.ini' if form else b'{"path": "ivr2:/ext.ini"}')
            c.close.assert_called_once()
