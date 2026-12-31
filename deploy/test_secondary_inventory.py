"""Isolated fixtures. Never uses a service account or a network."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock,patch

m=runpy.run_path(str(Path(__file__).with_name('secondary-inventory.py')))
Unknown=m['Unknown']
primary='020000000'
payload={'mainDid':primary,'responseStatus':'OK','callerIds':[{'callerId':'030000001'}],
         'phones':'030000002','fax':'030000003','email':'PRIVATE','secondary_dids':[]}

class Inventory(unittest.TestCase):
    def setUp(self):
        self.conn=Mock()
        self.reply=self.conn.getresponse.return_value
        self.reply.status=200
        self.reply.read.return_value=json.dumps(payload).encode()
        self.get=Mock(side_effect=[{'responseStatus':'OK','username':primary},
            {'responseStatus':'OK','thisPath':'/','extIni':{
             'type':'api','api_link':'https://test.invalid/api/yemot/line','api_did_send':'no'}}])
        self.provider={'ProviderConnection':Mock(return_value=self.conn),'query':self.get}
    def audit(self):
        return m['check'](self.provider,'SECRET',primary)
    def test_outgoing_and_personal_numbers_never_count(self):
        self.assertEqual(self.audit(),['ACCOUNT_MATCH YES','SECONDARY_DIDS_LISTED 0'])
        self.get.assert_called_once_with('GetSession','SECRET')
        args=self.conn.request.call_args.args
        self.assertEqual(args[:3],('POST','/ym/api/GetCustomerData',b'{}'))
        self.assertEqual(args[3]['Authorization'],'SECRET')
        self.conn.close.assert_called_once()
    def test_dedup_and_no_leaks(self):
        rows=[{'did':'030000000','usage':'PRIVATE'},{'did':'+97230000000','usage':'PRIVATE'},
              {'did':'97220000000'},{'did':'040000000','usage':None},{'did':'0500000000'}]
        self.reply.read.return_value=json.dumps(dict(payload,secondary_dids=rows)).encode()
        lines=self.audit()
        self.assertIn('SECONDARY_DIDS_LISTED 3',lines)
        self.assertIn('USAGE_NOTED 1',lines)
        self.assertIn('USAGE_BLANK 1',lines)
        self.assertIn('USAGE_UNKNOWN 1',lines)
        self.assertIn('DUPLICATES 1 PRIMARY_EXCLUDED 1 INVALID 0',lines)
        self.assertIn('PERSONAL_USE_UNVERIFIED',lines)
        self.assertIn('ROOT_API_DID_SEND NO',lines)
        self.assertNotRegex(' '.join(lines),r'PRIVATE|SECRET|[0-9]{6}|FREE')
    def test_errors_are_not_zero(self):
        for obj in [{'mainDid':primary},dict(payload,mainDid='030000000'),dict(payload,secondary_dids=None),
                    dict(payload,secondary_dids=[{'did':'malformed'}]),dict(payload,hasMore=True),
                    dict(payload,secondaryDids=[])]:
            with self.assertRaises(Unknown):m['summarize'](obj,primary)
    def test_wrong_session(self):
        self.get.side_effect=[{'responseStatus':'OK','username':'OTHER'}]
        with self.assertRaises(Unknown):self.audit()
        self.conn.request.assert_not_called()
    def test_error_body_with_http_200(self):
        self.reply.read.return_value=b'{"responseStatus":"ERROR","message":"SECRET","secondary_dids":[]}'
        with self.assertRaisesRegex(Unknown,'CUSTOMER_DATA_NOT_APPROVED'):self.audit()
    def test_partial_rows(self):
        obj=dict(payload,secondary_dids=[{'did':'030000000','usage':' '},{'dummy':1}])
        self.assertIn('SECONDARY_DIDS_VALID_SUBSET 1',m['summarize'](obj,primary))
    def test_redaction_on_failure(self):
        def fail():
            print('SECRET')
            raise RuntimeError('PRIVATE')
        out=io.StringIO()
        with patch.dict(m['main'].__globals__,run=fail),contextlib.redirect_stdout(out):
            self.assertEqual(m['main'](),1)
        self.assertEqual(out.getvalue(),'INVENTORY_UNKNOWN READ_FAILED\n')
    def test_no_mislabelling_on_twenty_thousand(self):
        obj=dict(payload,secondary_dids=[{'did':str(10000000+i),'usage':None} for i in range(20000)])
        self.assertEqual(m['summarize'](obj,primary)[1],'SECONDARY_DIDS_LISTED 20000')

if __name__=='__main__':unittest.main()
