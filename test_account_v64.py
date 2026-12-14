"""Offline tests of saved-account lifecycle; Windows DPAPI is exercised only on Windows."""
import json, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import account_store as a, cloud_editor as c, web_app as w, job_runner as j
from test_web_app import HOST,TOKEN,AUTH,VID

def protect(b):return b'fixture-only:'+bytes(x^0xA5 for x in b)
def unprotect(b):
    if not b.startswith(b'fixture-only:'):raise ValueError()
    return bytes(x^0xA5 for x in b[len(b'fixture-only:'):])

def session(*args, **kwargs):return c.Session('oaiapp_test','user','test@example.test','secret-access','secret-refresh',c.REQUIRED,time.time()+3600)
MODELS=[{'slug':'gpt-6.3-astra','display_name':'GPT-6.3 Astra'}]
class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.store=a.Store(self.root/'account',protect=protect,unprotect=unprotect)
        c.atomic_json(self.store.root/'registration.json',dict(client_id='oaiapp_test',subject='user'))
    def tearDown(self):self.tmp.cleanup()
    def connect(self):
        with patch.object(c,'sign_in',side_effect=session),patch.object(c.Session,'models',return_value=MODELS):self.store.connect()
    def test_connect_and_restart_no_generation(self):
        self.assertEqual(self.store.status()['status'],'disconnected')
        with patch.object(c,'respond',side_effect=AssertionError('No inference')):self.connect()
        self.assertNotIn(b'secret-access',self.store.secret.read_bytes());self.assertNotIn('secret-',self.store.public.read_text())
        s2=a.Store(self.store.root,protect=protect,unprotect=unprotect)
        with patch.object(c,'sign_in',side_effect=AssertionError('No new consent')),patch.object(c.Session,'models',return_value=MODELS):s2.check()
        self.assertEqual(s2.status()['status'],'connected');self.assertEqual(s2.status()['model'],'gpt-6.3-astra')
    def test_refresh_rotation_saved(self):
        self.connect();s=self.store.load();s.expiry=time.time()-1;self.store.save(s)
        with patch.object(c,'json_request',return_value=dict(access_token='new-access',refresh_token='new-refresh',expires_in=3600,token_type='Bearer')):self.assertEqual(s.access(),'new-access')
        self.assertEqual(self.store.load()._refresh,'new-refresh')
    def test_check_failure_not_green(self):
        self.connect()
        with patch.object(c.Session,'models',side_effect=c.CloudError('Provider HTTP 401')):
            with self.assertRaises(c.CloudError):self.store.check()
        self.assertEqual(self.store.status()['status'],'reconnect')
    def test_bad_data_or_registration(self):
        self.connect();c.atomic_json(self.store.root/'registration.json',dict(client_id='oaiapp_test',subject='other'))
        with self.assertRaises(c.CloudError):self.store.load()
        self.store.secret.write_bytes(b'corrupt')
        with self.assertRaises(c.CloudError):self.store.check()
        self.assertEqual(self.store.status()['status'],'reconnect')
    def test_disconnect_removes_even_if_revoke_fails(self):
        self.connect()
        with patch.object(c,'end_session',return_value=False):self.assertFalse(self.store.disconnect())
        self.assertEqual(self.store.status()['status'],'disconnected');self.assertFalse(self.store.secret.exists())
    def test_saved_runner_does_not_revoke_or_sign_in(self):
        self.connect()
        with patch.object(j.p,'STATE_DIR',self.store.root),patch.object(a,'Store',return_value=self.store),patch.object(c.Session,'models',return_value=MODELS),patch.object(c,'sign_in',side_effect=AssertionError()),patch.object(c,'end_session',side_effect=AssertionError()):
            with j.cloud_session(saved=True) as s:self.assertEqual(j.model_for(s),'gpt-6.3-astra')
        self.assertTrue(self.store.secret.exists())
    def test_web_connection_and_security(self):
        ctrl=w.Controller(self.root,account=self.store);client=TestClient(w.create_app(ctrl,HOST,TOKEN),base_url='http://'+HOST)
        try:
            self.assertEqual(client.get('/api/state',headers=AUTH).json()['account']['status'],'disconnected')
            self.assertEqual(client.post('/api/account/connect',json={},headers=AUTH|{'Origin':'https://other.test'}).status_code,403)
            payload=dict(source='https://www.youtube.com/live/'+VID,consent=True,requests=12,total=100,seconds=540,model='')
            self.assertEqual(client.post('/api/start',json=payload,headers=AUTH).status_code,400)
            with patch.object(c,'sign_in',side_effect=session),patch.object(c.Session,'models',return_value=MODELS):
                self.assertEqual(client.post('/api/account/connect',json={},headers=AUTH).status_code,200);ctrl.auth_thread.join(5)
            r=client.get('/api/state',headers=AUTH);self.assertEqual(r.json()['account']['status'],'connected');self.assertNotIn('secret-',r.text);self.assertNotIn('test@example',r.text)
            with patch.object(c.Session,'models',return_value=MODELS) as models:
                ctrl.auto_check(initial=True);ctrl.auth_thread.join(5);models.assert_called_once()
            with patch.object(c,'end_session',return_value=True):
                self.assertEqual(client.post('/api/account/disconnect',json={},headers=AUTH).status_code,200);ctrl.auth_thread.join(5)
            self.assertEqual(client.get('/api/state',headers=AUTH).json()['account']['status'],'disconnected')
        finally:ctrl.close();client.close()
    @unittest.skipUnless(os.name=='nt','Windows DPAPI native test')
    def test_native_dpapi(self):
        data=b'local-test-secret';encrypted=a.dpapi(data);self.assertNotIn(data,encrypted);self.assertEqual(a.dpapi(encrypted,decrypt=True),data)

if __name__=='__main__':unittest.main()
