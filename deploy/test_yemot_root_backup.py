import tempfile,unittest,runpy
from pathlib import Path
from unittest.mock import Mock
m=runpy.run_path(str(Path(__file__).with_name('yemot-root-backup.py')))
raw='; הגדרות\r\ntype=menu\r\ndigits=1\r\n'.encode()
live=b'type=api\napi_end_goto=hangup\napi_log=no\n'

class Backup(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=m['save'](self.folder,lambda:raw)
    def test_exact(self):
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        self.assertEqual(self.path,m['save'](self.folder,lambda:raw))
        w=Mock()
        self.assertEqual(m['restore'](self.path,live,Mock(side_effect=[live,live,raw]),w),'ORIGINAL_BYTES_VERIFIED')
        w.assert_called_once_with(raw)
        self.assertEqual(m['restore'](self.path,live,lambda:raw,w),'ALREADY_ORIGINAL')
        w.assert_called_once()
    def test_block(self):
        for content in [b'{}',b'type=menu\nTYPE=api',live,raw+b'api_link=X']:
            with self.assertRaises(m['Stop']):m['save'](self.folder,lambda:content)
        with self.assertRaises(m['Stop']):m['save'](self.folder,Mock(side_effect=[raw,raw+b' ']))
        w=Mock()
        with self.assertRaises(m['Stop']):m['restore'](self.path,live,Mock(side_effect=[live,live+b' ']),w)
        self.path.write_bytes(raw+b' ')
        with self.assertRaises(m['Stop']):m['restore'](self.path,live,lambda:live,w)
        w.assert_not_called()
    def test_ambiguous(self):
        w=Mock(side_effect=TimeoutError)
        with self.assertRaisesRegex(m['Stop'],'RESTORE_UNCONFIRMED'):
            m['restore'](self.path,live,lambda:live,w)
        w.assert_called_once_with(raw)
    def test_download_only(self):
        c=Mock()
        c.getresponse.return_value.status=200
        c.getresponse.return_value.read.return_value=raw
        read,_=m['provider_io']({'ProviderConnection':Mock(return_value=c)},'x'*40)
        m['save'](self.folder,read)
        self.assertEqual(c.request.call_count,2)
        for call in c.request.call_args_list:
            self.assertEqual(call.args[:3],('POST','/ym/api/DownloadFile',b'{"path": "ivr2:/ext.ini"}'))

if __name__=='__main__':unittest.main()
