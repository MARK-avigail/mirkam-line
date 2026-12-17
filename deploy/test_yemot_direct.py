import runpy,unittest
from pathlib import Path

m=runpy.run_path(str(Path(__file__).with_name('yemot-root-settings.py')))
build=m['direct_settings']
check=m['check_readback']
token='b'*64

class Direct(unittest.TestCase):
    def test_direct(self):
        root={'type':'menu','digits':'1'}
        s=build(root,token,'management')
        self.assertEqual(root,{'type':'menu','digits':'1'})
        self.assertEqual(s['api_end_goto'],'hangup')
        self.assertEqual(s['api_log'],'no')
        for prefix in ('','tts_'):
            self.assertEqual(s[prefix+'voice'],'Sivan')
            self.assertEqual(s[prefix+'rate'],'-3')
        self.assertEqual(s['api_url_post'],'yes')
        self.assertEqual(s['api_add_0'],'BridgeToken='+token)
        self.assertTrue(s['api_link'].endswith('/api/yemot/line'))
        self.assertNotIn('api_call_id_send',s)
        self.assertNotIn('api_hangup_send',s)
        self.assertEqual(s['api_phone_send'],'no')
        check(dict(root,**s),s)
        for k in s:
            changed=dict(s)
            del changed[k]
            with self.assertRaises(ValueError):check(changed,s)
        for k in ['api_answer_OK','api_add_1','API_HANGUP_LINK','api_call_id_send','say_api_answer']:
            with self.assertRaises(ValueError):check({**s,k:'unexpected'},s)
            with self.assertRaises(ValueError):build({**root,k:'unexpected'},token,'management')

    def test_fail_closed(self):
        for root,value,admin in [({},token,'admin'),({'type':'menu'},token,token),
                ({'type':'menu'},token+'\n','admin'),({'type':'api'},token,'admin')]:
            with self.assertRaises(ValueError) as err:build(root,value,admin)
            self.assertNotIn(token,str(err.exception))

if __name__=='__main__':unittest.main()
