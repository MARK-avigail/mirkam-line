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
    def test_reject_without_leaking(self):
        probe=Path(__file__).with_name('line-auth-status.py').read_bytes()
        key='sk-'+'z'*30
        docker=Mock(return_value=b'[[401,"KEY_REJECTED","-"],[400,"INPUT_VALIDATION","-"]]')
        with patch.dict(install.__globals__,git=Mock(return_value=probe),docker=docker):
            with self.assertRaisesRegex(m['Stop'],'AI_ACCESS_UNCONFIRMED'):
                m['verify_ai']('old',key)
            self.assertNotIn(key,str(docker.call_args.args))
            self.assertEqual(docker.call_args.kwargs['data'],key.encode())
            docker.return_value=b'[[400,"INPUT_VALIDATION","-"],[422,"INPUT_VALIDATION","-"]]'
            m['verify_ai']('old',key)
    def test_bad_input(self):
        row=b'OPENAI_API_KEY=dummy\n'
        for raw,key in [(row+row,'sk-'+'z'*30),(row,'sk-'+'x'*20+'\nMORE=oops'),(b'OTHER=1','sk-'+'x'*20)]:
            with self.assertRaises(m['Stop']):m['ai_env'](raw,key)
    def rotate(self,fail):
        g=install.__globals__
        path=g['PRIVATE']/'runtime.env'
        members=g['member_config']()
        old=b'ENV=dummy\nOPENAI_API_KEY=old\n'
        path.write_bytes(old)
        key='sk-'+'z'*30
        staged=path.with_name('next')
        updated=m['ai_env'](old,key)
        staged.write_bytes(updated)
        def inspect(cid):
            meta=self.inspect(cid)
            meta['Image']='image'
            meta['Config']['Env']=(old if cid=='old' else updated).decode().splitlines()+members
            return meta
        self.layout.side_effect=[('old','fax'),('wrong' if fail else self.new,'fax')]
        with patch.dict(g,inspect=inspect,verify_enabled=Mock()):
            if fail:
                with self.assertRaisesRegex(m['Stop'],'POST_INSTALL_REVIEW'):
                    install('old','image',self.fax,True,True,(staged,key))
            else:install('old','image',self.fax,True,True,(staged,key))
        self.assertEqual(path.read_bytes(),old if fail else updated)
        self.assertEqual(self.running,{'old' if fail else self.new})
        self.assertNotIn(key,str(self.ops))
    def test_rotate(self):self.rotate(False)
    def test_restore_rotated_file(self):self.rotate(True)
    def test_pilot_removes_only_its_settings(self):
        before=['ENV=dummy','OPENAI_API_KEY=unchanged']
        settings=dict(YEMOT_LINE_AUDIO_TOKEN='a'*36,YEMOT_LINE_AUDIO_DIR='/98',
                      YEMOT_AUDIO_PILOT_CODE='123456',YEMOT_MEMBER_WORKFLOWS='yes')
        enabled=m['pilot_env'](before,settings)
        self.assertEqual(m['pilot_env'](enabled,{}),before)
        for env in [enabled,before+['YEMOT_MEMBER_DELIVERY=yes'],before+['OTHER='+'a'*36]]:
            with self.assertRaises(m['Stop']):m['pilot_env'](env,settings)
        for k,v in [('YEMOT_AUDIO_PILOT_CODE',''),('YEMOT_LINE_AUDIO_TOKEN','x\nBAD=1'),('YEMOT_LINE_AUDIO_DIR','/1')]:
            with self.assertRaises(m['Stop']):m['pilot_env'](before,{**settings,k:v})
    def test_pilot_enable_and_disable(self):
        g=install.__globals__
        path=g['PRIVATE']/'runtime.env'
        members=g['member_config']()
        raw=b'ENV=dummy\n'
        path.write_bytes(raw);path.chmod(0o600)
        provider=Mock(side_effect=lambda action,*a:{'username':'0772618617'} if action=='GetSession' else {})
        def setup_helper(blob):
            return {'saved':lambda *args:'admin','query':provider,'probe':lambda *args:'HTTP_200 ROOT_READ_OK'}
        def fake_exec(blob,d):
            d.update(load=setup_helper,PROBE='probe',SYSTEM='0772618617',READ='read',available=lambda root:'98')
        def fake_install(*args):
            staged,settings=args[-1]
            staged.replace(path)
            self.assertNotIn('admin',path.read_text())
        def inspect(cid):
            return dict(Image='original',Config=dict(Env=path.read_text().splitlines()+members))
        with patch.dict(g,inspect=inspect,verify_enabled=Mock(),install=fake_install,exec=fake_exec,
                git=Mock(return_value=b'v'),isolated=Mock(return_value=b'v'),verify=Mock()),patch('sys.stdin.isatty',return_value=True),patch('sys.stdout.isatty',return_value=True),patch('getpass.getpass',side_effect=['123456','x'*36]),patch('builtins.input',side_effect=['PILOT','OFF']),patch.object(Path,'lstat',return_value=Mock(st_uid=0,st_mode=0o100600)):
            m['audio_pilot']('old',self.fax,False)
            self.assertIn(b'YEMOT_LINE_AUDIO_DIR=/98',path.read_bytes())
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            m['audio_pilot']('old',self.fax,True)
            self.assertEqual(path.read_bytes(),raw)

    def test_phone_paste(self):
        key='fixture.'+'a'*32+'.'+'b'*40
        ask=Mock(side_effect=['\u200f123456 ','\u2066 '+key+'\u2069\u200e '])
        self.assertEqual(m['read_pilot_settings']([], 'admin', ask)['YEMOT_LINE_AUDIO_TOKEN'],key)

    def test_retry_only_invalid_field(self):
        key='a'*36
        ask=Mock(side_effect=['123456','','x'*20,key])
        with patch('builtins.print') as output:
            self.assertEqual(m['read_pilot_settings']([], 'admin', ask)['YEMOT_LINE_AUDIO_TOKEN'],key)
        self.assertNotIn(key,str(output.call_args_list))
        self.assertIn('KEY_EMPTY',str(output.call_args_list))
        self.assertIn('KEY_TOO_SHORT',str(output.call_args_list))
        self.assertEqual(ask.call_count,4)

    def test_reject_internal_spaces_and_conflicts(self):
        key='a'*36
        ask=Mock(side_effect=['123456',key,'b'*36,key+' '+key])
        with patch('builtins.print') as output,self.assertRaisesRegex(m['Stop'],'NO_SERVICE_CHANGE'):
            m['read_pilot_settings'](['OTHER='+'b'*36],key,ask)
        for flag in ['USE_SEPARATE_KEY','KEY_ALREADY_IN_APP','KEY_INVALID_CHARACTERS']:
            self.assertIn(flag,str(output.call_args_list))
        self.assertNotIn(key,str(output.call_args_list))
    def test_mail_only_for_existing_pilot(self):
        pilot=['YEMOT_MEMBER_WORKFLOWS=yes','YEMOT_AUDIO_PILOT_CODE=123456','YEMOT_LINE_AUDIO_TOKEN=fake','YEMOT_LINE_AUDIO_DIR=/98']
        settings={'YEMOT_PILOT_FAMILY_MAIL':'yes'}
        on=m['pilot_env'](pilot,settings)
        self.assertEqual(on,pilot+['YEMOT_PILOT_FAMILY_MAIL=yes'])
        self.assertEqual(m['pilot_env'](on,{}),[])
        for invalid in [[],pilot[1:],on,pilot+['YEMOT_MEMBER_DELIVERY=yes']]:
            with self.assertRaises(m['Stop']):m['pilot_env'](invalid,settings)
if __name__=='__main__':unittest.main()
