import json,os,runpy,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
m=runpy.run_path(str(Path(__file__).with_name('line-connections.py')))
class Checks(unittest.TestCase):
    def test_no_credentials_or_network(self):
        out=subprocess.check_output(['node','--input-type=module','-e',m['NODE']],env={'PATH':os.environ['PATH']})
        self.assertIn('FAX_CREDENTIALS INCOMPLETE',m['summary'](out))
    def test_mock_services(self):
        js=m['NODE'].replace("(await import('nodemailer')).default","({createTransport:()=>({verify:async()=>true,close(){}})})")
        js="const fetch=async()=>({ok:true,json:async()=>({data:[{id:'gpt-4.1'}]})});"+js
        out=subprocess.check_output(['node','--input-type=module','-e',js],env=dict(PATH=os.environ['PATH'],SMTP_USER='u',SMTP_PASS='dummy',SMTP_HOST='example.test',OPENAI_API_KEY='dummy'))
        result=m['summary'](out)
        self.assertIn('SMTP LOGIN_OK',result)
        self.assertIn('CHAT_MODEL LISTED',result)
        self.assertIn('TRANSCRIPTION_MODEL NOT_LISTED',result)
        with self.assertRaises(ValueError):m['summary'](json.dumps(['dummy']*6))
    def test_yemot(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            file=folder/'yemot-api.env'
            file.write_text('YEMOT_SYSTEM_ID=123\nYEMOT_API_TOKEN='+'a'*40)
            file.chmod(0o600)
            write=Mock()
            read=Mock(return_value=b'type=api\napi_log=no\n')
            b=dict(PRIVATE=folder,SYSTEM='123',helper=lambda:dict(query=lambda *args:dict(username='123')),provider_io=lambda *args:(read,write))
            self.assertEqual(m['yemot'](b),'YEMOT_ROOT_DOWNLOAD_OK')
            read.side_effect=OSError()
            self.assertEqual(m['yemot'](b),'YEMOT_ROOT_DOWNLOAD_UNCONFIRMED')
            write.assert_not_called()
            file.chmod(0o644)
            with self.assertRaises(ValueError):m['yemot'](b)
