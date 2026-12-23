"""Opt-in isolated loopback test with the local Caddy binary and no provider traffic."""
import http.client
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,os,runpy,socket,subprocess,tempfile,threading,time,unittest
from pathlib import Path

menu_proxy=runpy.run_path(str(Path(__file__).with_name('yemot-https-test.py')))['menu_proxy']

class Backend(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        code=int(self.headers['Test-Code'])
        if not code:
            time.sleep(4)
            return
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b'upstream')

@unittest.skipUnless(os.environ.get('TEST_CADDY_BIN'),'requires TEST_CADDY_BIN')
class Outage(unittest.TestCase):
    def test_proxy(self):
        backend=ThreadingHTTPServer(('127.0.0.1',0),Backend)
        self.addCleanup(backend.server_close)
        threading.Thread(target=backend.serve_forever,daemon=True).start()
        self.addCleanup(backend.shutdown)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        route={'match':[{'path':['/api/yemot/line'],'method':['POST']}],
               'handle':[menu_proxy(backend.server_port)],'terminal':True}
        other={'handle':[{'handler':'static_response','body':'other'}]}
        config={'admin':{'disabled':True},'apps':{'http':{'servers':{'demo':{
            'listen':['127.0.0.1:'+str(port)],'routes':[route,other]}}}}}
        def check(code,status,body,path='/api/yemot/line'):
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=6)
            try:
                conn.request('POST',path,headers={'Test-Code':str(code)})
                response=conn.getresponse()
                self.assertEqual((response.status,response.read()),(status,body))
                if body==end:
                    self.assertEqual(response.getheader('Cache-Control'),'no-store')
                    self.assertEqual(response.getheader('Content-Type'),'text/plain; charset=utf-8')
            finally:conn.close()
        end=b'go_to_folder=hangup'
        with tempfile.TemporaryDirectory() as d:
            Path(d,'test.json').write_text(json.dumps(config))
            p=subprocess.Popen([os.environ['TEST_CADDY_BIN'],'run','--config','test.json'],cwd=d,env={'HOME':d})
            try:
                for _ in range(100):
                    self.assertIsNone(p.poll())
                    try:check(200,200,b'other','/');break
                    except ConnectionRefusedError:time.sleep(.03)
                for code in (200,403):check(code,code,b'upstream')
                for code in (500,503,0):check(code,200,end)
                backend.shutdown()
                backend.server_close()
                check(200,200,end)
                check(200,200,b'other','/')
            finally:
                p.terminate()
                p.wait(timeout=5)

if __name__=='__main__':unittest.main()
