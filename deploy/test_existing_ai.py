import runpy,json,subprocess,os,unittest
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('check-existing-ai.py')))
class Existing(unittest.TestCase):
    def test_classification(self):
        fake='sk-'+'x'*30
        for status,body,key,expect in [
            (401,{'error':{'code':'invalid_api_key','message':fake}},fake,'KEY_REJECTED'),
            (401,{'error':{'message':'IP not authorized'}},fake,'IP_POLICY'),
            (401,{'error':{'message':'project unavailable'}},fake,'ORG_OR_PROJECT'),
            (403,{'error':{'message':'missing scopes'}},fake,'MODEL_LIST_PERMISSION'),
            (429,{'error':{'code':'insufficient_quota'}},fake,'CHECK_BILLING_LIMIT'),
            (200,{'data':[{'id':'gpt-transcribe'}]},fake,'AUTH_OK'),
            (200,{'data':[]},'"Bearer '+fake+'"','FORMAT_FIX_VERIFIED'),
            (200,{},'wrong','FORMAT_REVIEW')]:
            stub="""const fetch=async (url,o)=>{
            if(url!=='https://api.openai.com/v1/models'||o.redirect!=='error'||o.method!=='GET'||
               o.headers.Authorization!=='Bearer sk-'+'x'.repeat(30))throw Error();
            return {status:%d,ok:%s,json:async()=>%s};};"""%(status,json.dumps(status==200),'('+json.dumps(body)+')')
            out=subprocess.check_output(['node','-e',stub+m['NODE']],env={'PATH':os.environ['PATH'],'OPENAI_API_KEY':key})
            self.assertNotIn(fake.encode(),out)
            self.assertIn('OPENAI_'+expect,m['summary'](out))
    def test_no_unfiltered_output(self):
        with self.assertRaises(ValueError):m['summary']('["untrusted"]')
