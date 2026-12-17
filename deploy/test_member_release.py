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
    def test_key_is_stable_and_private(self):
        g=install.__globals__
        settings=g['member_config']()
        path=g['PRIVATE']/'member.env'
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(g['member_config'](),settings)
        self.assertRegex(settings[1],r'^YEMOT_MEMBER_MENU_TOKEN=[a-f0-9]{64}$')
        layout=runpy.run_path(str(Path(__file__).with_name('check-yemot-layout.py')))
        merged=layout['include_member_env']('ENV=dummy',settings,g['PRIVATE'])
        self.assertEqual(merged.splitlines(),['ENV=dummy']+settings)
        path.chmod(0o644)
        with self.assertRaises(m['Stop']):g['member_config']()
        with self.assertRaises(ValueError):layout['include_member_env']('',settings,g['PRIVATE'])

    def test_activation_guard_failure_restarts_disabled_image(self):
        g=install.__globals__
        original=self.inspect
        def inspect(cid):
            row=original(cid)
            row['Image']='image'
            if cid==self.new:row['Config']['Env']+=g['member_config']()
            return row
        g['inspect']=inspect
        g['verify_enabled']=Mock(side_effect=m['Stop']('HTTPS_GUARD_FAILED'))
        with self.assertRaisesRegex(m['Stop'],'HTTPS_GUARD_FAILED'):
            install('old','image',self.fax,enable=True)
        self.assertEqual(self.running,{'old'})
        self.assertEqual(self.current,'old')

    def test_live_update_preserves_member_config_and_rolls_back(self):
        g=install.__globals__
        settings=g['member_config']()
        original=self.inspect
        def inspect(cid):
            row=original(cid)
            row['Config']['Env']+=settings
            return row
        g['inspect']=inspect
        g['verify_enabled']=Mock(side_effect=m['Stop']('HTTPS_GUARD_FAILED'))
        with self.assertRaisesRegex(m['Stop'],'HTTPS_GUARD_FAILED'):
            install('old','updated',self.fax,enable=True,upgrade=True)
        self.assertEqual(self.running,{'old'})
        self.assertEqual(self.current,'old')
        self.assertEqual(g['member_config'](),settings)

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
