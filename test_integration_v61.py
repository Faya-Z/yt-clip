"""Synthetic, non-network end-to-end job plus desktop control checks."""
import hashlib,json,os,subprocess,tempfile,unittest,zipfile
from pathlib import Path
import job_runner as j
import desktop
from unittest.mock import patch

class Integration(unittest.TestCase):
    def test_nonzero_full_local_pipeline(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);vid='abcdefghijk';sig=root/f'StreamCut_Signals_{vid}.zip';bundle=root/'replay.zip';local=root/'source.mp4';job=root/'job';job.mkdir()
            saved=dict(version=2,id=vid,title='Synthetic test only',duration=90.0,read_at=0,heat=[[0,90,.5]],chat={},words=[[20.0,22.0,'Watch me do this.',None],[28.0,30.0,'I did it!',None]],caption='synthetic',warnings=[],chapters=[])
            with zipfile.ZipFile(sig,'w') as z:z.writestr('signals.json',json.dumps(saved));z.writestr('diagnostics.json',json.dumps(dict(video_id=vid,status='success')))
            with zipfile.ZipFile(bundle,'w') as z:
                z.writestr('replay.json',json.dumps(dict(schema=1,video_id=vid,duration=90.0,status='partial',media_downloaded=False,inputs={'signals':dict(file=sig.name,size=sig.stat().st_size,sha256=hashlib.sha256(sig.read_bytes()).hexdigest(),usable=True,status='success')})));z.write(sig,sig.name)
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','90','-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac',str(local)],check=True,timeout=90)
            def fake(s,model,parts,prompt,**kw):
                x=json.loads(parts[0]['text'])
                if 'batch_id' in x:
                    rows=[]
                    for b in x['blocks']:
                        es=[]
                        if b['core'][0]<=28<b['core'][1]:es=[dict(start=18,end=34,event_time=28,premise='Synthetic event for wiring test',payoff_to_check='Synthetic payoff for wiring test',evidence=[['primary',b['line_ids']['primary'][0]]],priority='high')]
                        rows.append(dict(block_id=b['id'],outcome='needs_media' if es else 'reject',reason='Synthetic test only',events=es))
                    return json.dumps(dict(schema=2,batch_id=x['batch_id'],video_id=x['video_id'],decisions=rows))
                e=json.loads(parts[1]['text']);self.assertTrue(any(q['type']=='input_image' for q in parts));cid=e['items'][0]['clip_id'];anchor='Synthetic test only, no actual editorial judgement.'
                pool=dict(schema=1,clip_id=cid,event_anchor=anchor,pool=[f'Synthetic test option {i} 😭' for i in range(20)],selected=[dict(index=i,reason='Synthetic test only') for i in range(5)],editorial_review='proposed')
                refs=[r['id'] for r in e['frames'] if 18<=r['time']<=39]
                return json.dumps(dict(schema=1,**x,section=e['name'],decisions=[dict(clip_id=cid,outcome='propose',reason='Synthetic test only',title='Synthetic example',event_anchor=anchor,start=18,hook=20,payoff=28,end=39,frame_refs=refs,caption_pool=pool)]))
            # One discovery call. With no remaining requests the media step must not start.
            b=j.RequestBudget(job/'requests',1,10,fake);a=j.run(job,vid,b,None,'mock',bundle=bundle,local=local)
            self.assertEqual(a['status'],'paused');self.assertTrue(a['discovery']['review_complete']);self.assertFalse((job/'page_001').exists())
            # The second provider response arrives, but the editorial commit fails on disk.
            original=j.cloud.atomic_json
            def fail_commit(path,value):
                if Path(path).parent.name=='cloud_responses':raise OSError('Simulated full disk after response')
                return original(path,value)
            b=j.RequestBudget(job/'requests',1,2,fake)
            with patch.object(j.cloud,'atomic_json',side_effect=fail_commit):
                with self.assertRaises(OSError):j.run(job,vid,b,None,'mock',bundle=bundle,local=local)
            self.assertEqual(b.remaining,0);self.assertTrue(b.recoverable)
            b=j.RequestBudget(job/'requests',1,2,lambda *a,**k:self.fail('Must recover without another cloud call'))
            a=j.run(job,vid,b,None,'mock',bundle=bundle,local=local)
            self.assertEqual(a['requests']['run_attempts'],0)
            self.assertEqual(a['status'],'previews_ready');self.assertEqual(a['previews'],1);self.assertEqual(a['requests']['job_attempts'],2)
            m=j.read(job/'page_001/previews/manifest.json');self.assertAlmostEqual(m['clips'][0]['media']['duration'],21,delta=.2);self.assertEqual(len(m['clips'][0]['captions']),5)
            self.assertTrue((job/'Review.html').is_file());self.assertFalse(a['publication_ready'])
            # Resume completed job with no model, media or renderer invocation.
            with patch.object(j,'call',side_effect=AssertionError('Do not repeat stages')),patch.object(j.render,'prepare',side_effect=AssertionError('Do not re-render')):
                b=j.RequestBudget(job/'requests',1,10,lambda *a,**k: self.fail('No new cloud calls'));a=j.run(job,vid,b,None,'mock',local=local)
                self.assertEqual(a['previews'],1);self.assertEqual(a['requests']['run_attempts'],0)
    def test_pause_flag(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'pause';b=j.RequestBudget(Path(d)/'journal',5,10,stop_path=path);self.assertEqual(b.remaining,5);path.touch();self.assertEqual(b.remaining,0)
    def test_desktop_command(self):
        args=desktop.command('https://www.youtube.com/live/abcdefghijk',12,100,540,'','pause');self.assertIn('--pause-file',args);self.assertNotIn('--model',args)
        with self.assertRaises(ValueError):desktop.command('x',1000,100,540,'','pause')
    def test_desktop_ui(self):
        if not os.environ.get('DISPLAY'):self.skipTest('No display')
        import tkinter as tk
        root=tk.Tk();app=desktop.App(root);root.update_idletasks();root.update();self.assertEqual(app.requests.get(),'12');self.assertFalse(app.consent.get());root.destroy()
if __name__=='__main__':unittest.main()
