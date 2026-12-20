import unittest,runpy,os,tempfile,subprocess
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('line-auth-status.py')))
class Auth(unittest.TestCase):
    def test_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'runtime.env'
            row='OPENAI_API_KEY=sk-'+'x'*32
            f.write_text(row+'\n');f.chmod(0o600)
            self.assertEqual(m['config'](f,[row]),'CONFIG_MATCH')
            self.assertEqual(m['config'](f,[row+'x']),'CONFIG_MISMATCH')
            self.assertEqual(m['config'](f,[row,row]),'SETTING_MISSING_OR_DUPLICATE')
    def test_redaction(self):
        stub="""const fetch=async(url,opts)=>{
          if(opts.redirect!=='error'||opts.method!=='POST')throw Error();
          if(url==='https://api.openai.com/v1/chat/completions'&&opts.body==='{}')
            return {status:401,headers:new Headers(),text:async()=>JSON.stringify({detail:'invalid api key SECRET'})};
          if(url==='https://api.openai.com/v1/audio/transcriptions'&&opts.body instanceof FormData&&![...opts.body].length)
            return {status:400,headers:new Headers(),text:async()=>JSON.stringify({error:{type:'invalid_request_error',message:'SECRET'}})};
          throw Error();
        };"""
        raw=subprocess.check_output(['node','-e',stub+m['NODE']],env={'PATH':os.environ['PATH']})
        self.assertNotIn(b'SECRET',raw)
        self.assertEqual(m['report'](raw),'CHAT 401 KEY_REJECTED -\nAUDIO 400 INPUT_VALIDATION -')
        with self.assertRaises(ValueError):m['report']('[[401,"SECRET","-"],[400,"EMPTY","-"]]')
