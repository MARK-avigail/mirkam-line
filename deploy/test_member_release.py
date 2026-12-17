"""Simulate Docker failures without mounting real customer data."""
from pathlib import Path
import tempfile,unittest,runpy
from unittest.mock import patch,Mock
m=runpy.run_path(str(Path(__file__).with_name('member-release.py')))
install=m['install']
class Deployment(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder=Path(tmp.name)
        (folder/'runtime.env').write_text('ENV=dummy')
        self.new='a'*64
        self.current='old'
        self.running={'old'}
        self.fax=('fax','start')
        self.ops=[]
        self.layout=Mock(return_value=('old','fax'))
        self.restore=Mock()
        hooks=patch.dict(install.__globals__,PRIVATE=folder,inspect=self.inspect,docker=self.docker,
            layout=self.layout,health=lambda name:self.fax,backup=Mock(),wait_healthy=self.restore)
        hooks.start();self.addCleanup(hooks.stop)
        stop=patch('signal.signal')
        stop.start();self.addCleanup(stop.stop)
    def inspect(self,cid):
        return {'Name':'/mirkam-line' if self.current==cid else '/renamed',
            'Config':{'Env':['ENV=dummy']},'Mounts':[],
            'HostConfig':{'Privileged':False,'RestartPolicy':{'Name':'unless-stopped'}},
            'State':{'Running':cid in self.running,'ExitCode':0}}
    def docker(self,action,*args):
        self.ops.append((action,args))
        if action=='create':return self.new.encode()
        if action=='stop':self.running.remove(args[-1])
        if action=='rename':self.current=args[0] if args[1]=='mirkam-line' else None
        if action=='start':self.running.add(args[0])
        if action=='rm':self.assertEqual(args[0],self.new)
        self.assertNotIn('fax',args)
    def test_failed_check_recovers_old(self):
        self.restore.side_effect=[m['Stop']('HEALTH_TIMEOUT'),None]
        with self.assertRaisesRegex(m['Stop'],'HEALTH_TIMEOUT'):install('old','image',self.fax)
        self.assertEqual(self.current,'old')
        self.assertEqual(self.running,{'old'})
        self.restore.assert_called_with('old')
    def test_drift_never_stops(self):
        self.layout.return_value=('changed','fax')
        with self.assertRaisesRegex(m['Stop'],'LAYOUT_DRIFT'):install('old','image',self.fax)
        self.assertEqual([op for op,_ in self.ops],['create','rm'])
    def test_backup_failure_restarts_without_replacing(self):
        install.__globals__['backup'].side_effect=OSError()
        with self.assertRaises(OSError):install('old','image',self.fax)
        self.assertEqual(self.running,{'old'})
        self.assertFalse(any(a=='rename' for a,_ in self.ops))
if __name__=='__main__':unittest.main()
