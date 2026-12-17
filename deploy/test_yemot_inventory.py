import contextlib,io,runpy,unittest
from pathlib import Path
from unittest.mock import patch
m=runpy.run_path(str(Path(__file__).with_name('connect-yemot.py')))

class Inventory(unittest.TestCase):
    def test_no_writes_and_no_admin(self):
        seen=[]
        root=dict(extIni={'type':'menu','digits':'1'},thisPath='ivr2:/',
            dirs=[dict(name=str(i),extType='playfile') for i in range(10)])
        def ask(action,key,path):
            self.assertEqual(action,'GetIVR2Dir')
            self.assertEqual(key,'private')
            seen.append(path)
            item=dict(thisPath=path,extIni={'type':'playfile','title':'private'},
                      files=[],messages=[],html=[],dirs=[],ini=[{'name':'ext.ini'}])
            d=path[-1]
            if d=='2':item['files']=[{'name':'private'}]
            if d=='3':item['dirs']=[{'name':'private'}]
            if d=='4':item['thisPath']='/0'
            if d=='5':del item['files']
            if d=='6':item['extIni']['go_to_folder']='/0'
            if d=='7':item['messages']=[{}]
            return item
        with contextlib.redirect_stdout(io.StringIO()) as output:
            m['inventory_playback'](root,'private',ask)
        self.assertEqual(seen,['ivr2:/'+d for d in '12345678'])
        self.assertNotIn('private',output.getvalue())
        for line in ['NO_LISTED_CONTENT 1,8','CONTENT_PRESENT 2,3,7','CHECK_REQUIRED 4,5,6']:
            self.assertIn(line,output.getvalue())

    def test_restrict_paths_and_actions(self):
        with patch('urllib.request.build_opener') as opener:
            for action,path in [('UpdateExtension','/1'),('GetIVR2Dir','/0'),('GetIVR2Dir','ivr2:/9'),('GetIVR2Dir','/1/1')]:
                with self.assertRaises(m['Stop']):m['query'](action,'dummy',path)
            opener.assert_not_called()

if __name__=='__main__':unittest.main()
