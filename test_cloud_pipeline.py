import io,json,tempfile,time,unittest,os,shutil
from pathlib import Path
from unittest.mock import patch
import cloud_editor as c
import pipeline as p

class OAuthTests(unittest.TestCase):
    def test_pkce(self):
        self.assertEqual(c.challenge('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM')
    def test_new_and_returning(self):
        a=c.make_params('urn:uuid:abc','http://127.0.0.1:123/auth/callback','s','n','v')
        self.assertEqual(a['client_id'],'dynamic_agent_client');self.assertEqual(a['agent_name_hint'],'StreamCut')
        a=c.make_params('urn:uuid:abc','http://127.0.0.1:123/auth/callback','s','n','v','oaiapp_test')
        self.assertNotIn('agent_name_hint',a);self.assertEqual(a['client_id'],'oaiapp_test')
    def test_callback_valid(self):
        self.assertEqual(c.callback('/auth/callback?state=s&code=x&client_id=oaiapp_test','s'),('oaiapp_test','x'))
        self.assertEqual(c.callback('/auth/callback?state=s&code=x','s','oaiapp_test'),('oaiapp_test','x'))
    def test_callback_rejects(self):
        for q in ['state=bad&code=x&client_id=oaiapp_test','state=s&error=access_denied','state=s&code=x','state=s&state=s&code=x','state=s&code=x&client_id=dynamic_agent_client']:
            with self.subTest(q=q),self.assertRaises(c.CloudError):c.callback('/auth/callback?'+q,'s')
        with self.assertRaises(c.CloudError):c.callback('/auth/callback?state=s&code=x&client_id=oaiapp_other','s','oaiapp_test')
    def test_signed_identity(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        claims=dict(iss=c.AUTH,aud='oaiapp_test',sub='test-account',nonce='n',exp=int(time.time())+180,iat=int(time.time()))
        token=jwt.encode(claims,key,algorithm='RS256',headers={'kid':'test'})
        self.assertEqual(c.verify_id(token,'oaiapp_test','n',key=key.public_key())['sub'],'test-account')
        for aud,nonce in [('oaiapp_other','n'),('oaiapp_test','wrong')]:
            with self.assertRaises(c.CloudError):c.verify_id(token,aud,nonce,key=key.public_key())
        other=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        with self.assertRaises(c.CloudError):c.verify_id(token,'oaiapp_test','n',key=other.public_key())
    def test_missing_grant(self):
        d=dict(id_token='test',access_token='test',token_type='Bearer',expires_in=3600,scope='openid')
        with self.assertRaises(c.CloudError):c.token_set(d,'oaiapp_test','n',verify=lambda *_:{'sub':'u'})
    def test_identity_mismatch(self):
        d=dict(id_token='test',access_token='test',token_type='Bearer',expires_in=3600,scope=c.SCOPES)
        with self.assertRaises(c.CloudError):c.token_set(d,'oaiapp_test','n',{'subject':'other'},verify=lambda *_:{'sub':'u'})
    def test_expired(self):
        s=c.Session('oaiapp_test','u','','test',None,c.REQUIRED,time.time()-1)
        with self.assertRaises(c.CloudError):s.access()
    def test_unsafe_endpoint(self):
        with self.assertRaises(c.CloudError):c.http('https://example.com',token='test')
    def test_repr_no_token(self):
        s=c.Session('oaiapp_test','u','','supersecret',None,c.REQUIRED,time.time()+3600)
        self.assertNotIn('supersecret',repr(s))

class StreamTests(unittest.TestCase):
    def events(self,*events):return io.BytesIO(''.join('data: '+json.dumps(e)+'\n\n' for e in events).encode())
    def test_complete(self):
        self.assertEqual(c.read_sse(self.events({'type':'response.output_text.delta','delta':'hello'},{'type':'response.completed','response':{'status':'completed'}})),'hello')
    def test_truncated(self):
        with self.assertRaises(c.CloudError):c.read_sse(self.events({'type':'response.output_text.delta','delta':'partial'}))
    def test_failure_and_refusal(self):
        for kind in ('response.failed','response.incomplete','error','response.refusal.delta'):
            with self.subTest(kind=kind),self.assertRaises(c.CloudError):c.read_sse(self.events({'type':'response.output_text.delta','delta':'partial'},{'type':kind}))
    def test_empty(self):
        with self.assertRaises(c.CloudError):c.read_sse(self.events({'type':'response.completed'}))
    def test_request_fields(self):
        s=c.Session('oaiapp_test','u','','test',None,c.REQUIRED,time.time()+3600)
        def fake(url,**kw):
            self.assertEqual(url,c.API+'/responses');self.assertFalse(kw['body']['store']);self.assertTrue(kw['body']['stream']);self.assertEqual(kw['token'],'test');self.assertNotIn('max_output_tokens',kw['body'])
            return self.events({'type':'response.output_text.delta','delta':'blue'},{'type':'response.completed'})
        with patch.object(c,'http',side_effect=fake):self.assertEqual(c.respond(s,'example',[{'type':'input_text','text':'test'}],'test'),'blue')

class SavedReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src=os.environ.get('STREAMCUT_TEST_REPLAY')
        if not src:raise unittest.SkipTest('Set STREAMCUT_TEST_REPLAY for real saved replay integration')
        cls.temp=tempfile.TemporaryDirectory();cls.job=Path(cls.temp.name)/'job';p.prepare_job(src,cls.job)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        shutil.rmtree(self.job/'responses',ignore_errors=True)
    def fake(self,s,m,content,prompt):
        packet=json.loads(content[0]['text'])
        # Test doubles exercise schema and state only. Not actual editorial verdicts.
        self.assertTrue(any(x['type']=='input_image' for x in content))
        return json.dumps(dict(schema=2,batch_id=packet['batch_id'],video_id=packet['video_id'],decisions=[dict(block_id=b['id'],outcome='insufficient_evidence',reason='Synthetic response for state test only',events=[]) for b in packet['blocks']]))
    def test_resume(self):
        a=p.review(self.job,None,'mock',1,request=self.fake);self.assertEqual(a['reviewed_batches'],1)
        b=p.review(self.job,None,'mock',1,request=self.fake);self.assertEqual(b['reviewed_batches'],2);self.assertEqual(b['verified_clips'],0);self.assertFalse(b['review_complete'])
    def test_malformed_output_does_not_commit(self):
        with self.assertRaises(c.CloudError):p.review(self.job,None,'mock',1,request=lambda *_:'not json')
        self.assertEqual(p.progress(self.job)['reviewed_batches'],0)
    def test_wrong_identity_does_not_commit(self):
        def wrong(*args):
            d=json.loads(self.fake(*args));d['video_id']='wrong';return json.dumps(d)
        with self.assertRaises(ValueError):p.review(self.job,None,'mock',1,request=wrong)
        self.assertEqual(p.progress(self.job)['reviewed_batches'],0)
    def test_partial_no_plan(self):
        with self.assertRaises(ValueError):p.media_plan(self.job)
    def test_tampered_image(self):
        state,m,packets=p.job_scope(self.job);row,packet=packets[0];f=self.job/'review'/row['directory']/row['images'][0];before=f.read_bytes()
        try:
            f.write_bytes(before+b'bad')
            with self.assertRaises(ValueError):p.content_for(self.job,row,packet,state)
        finally:f.write_bytes(before)
    def test_zero_plan_after_complete_synthetic_review(self):
        state,m,packets=p.job_scope(self.job)
        for row,packet in packets:
            response=dict(schema=2,batch_id=packet['batch_id'],video_id=packet['video_id'],decisions=[dict(block_id=b['id'],outcome='reject',reason='Synthetic test only',events=[]) for b in packet['blocks']])
            p.accept(self.job,m,packet,response,'mock','manual import')
        self.assertEqual(p.media_plan(self.job)['items'],[])
        self.assertTrue(p.progress(self.job)['review_complete'])

if __name__=='__main__':unittest.main()
