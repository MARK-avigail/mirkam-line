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
            if path.startswith('/id/'):
                return next(x for x in self.live if path=='/id/'+x.get('@id','')),self.tag
            return copy.deepcopy(self.live),self.tag
        self.assertEqual(etag,self.tag)
        self.changes.append(method)
        if method=='PUT':
            self.assertEqual(path,impl['BASE']+'srv0/routes/0')
            self.live.insert(0,value)
        elif method=='DELETE':
            self.live[:]=[v for v in self.live if '/id/'+v.get('@id','')!=path]
        else:self.fail(method)
        if self.tag:self.tag+='x'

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

    def test_legacy_insert_and_remove(self):
        self.tag=None
        self.test_narrow_route()

    def test_legacy_disconnect(self):
        self.tag=None
        self.test_disconnect_cleanup()

    def test_legacy_concurrent_change(self):
        self.tag=None
        self.test_concurrent_change_preserved()

    def test_stale_rule(self):
        self.live.append({'@id':'ml-test-stale'})
        with self.assertRaisesRegex(impl['Stop'],'PREVIOUS_TEST_ROUTE'):temporary(31000,None)
        self.assertFalse(self.changes)

    def test_legacy_drift_before_insert(self):
        self.tag=None
        def changed(method,path,*args,**kwargs):
            result=self.admin(method,path,*args,**kwargs)
            if path.endswith('/routes'):self.live.append({'change':True})
            return result
        with patch.dict(temporary.__globals__,admin=changed):
            with self.assertRaisesRegex(impl['Stop'],'ROUTES_CHANGED'):temporary(31000,None)
        self.assertFalse(self.changes)

    def test_bad_layout(self):
        self.live=[{'match':[{'host':['not-our-site']}]}]
        self.tag=None
        with self.assertRaises(impl['Stop']):temporary(31000,None)
        self.assertFalse(self.changes)

    def test_conflict_no_write(self):
        self.live.append({'match':[{'path':[impl['PATH']]}]})
        with self.assertRaises(impl['Stop']):temporary(31000,None)
        self.assertFalse(self.changes)

if __name__=='__main__':unittest.main()
