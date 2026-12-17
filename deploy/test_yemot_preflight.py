"""Offline checks for the post-activation preflight."""
import contextlib
import io
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

setup=runpy.run_path(str(Path(__file__).with_name('connect-yemot.py')))

class PreflightTest(unittest.TestCase):
    def test_menu(self):
        key='synthetic-'+'a'*40
        system='0000000000'
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            target=folder/'yemot-api.env'
            original=f'YEMOT_API_TOKEN={key}\nYEMOT_SYSTEM_ID={system}\nYEMOT_ROOT_PATH=ivr2:/\n'
            target.write_text(original)
            target.chmod(0o600)
            menu=dict(thisPath='/',extIni={'type':'menu'},dirs=[dict(name=str(n)) for n in range(10)])
            calls=[]
            def ask(action,token,path=None):
                self.assertEqual(token,key)
                calls.append((action,path))
                return dict(username=system) if action=='GetSession' else menu
            with contextlib.redirect_stdout(io.StringIO()) as output:
                setup['inspect_menu'](folder,system,ask)
            self.assertEqual(calls,[('GetSession',None),('GetIVR2Dir','ivr2:/')])
            self.assertIn('ALL_DIGITS_OCCUPIED',output.getvalue())
            self.assertNotIn(key,output.getvalue())
            menu['extIni']['api_add_0']='dummy-value'
            with contextlib.redirect_stdout(io.StringIO()) as saved:
                for _ in range(2):
                    setup['inspect_menu'](folder,system,ask,snapshot=True)
            self.assertNotIn('dummy-value',saved.getvalue())
            self.assertNotIn(key,saved.getvalue())
            copies=list(folder.glob('yemot-root-*.json'))
            self.assertEqual(len(copies),2)
            for copy in copies:
                self.assertEqual(copy.stat().st_mode & 0o777,0o600)
                self.assertNotIn(key,copy.read_text())
                self.assertIn('dummy-value',copy.read_text())
            menu['extIni']['type']='api'
            with self.assertRaisesRegex(setup['Stop'],'UNVERIFIED_MENU'):
                setup['inspect_menu'](folder,system,ask)
            target.chmod(0o644)
            with self.assertRaisesRegex(setup['Stop'],'CHECK_PRIVATE_PERMISSIONS'):
                setup['inspect_menu'](folder,system,ask)
            self.assertEqual(target.read_text(),original)

    def test_bridge(self):
        check=Path(__file__).resolve().parents[1]/'scripts/check-yemot-public.mjs'
        run=subprocess.run
        def fake(cmd,input,**kwargs):
            self.assertEqual(cmd[:4],['docker','exec','-i','mirkam-line'])
            stub="""
let n=0;
globalThis.fetch=async (url,{body})=>{
  if (!url.endsWith('/api/yemot/incoming')) throw Error();
  if (++n===1 && !body.has('BridgeToken')) return new Response('',{status:403});
  if (body.get('BridgeToken')!=='f'.repeat(64)) throw Error();
  if (n===2) return new Response('read=t-test=MirkamTestDigit,no,1,1,10,No');
  if (n===3 && body.get('MirkamTestDigit')==='1') return new Response('id_list_message=t-החיבור למרקם ליין הצליח');
  if (n===4 && body.get('hangup')==='yes') return new Response('');
  throw Error();
};
"""
            return run(cmd[4:],input=stub.encode()+input,env={'PATH':__import__('os').environ['PATH'],'YEMOT_BRIDGE_TOKEN':key},**kwargs)
        with patch('subprocess.check_output',return_value=check.read_bytes()),patch('subprocess.run',side_effect=fake):
            key='f'*64
            setup['check_bridge']()
            key=''
            with self.assertRaisesRegex(setup['Stop'],'BRIDGE_CHECK_FAILED'):
                setup['check_bridge']()

if __name__=='__main__':
    unittest.main()
