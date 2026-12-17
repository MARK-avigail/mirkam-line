import copy
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

impl=runpy.run_path(str(Path(__file__).with_name('yemot-https-test.py')))
temporary=impl['temporary']

class Routes(unittest.TestCase):
    def setUp(self):
        self.initial=[{'match':[{'host':[impl['HOST']]}]}]
        self.live=copy.deepcopy(self.initial)
        self.changes=[]
        self.tag='etag'
        self.proxy=patch.dict(temporary.__globals__,admin=self.admin)
        self.proxy.start()
        self.addCleanup(self.proxy.stop)

    def admin(self,method,path,value=None,etag=None):
        if method=='GET':
            if path==impl['BASE']:
                return {'srv0':{'routes':self.live,'listen':[':443']}},None
            return copy.deepcopy(self.live),self.tag
        self.assertTrue(etag)
        self.changes.append(method)
        if method=='PUT':
            self.assertEqual(path,impl['BASE']+'srv0/routes/0')
            self.live.insert(0,value)
        elif method=='DELETE':
            self.live[:]=[v for v in self.live if '/id/'+v.get('@id','')!=path]
        else:self.fail(method)
        self.tag+='x'

    def test_narrow_route(self):
        def probe(proof):
            self.assertEqual(self.live[0]['match'],[{'host':[impl['HOST']],'method':['POST'],
                'path':[impl['PATH']],'header':{'X-Mirkam-Test':[proof]}}])
            self.assertEqual(self.live[1:],self.initial)
        temporary(32001,probe)
        self.assertEqual(self.live,self.initial)
        self.assertEqual(self.changes,['PUT','DELETE'])

    def test_disconnect_cleanup(self):
        def abort(_):raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):temporary(31000,abort)
        self.assertEqual(self.live,self.initial)

    def test_concurrent_change_preserved(self):
        with self.assertRaisesRegex(impl['Stop'],'OTHER_CHANGES'):
            temporary(31000,lambda _:self.live.insert(0,{'other':True}))
        self.assertEqual(self.live,[{'other':True}]+self.initial)

    def test_no_etag_no_write(self):
        self.tag=None
        with self.assertRaises(impl['Stop']):temporary(31000,None)
        self.assertFalse(self.changes)

    def test_conflict_no_write(self):
        self.live.append({'match':[{'path':[impl['PATH']]}]})
        with self.assertRaises(impl['Stop']):temporary(31000,None)
        self.assertFalse(self.changes)

if __name__=='__main__':unittest.main()
