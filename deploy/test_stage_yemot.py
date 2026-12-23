import contextlib
import io
from pathlib import Path
import runpy
import tempfile
import unittest

stage=runpy.run_path(str(Path(__file__).with_name('stage-yemot-line.py')))

class Stage(unittest.TestCase):
    def test_private_no_overwrite(self):
        with tempfile.TemporaryDirectory() as path, contextlib.redirect_stdout(io.StringIO()):
            folder=Path(path)
            stage['save'](folder,b'one')
            stage['save'](folder,b'one')
            with self.assertRaises(stage['Stop']):
                stage['save'](folder,b'two')
            target,=folder.glob('*.tar')
            self.assertEqual(target.read_bytes(),b'one')
            self.assertEqual(target.stat().st_mode & 0o777,0o600)

    def test_no_secret_metadata(self):
        with tempfile.TemporaryDirectory() as path, contextlib.redirect_stdout(io.StringIO()) as output:
            folder=Path(path)
            snapshot=folder/'yemot-root-example.json'
            snapshot.write_text('{"extIni":{"type":"menu","title":"private","private":"private"},"directories":[]}')
            snapshot.chmod(0o600)
            stage['inventory'](folder)
            self.assertIn('KNOWN title OTHER 1',output.getvalue())
            self.assertNotIn('private',output.getvalue())

    def test_no_unrecognized_image(self):
        with self.assertRaises(stage['Stop']):
            stage['verify']('latest',b'none')

if __name__=='__main__':
    unittest.main()
