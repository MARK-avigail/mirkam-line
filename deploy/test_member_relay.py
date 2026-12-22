"""Loopback-only integration with two synthetic accounts and the real member menu."""
import runpy,subprocess,tempfile,json,threading,unittest,urllib.parse,http.client
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('yemot-trial.py')))
app="""
import {Store} from './src/mirkam/store.js';
import {Mirkam} from './src/mirkam/service.js';
import {createMirkamServer} from './src/mirkam/http.js';
for(const k of Object.keys(process.env))delete process.env[k];
process.env.YEMOT_MEMBER_MENU_ENABLED='yes';
process.env.YEMOT_MEMBER_MENU_TOKEN='a'.repeat(64);
const store=new Store(process.argv[1]),service=new Mirkam(store),server=createMirkamServer(service);
const enroll=(name,identity)=>service.identity.register({name,identity,prison:'test',prisonerNumber:'123'},'owner');
const a=enroll('ראשון','123456789'),b=enroll('שני','987654321');
server.listen(0,'127.0.0.1',()=>console.log(JSON.stringify([server.address().port,a.user.code,a.pin,b.user.code])));
"""
class Relay(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app=subprocess.Popen(['node','--input-type=module','-e',app,tmp.name],
            cwd=Path(__file__).resolve().parents[1],stdout=subprocess.PIPE)
        self.addCleanup(self.stop)
        self.port,self.code,self.pin,self.other=json.loads(self.app.stdout.readline())
    def stop(self):
        self.app.terminate()
        self.app.wait(timeout=5)
        self.app.stdout.close()
    def start(self,code):
        handler=m['relay_handler']('b'*64,'a'*64,code,self.port)
        self.server=m['http'].server.ThreadingHTTPServer(('127.0.0.1',0),handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
    def send(self,form,status=200):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        try:
            conn.request('POST','/api/yemot/line',urllib.parse.urlencode(form),
                         {'Content-Type':'application/x-www-form-urlencoded'})
            r=conn.getresponse()
            self.assertEqual(r.status,status)
            text=r.read().decode()
            self.assertNotIn('a'*64,text)
            return text
        finally:conn.close()
    def press(self,form,text,value):
        form[m['re'].search('=(ML[a-f0-9]{20}),no,',text)[1]]=value
        return self.send(form)
    def test_member(self):
        self.start(self.code)
        f={'BridgeToken':'b'*64,'ApiCallId':'test'}
        self.send(dict(f,BridgeToken='a'*64),403)
        greeting=self.send(f)
        self.assertIn('ברוכים הבאים למרקם ליין',greeting)
        self.assertIn('שש הספרות של קוד המשתמש',greeting)
        pin=self.press(f,greeting,self.code)
        self.assertIn('הקוד האישי',pin)
        menu=self.press(f,pin,self.pin)
        self.assertIn('המסמכים והעתירות שלי',menu)
        sub=self.press(f,menu,'5')
        self.assertIn('המינוי והשימוש שלי',sub)
        self.assertIn('תקופת ניסיון',self.press(f,sub,'2'))
        self.assertEqual(self.send(dict(f,hangup='yes')),'')
        g={'BridgeToken':'b'*64,'ApiCallId':'another'}
        self.assertEqual(self.press(g,self.send(g),self.other),'go_to_folder=hangup')
    def test_close_unfinished_calls(self):
        self.start(self.code)
        f={'BridgeToken':'b'*64,'ApiCallId':'test'}
        prompt=self.press(f,self.send(f),self.code)
        self.assertIn('המסמכים והעתירות שלי',self.press(f,prompt,self.pin))
        self.server.RequestHandlerClass.finish_calls()
        self.assertEqual(self.send(f),'go_to_folder=hangup')
        self.start(self.code)
        self.assertEqual(self.send({'BridgeToken':'b'*64,'ApiCallId':'test'}),'go_to_folder=hangup')
    def test_greeting(self):
        self.start('')
        f={'BridgeToken':'b'*64,'ApiCallId':'test'}
        self.assertEqual(self.press(f,self.send(f),self.code),'go_to_folder=hangup')
    def test_retry_cannot_switch_user(self):
        self.start(self.code)
        f={'BridgeToken':'b'*64,'ApiCallId':'test'}
        prompt=self.press(f,self.send(f),self.code)
        retry=self.press(f,prompt,'111111' if self.pin!='111111' else '000000')
        self.assertEqual(self.press(f,retry,self.other),'go_to_folder=hangup')
if __name__=='__main__':unittest.main()
