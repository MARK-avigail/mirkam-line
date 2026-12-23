import io,runpy,socket,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout

def load(name):return runpy.run_path(str(Path(__file__).with_name(name+'.py')))
trial=load('yemot-trial')
backup=load('yemot-root-backup')
settings=load('yemot-root-settings')
original=b'; original\r\ntype=menu\r\n'

class Trial(unittest.TestCase):
    def run_trial(self,event):
        with tempfile.TemporaryDirectory() as folder,redirect_stdout(io.StringIO()) as logs:
            b=dict(backup,PRIVATE=Path(folder))
            b['save'](Path(folder),lambda:original)
            writes=[]
            current=[original]
            def write(data):
                writes.append(data)
                current[0]=data
            def install(p,key,data):
                write(data)
                if event=='ambiguous':raise TimeoutError
            b['provider_io']=lambda *args:(lambda:current[0],write)
            b['helper']=lambda:{'query':lambda *args:dict(username=b['SYSTEM'])}
            modules={trial['BACKUP']:b,trial['SETTINGS']:settings,trial['HTTPS']:{}}
            errors=[]
            def worker():
                with peer:
                    try:trial['serve'](peer)
                    except Exception as e:errors.append(e)
            def line(h,fn):fn('000001','123456','b'*64)
            with patch.dict(trial['serve'].__globals__,module=modules.get,line=line,
                            install_once=install,SECONDS=.1):
                client,peer=self.pair()
                client.settimeout(2)
                t=threading.Thread(target=worker,daemon=True)
                t.start()
                client.sendall(b'a'*32+b'\n')
                self.assertEqual(client.recv(512),b'READY\n',errors)
                if event=='expired':
                    client.sendall(b'EXPIRED\n')
                    self.assertIn(b'START_EXPIRED_NO_CHANGE',client.recv(512))
                elif event=='cancel':client.close()
                else:
                    client.sendall(b'START\n')
                    if event!='ambiguous':
                        self.assertIn(b'CALL_NOW',client.recv(512))
                        if event=='drift':current[0]=b'type=menu\ntitle=other'
                        if event=='disconnect':client.close()
                        elif event!='timeout':client.sendall(b'E')
                t.join(2)
                self.assertFalse(t.is_alive())
            if event in ('cancel','expired'):self.assertEqual(writes,[])
            elif event=='drift':
                self.assertEqual(len(writes),1)
                self.assertIn('URGENT_ROOT_RESTORE_UNCONFIRMED',logs.getvalue())
            else:
                self.assertEqual(len(writes),2)
                self.assertIn(b'api_end_goto=hangup\n',writes[0])
                self.assertEqual(current[0],original)
                self.assertIn('ROOT_ORIGINAL_VERIFIED',logs.getvalue())
                if event!='ambiguous':self.assertFalse(errors)
            for secret in ['a'*32,'b'*64,'123456']:self.assertNotIn(secret,logs.getvalue())

    def pair(self):
        from contextlib import ExitStack
        stack=ExitStack()
        self.addCleanup(stack.close)
        return tuple(stack.enter_context(s) for s in socket.socketpair())

    def test_upload_contract_and_recovery(self):
        import json
        from unittest.mock import Mock
        conn=Mock()
        res=conn.getresponse.return_value
        res.status=200
        res.read.return_value=b'{"responseStatus":"OK"}'
        provider={'ProviderConnection':Mock(return_value=conn),'upload_fields':backup['upload_fields'],
                  'reason':lambda result:'PARAMETER'}
        key='a'*32
        demo=b'type=api\napi_end_goto=hangup\napi_log=no\n'
        trial['install_once'](provider,key,demo)
        _,restore=backup['provider_io'](provider,key)
        restore(original)
        self.assertEqual(conn.request.call_count,2)
        for req,content in zip(conn.request.call_args_list,[demo,original]):
            self.assertEqual(req.args[:2],('POST','/ym/api/UploadTextFile'))
            self.assertEqual(json.loads(req.args[2]),{'what':'ivr2:/ext.ini','contents':content.decode()})
            self.assertEqual(req.args[3]['Authorization'],key)
        res.read.return_value=json.dumps(dict(responseStatus='ERROR',message=key)).encode()
        with self.assertRaisesRegex(trial['UploadProblem'],'^UPLOAD_ERROR_PARAMETER$'):
            trial['install_once'](provider,key,demo)

    def test_crlf_restore(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as folder:
            path=backup['save'](Path(folder),lambda:original)
            demo=b'type=api\napi_end_goto=hangup\napi_log=no\n'
            crlf=demo.replace(b'\n',b'\r\n')
            w=Mock()
            backup['restore'](path,demo,Mock(side_effect=[crlf,crlf,original]),w)
            w.assert_called_once_with(original)

    def test_trial(self):
        for event in ('expired','cancel','normal','timeout','disconnect','ambiguous','drift'):
            with self.subTest(event=event):self.run_trial(event)
if __name__=='__main__':unittest.main()
