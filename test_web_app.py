"""Offline web migration tests; no model or YouTube calls."""
import hashlib,json,os,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
import web_app as w

VID='abcdefghijk'; HOST='127.0.0.1:8765'; TOKEN='test-local-token'; AUTH={'X-StreamCut-Token':TOKEN,'Origin':'http://'+HOST}

def write_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj),encoding='utf-8')

def fixture_bundle(path):
    with zipfile.ZipFile(path,'w') as z:z.writestr('replay.json',json.dumps({'video_id':VID,'schema':1}))
    return path

def fixture_job(root,status='paused'):
    job=root/'Jobs'/VID;page=job/'page_001/previews';page.mkdir(parents=True,exist_ok=True)
    file=page/'c0000.mp4';file.write_bytes(bytes(range(128)))
    write_json(page/'manifest.json',{'video_id':VID,'clips':[{'file':file.name,'title':'<b>literal title</b>','clip_id':'c0000','start':10,'end':23,'captions':['first 😭','two','three','four','five'],'media':{'width':640,'height':360}}]})
    write_json(job/'settings.json',{'model':'gpt-6.3-astra','max_seconds':540,'local_sha256':None})
    write_json(job/'status.json',{'status':status})
    write_json(job/'discovery/review/queue_index.json',[{},{}]);write_json(job/'discovery/responses/x.json',{})
    write_json(job/'requests/000001.json',{})
    return job

class WebTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);account=Mock();account.status.return_value=dict(status="connected",detail="Test fixture",model="gpt-6.3-astra",checked=int(time.time()),saved=True);self.c=w.Controller(self.root,account=account);self.client=TestClient(w.create_app(self.c,HOST,TOKEN),base_url='http://'+HOST)
    def tearDown(self):self.c.close();self.client.close();self.temp.cleanup()
    def post(self,url,body=None,headers=AUTH):return self.client.post(url,json=body or {},headers=headers)
    def payload(self,**kw):return dict(source='https://www.youtube.com/live/'+VID,consent=True,requests=12,total=100,seconds=540,model='')|kw
    def test_page_and_assets(self):
        r=self.client.get('/');self.assertEqual(r.status_code,200);self.assertIn(TOKEN,r.text);self.assertIn('frame-ancestors',r.headers['content-security-policy']);self.assertEqual(r.headers['cache-control'],'no-store')
        self.assertEqual(self.client.get('/assets/app.js').status_code,200);self.assertEqual(self.client.get('/assets/style.css').status_code,200);self.assertEqual(self.client.get('/assets/README.md').status_code,404)
    def test_host_origin_token(self):
        self.assertEqual(self.client.get('/',headers={'Host':'other.test'}).status_code,403)
        self.assertEqual(self.client.get('/api/state').status_code,403)
        self.assertEqual(self.client.get('/api/state',headers=AUTH|{'Sec-Fetch-Site':'cross-site'}).status_code,403)
        self.assertEqual(self.post('/api/start',self.payload(),AUTH|{'Origin':'https://other.test'}).status_code,403)
        self.assertEqual(self.post('/api/start',self.payload(),{'Origin':'http://'+HOST}).status_code,403)
        self.assertEqual(self.post('/api/start',self.payload(),AUTH|{'X-StreamCut-Token':'bad'}).status_code,403)
        self.assertIsNone(self.c.run)
    def test_invalid_inputs(self):
        for data in [self.payload(consent=False),self.payload(requests=0),self.payload(total=True),self.payload(seconds=9999),self.payload(source='https://example.com/'),self.payload(source='x.zip'),self.payload(model='--help /'),self.payload(job_id='../secret')]:
            self.assertEqual(self.post('/api/start',data).status_code,400,data)
        self.assertIsNone(self.c.run)
    def test_upload_dedup(self):
        src=fixture_bundle(self.root/'bundle.zip');data=src.read_bytes();headers=AUTH|{'Content-Type':'application/zip'}
        r=self.client.post('/api/import',content=data,headers=headers);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['video_id'],VID);self.assertEqual(r.json()['source'],'upload:'+hashlib.sha256(data).hexdigest())
        self.assertEqual(self.client.post('/api/import',content=data,headers=headers).json(),r.json());self.assertEqual(len(list(self.c.imports.glob('*.zip'))),1)
        self.assertEqual(self.c.resolve_source(r.json()['source'])[1],VID)
        self.assertEqual(self.client.post('/api/import',content=b'not a zip',headers=headers).status_code,400)
        self.assertFalse(list(self.c.imports.glob('*.part')))
    def test_upload_limit(self):
        with patch.object(w,'MAX_UPLOAD',10):
            self.assertEqual(self.client.post('/api/import',content=b'1'*11,headers=AUTH|{'Content-Type':'application/zip'}).status_code,413)
    def test_library_and_media_range(self):
        fixture_job(self.root);r=self.client.get('/api/state',headers=AUTH).json();self.assertEqual(r['jobs'][0]['clips'],1);self.assertEqual(r['jobs'][0]['saved_batches'],1);self.assertEqual(r['jobs'][0]['attempts'],1)
        j=self.client.get('/api/jobs/'+VID,headers=AUTH).json();self.assertEqual(j['clips'][0]['captions'][0],'first 😭');url=j['clips'][0]['url']
        r=self.client.get(url,headers={'Range':'bytes=5-14'});self.assertEqual(r.status_code,206);self.assertEqual(r.content,bytes(range(5,15)));self.assertEqual(r.headers['content-range'],'bytes 5-14/128')
        self.assertEqual(self.client.head(url).status_code,200)
        self.assertEqual(self.client.get(url,headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
        self.assertEqual(self.client.get(f'/media/{VID}/page_001/manifest.json').status_code,404)
        self.assertEqual(self.client.get(f'/media/{VID}/page_001/c9999.mp4').status_code,404)
    def test_symlink_escape(self):
        if os.name=='nt':self.skipTest('symlink privilege not assumed on Windows')
        job=fixture_job(self.root);f=job/'page_001/previews/c0000.mp4';f.unlink();outside=self.root/'secret.mp4';outside.write_bytes(b'secret');f.symlink_to(outside)
        self.assertEqual(self.client.get(f'/media/{VID}/page_001/c0000.mp4').status_code,404)
    def test_completed_resume_refused(self):
        fixture_job(self.root,'previews_ready');self.assertEqual(self.post('/api/start',self.payload(job_id=VID)).status_code,400)
    def test_adaptive_continuation_is_explicit_and_preserves_base_cap(self):
        job=fixture_job(self.root,'previews_ready_with_deferred_leads')
        write_json(job/'status.json',{'status':'previews_ready_with_deferred_leads','deferred_events':3})
        write_json(job/'media_pages.json',{'deferred':[1,2,3]})
        self.assertEqual(self.post('/api/start',self.payload(job_id=VID)).status_code,400)
        for bad in (True,59,3601,'480'):
            self.assertEqual(self.post('/api/start',self.payload(job_id=VID,adaptive_seconds=bad)).status_code,400)
        self.assertEqual(self.post('/api/start',self.payload(job_id=VID,adaptive_seconds=480,seconds=600)).status_code,400)
        with patch.object(self.c,'_execute') as execute:
            r=self.post('/api/start',self.payload(job_id=VID,adaptive_seconds=480));self.assertEqual(r.status_code,200,r.text);self.c.worker.join(5)
            args=execute.call_args.args[0];self.assertEqual(args[args.index('--adaptive-seconds')+1],'480');self.assertEqual(args[args.index('--max-seconds')+1],'540')
            self.c.run['running']=False
        write_json(job/'adaptive_limit.json',{'schema':1,'additional_seconds':480})
        write_json(job/'status.json',{'status':'paused','adaptive_seconds':480,'adaptive_seconds_committed':200})
        self.assertEqual(self.post('/api/start',self.payload(job_id=VID)).status_code,400)
        self.assertEqual(self.post('/api/start',self.payload(job_id=VID,adaptive_seconds=150)).status_code,400)
    def test_resume_settings(self):
        fixture_job(self.root);self.assertEqual(self.post('/api/start',self.payload(job_id=VID,seconds=600)).status_code,400)
        self.assertEqual(self.post('/api/start',self.payload(job_id=VID,model='different')).status_code,400)
        self.assertIsNone(self.c.run)
    def test_real_subprocess_pause_resume(self):
        # A local fake runner exercises actual subprocess plumbing and safe cooperative pause.
        stub=self.root/'job_runner.py';stub.write_text('''import sys,time,pathlib\nassert input()=="YES"\np=pathlib.Path(sys.argv[sys.argv.index("--pause-file")+1])\nprint("Synthetic runner started",flush=True)\nprint("https://example.com/secret?token=123",flush=True)\nwhile not p.exists():time.sleep(.03)\nprint("Checkpoint saved",flush=True)\nsys.exit(2)\n''',encoding='utf-8')
        r=self.post('/api/start',self.payload());self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['running']);self.assertEqual(self.post('/api/start',self.payload()).status_code,400)
        self.assertEqual(self.post('/api/shutdown').status_code,400)
        deadline=time.monotonic()+5
        while not any('Synthetic runner started' in x['text'] for x in self.c.lines) and time.monotonic()<deadline:time.sleep(.03)
        self.assertEqual(self.post('/api/pause').status_code,200);self.c.worker.join(5);self.assertFalse(self.c.worker.is_alive())
        s=self.client.get('/api/state',headers=AUTH).json();self.assertEqual(s['active']['exit_code'],2);self.assertFalse(s['active']['running']);self.assertTrue(any('Checkpoint saved' in x['text'] for x in s['logs']));self.assertFalse(any('token=123' in x['text'] for x in s['logs']))
        self.assertEqual(self.client.get('/api/state?after='+str(s['cursor']),headers=AUTH).json()['logs'],[])
        r=self.post('/api/start',self.payload());self.assertEqual(r.status_code,200);self.post('/api/pause');self.c.worker.join(5);self.assertFalse(self.c.worker.is_alive())
        self.assertEqual(self.post('/api/shutdown').status_code,200)

if __name__=='__main__':unittest.main()
