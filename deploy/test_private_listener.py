import io
import json
import runpy
from pathlib import Path
from contextlib import redirect_stdout
import unittest
from unittest.mock import patch

m=runpy.run_path(str(Path(__file__).with_name('start-yemot-private.py')))

class Listener(unittest.TestCase):
    def test_caddy_names_only(self):
        def local(port,method,path):
            self.assertEqual((port,method,path),(2019,'GET','/config/apps/http/servers/'))
            route={'match':[{'host':[m['HOST']]}],'handle':[{'routes':[{'match':[{'path':[m['PATH']]}]}]}]}
            return 200,'',json.dumps({'hidden':{'routes':[route]}})
        with patch.dict(m['inspect_caddy'].__globals__,local=local), redirect_stdout(io.StringIO()) as out:
            m['inspect_caddy']()
        self.assertEqual(out.getvalue(),'CADDY_HOST_MATCHES 1\nCADDY_EXACT_PATH_PRESENT\n')

    def test_limit_port_and_remove_only_candidate(self):
        commands=[]
        def run(*cmd,**kwargs):
            commands.append(cmd)
            if cmd[1]=='run':return b'1'*64
            if cmd[1]=='port':return b'0.0.0.0:12345'
            if 'line-ready' in cmd[-1]:return b'["demo","demo","demo"]'
        with self.assertRaisesRegex(ValueError,'PORT_NOT_PRIVATE'):
            m['launch'](run,'image',b'tar',b'script')
        self.assertEqual(commands[-1],('docker','rm','-f','1'*64))
        self.assertIn('127.0.0.1::3186',commands[0])
        self.assertNotIn('--env-file',commands[0])
        self.assertNotIn('--volume',commands[0])

if __name__=='__main__':
    unittest.main()
