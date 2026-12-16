"""Offline tests for the private setup. No provider or server access."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

setup = runpy.run_path(str(Path(__file__).with_name('connect-yemot.py')))


class RootTest(unittest.TestCase):
    def check_root(self, errors, expected, paths):
        key = 'dummy-' + 'z' * 48
        system = '0000000000'
        reads = []
        def reply(req, timeout):
            self.assertEqual(req.get_header('Authorization'), key)
            self.assertNotIn(key, req.full_url)
            self.assertNotIn(key.encode(), req.data)
            if req.full_url.endswith('/GetSession'):
                body = dict(responseStatus='OK', username=system)
            else:
                self.assertTrue(req.full_url.endswith('/GetIVR2Dir'))
                path = json.loads(req.data)['path']
                reads.append(path)
                if errors:
                    body = dict(responseStatus='ERROR', message=errors.pop(0)+' '+key)
                else:
                    body = dict(responseStatus='OK', thisPath=path, dirs=[], extIni={'type':'menu'})
            response = io.BytesIO(json.dumps(body).encode())
            response.status = 200
            return response
        with tempfile.TemporaryDirectory() as folder, patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect = reply
            output = io.StringIO()
            target = Path(folder)/'yemot-api.env'
            with contextlib.redirect_stdout(output):
                if expected:
                    with self.assertRaisesRegex(setup['Stop'], expected):
                        setup['connect'](Path(folder), system, key)
                    self.assertFalse(target.exists())
                else:
                    setup['connect'](Path(folder), system, key)
                    self.assertIn('YEMOT_ROOT_PATH='+paths[-1], target.read_text().splitlines())
            self.assertEqual(reads, paths)
            self.assertNotIn(key, output.getvalue())

    def test_full_path(self):
        self.check_root([], None, ['ivr2:/'])

    def test_short_path(self):
        self.check_root(['Invalid path'], None, ['ivr2:/','/'])

    def test_missing(self):
        self.check_root(['Extension does not exist']*2, 'ROOT_UNRESOLVED', ['ivr2:/','/'])

    def test_no_retry(self):
        for msg in ['Access denied','Invalid token','Unknown error','Rate limit']:
            with self.subTest(msg=msg):
                self.check_root([msg], 'GetIVR2Dir_ERROR', ['ivr2:/'])


if __name__ == '__main__':
    unittest.main()
