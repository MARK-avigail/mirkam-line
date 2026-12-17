import contextlib,io,json,runpy,tempfile,unittest
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('connect-yemot.py')))

class Eight(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.system='0123456789'
        self.key='a'*32
        env=self.folder/'yemot-api.env'
        env.write_text('YEMOT_API_TOKEN='+self.key+'\nYEMOT_SYSTEM_ID='+self.system)
        env.chmod(0o600)
        self.child=dict(thisPath='/8',extIni=dict(type='playfile',title='private'),files=[{}])
    def check(self):
        def ask(action,key,path=None):
            self.assertEqual(key,self.key)
            return {('GetSession',None):dict(username=self.system),
                    ('GetIVR2Dir','/'):dict(thisPath='/',extIni=dict(type='menu',digits='1'),
                        dirs=[dict(name='8',extType='playfile')]),
                    ('GetIVR2Dir','/8'):self.child}[action,path]
        with contextlib.redirect_stdout(io.StringIO()) as output:
            m['inspect_menu'](self.folder,self.system,ask,eight=True)
        return output.getvalue()
    def test_backup(self):
        for i in range(2):
            result=self.check()
            self.assertNotIn('private',result)
            self.assertNotIn(self.key,result)
            self.assertIn('EIGHT_FILES 1',result)
        files=list(self.folder.glob('*.json'))
        self.assertEqual(len(files),2)
        for f in files:
            self.assertEqual(f.stat().st_mode&0o777,0o600)
            self.assertEqual(json.loads(f.read_bytes())['extIni'],self.child['extIni'])
    def test_reject(self):
        for path,kind,title in [('/0','playfile',''),('/8','menu',''),('/8','playfile',self.key)]:
            self.child.update(thisPath=path,extIni=dict(type=kind,title=title))
            with self.assertRaises(m['Stop']):self.check()
        self.assertFalse(list(self.folder.glob('*.json')))
if __name__=='__main__':unittest.main()
