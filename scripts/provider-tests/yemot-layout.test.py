from pathlib import Path
import unittest, runpy

check=runpy.run_path(str(Path(__file__).resolve().parents[2]/'deploy/check-yemot-layout.py'))['inspect_layout']

class Layout(unittest.TestCase):
    def setUp(self):
        self.app=dict(Name='/mirkam-line',Id='abc123',State=dict(Running=True,Health=dict(Status='healthy')),
          HostConfig=dict(NetworkMode='default',PortBindings={'3000/tcp':[dict(HostIp='127.0.0.1',HostPort='3000')]}),
          Config=dict(Cmd=['node','src/mirkam-server.js'],Env=['A=one','B=two']),
          NetworkSettings=dict(Networks={'bridge':{}}),
          Mounts=[dict(Destination='/data',Source='/opt/mirkam-private/mirkam-data',RW=True,Type='bind')])
        self.fax=dict(Name='/mirkam-ictfax',Id='def123',State=dict(Running=True,Health=dict(Status='healthy')),HostConfig=dict(NetworkMode='bridge'))
        self.items=[self.app,self.fax]
    def verify(self,diff='',extra=None):
        return check(self.items,diff,'A=one',['B=two'],extra)
    def test_without_bridge(self):
        self.assertEqual(self.verify(),('abc123','def123'))
    def test_bridge_state(self):
        self.items.append(dict(Name='/mirkam-voice-elements',State=dict(Running=False)))
        self.assertEqual(self.verify(),('abc123','def123'))
        self.items[-1]['State']['Running']=True
        with self.assertRaisesRegex(ValueError,'ACTIVE_BRIDGE'):self.verify()
    def test_ictfax(self):
        self.fax['State']['Health']['Status']='unhealthy'
        with self.assertRaisesRegex(ValueError,'FAX_NOT_HEALTHY'):self.verify()
        self.items.pop()
        with self.assertRaisesRegex(ValueError,'MISSING'):self.verify()
    def test_shared(self):
        self.fax['HostConfig']['NetworkMode']='container:abc123'
        with self.assertRaisesRegex(ValueError,'SHARED_NETWORK'):self.verify()
    def test_drift(self):
        with self.assertRaisesRegex(ValueError,'LOCAL_APP_CHANGES'):self.verify('C /app/src/test')
        self.app['Config']['Env'].append('EXTRA=example')
        with self.assertRaisesRegex(ValueError,'CUSTOM_ENV'):self.verify()
    def test_existing_token(self):
        self.app['Config']['Env'].append('YEMOT_BRIDGE_TOKEN=x')
        with self.assertRaisesRegex(ValueError,'TOKEN_DRIFT'):self.verify()
        self.assertEqual(self.verify(extra='YEMOT_BRIDGE_TOKEN=x\n'),('abc123','def123'))
    def test_mounts(self):
        self.app['Mounts'].append({})
        with self.assertRaisesRegex(ValueError,'CUSTOM_STORAGE'):self.verify()
    def test_ports(self):
        self.app['HostConfig']['PortBindings']={}
        with self.assertRaisesRegex(ValueError,'CUSTOM_PORTS'):self.verify()
if __name__=='__main__':unittest.main()
