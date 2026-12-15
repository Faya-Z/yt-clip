"""V7.5 regression: approved-clock subtitles, sampled positioning, cache eviction."""
import hashlib,json,subprocess,tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import patch
import review_v73 as r
import review_hd as hd
import caption_position as pos
import storage_v65 as storage
from Collector_V4 import subtitles_v66 as sub
from test_web_app import write_json,VID
import test_review_v73 as fixture
import test_v66 as subfixture

class SubtitleRange(unittest.TestCase):
    def test_extended_clock(self):
        with tempfile.TemporaryDirectory() as d:
            _,mf,e=subfixture.SubtitleTests().fixture(Path(d))
            data=sub.load(mf,'c0000','primary',interval=(8,25))
            self.assertEqual(data['cues'][0]['start_ms'],1000)
            self.assertEqual(data['cues'][-1]['end_ms'],16000)
            with self.assertRaises(ValueError):sub.load(mf,'c0000','primary',interval=(4,25))
            e.write_text('{}')
            with self.assertRaises(ValueError):sub.load(mf,'c0000','primary',interval=(8,25))

class ReviewFeatures(unittest.TestCase):
    setUpClass=classmethod(fixture.ContextTests.setUpClass.__func__)
    tearDownClass=classmethod(fixture.ContextTests.tearDownClass.__func__)
    def setUp(self):
        fixture.ContextTests.setUp(self)
        e=self.page/'editing/section_01/evidence.json';data=r.read(e);data['name']='section_01';write_json(e,data)
        write_json(self.page/'editing/manifest.json',dict(schema=1,video_id=VID,sections=[dict(name='section_01',items=['c0000'],evidence=r.batch.sha(e))]))
    payload=fixture.ContextTests.payload
    def test_auto_and_subtitle_local(self):
        r.prepare(self.job,'page_001','c0000');data=self.payload(placement='auto',style='boxed',subtitles='primary',subtitle_offset=500,subtitle_size=54)
        saved=r.save(self.job,'page_001','c0000',data);self.assertEqual(saved['resolved_placement'],'top')
        self.assertEqual(r.preview_caption(self.job,'page_001','c0000',data)['resolved_placement'],'top')
        f,_,c=r.lookup(self.job,'page_001','c0000');cues=r.subtitle_data(f,c,saved)['cues'];self.assertEqual(cues[0]['start_ms'],500)
        result=r.render_local(self.job,'page_001','c0000');self.assertEqual(result['subtitles']['track'],'primary');self.assertEqual(result['subtitles']['cues'],1);self.assertAlmostEqual(result['media']['duration'],12,delta=.25)
        with self.assertRaises(ValueError):r.save(self.job,'page_001','c0000',data|{'placement':'bottom'})
    def test_approved_hd_subtitles_and_completed_cache(self):
        original=self.root/'original_hd.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=c=blue:size=1280x720:rate=12','-f','lavfi','-i','sine=frequency=440','-t','30','-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac','-y',str(original)],check=True,timeout=30)
        write_json(self.job/'settings.json',{'local_sha256':r.batch.sha(original)})
        r.prepare(self.job,'page_001','c0000');r.save(self.job,'page_001','c0000',self.payload(start_ms=12500,end_ms=14500,placement='auto',style='boxed',subtitles='primary'))
        manifest=self.page/'previews/manifest.json';old_manifest=manifest.read_bytes();m=r.read(manifest);m['source_duration']=30;write_json(manifest,m)
        try:
            result=hd.render(self.job,'page_001','c0000',720,192,consent=True,local=original)
            self.assertEqual(result['subtitles']['cues'],1);self.assertEqual(result['media']['width'],720);self.assertTrue(result['media']['audio'])
            self.assertEqual(hd.available(self.job,'page_001','c0000',720)[1],result)
            self.assertEqual(storage.evict(self.job)['removed'],1)
            with patch.object(hd.p,'source_cache',side_effect=AssertionError('Repeated HD source retrieval')):
                self.assertEqual(hd.render(self.job,'page_001','c0000',720,192,consent=True,local=original),result)
        finally:
            manifest.write_bytes(old_manifest)
            (self.job/'settings.json').unlink(missing_ok=True)
    def test_changed_verified_subtitle_evidence_requires_resave(self):
        r.prepare(self.job,'page_001','c0000');data=self.payload(subtitles='primary');saved=r.save(self.job,'page_001','c0000',data)
        f,_,c=r.lookup(self.job,'page_001','c0000');e=f/'editing/section_01/evidence.json';m=f/'editing/manifest.json';original=e.read_bytes();old_manifest=m.read_bytes()
        try:
            changed=r.read(e);changed['tracks']['primary']['lines'][0]['text']='Revised source evidence';write_json(e,changed);manifest=r.read(m);manifest['sections'][0]['evidence']=r.batch.sha(e);write_json(m,manifest)
            with self.assertRaisesRegex(ValueError,'Subtitle evidence changed'):r.subtitle_data(f,c,saved)
            updated=r.save(self.job,'page_001','c0000',data);self.assertNotEqual(updated['subtitle_key'],saved['subtitle_key'])
        finally:e.write_bytes(original);m.write_bytes(old_manifest)
    def test_adjusted_srt_route(self):
        from fastapi.testclient import TestClient
        import web_app as w
        from test_web_app import HOST,TOKEN,AUTH
        r.prepare(self.job,'page_001','c0000');r.save(self.job,'page_001','c0000',self.payload(subtitles='primary',subtitle_offset=500))
        controller=w.Controller(self.root)
        try:
            with TestClient(w.create_app(controller,HOST,TOKEN),base_url='http://'+HOST) as client:
                url=f'/review-subtitles/{VID}/page_001/c0000/srt';res=client.get(url,headers=AUTH)
                self.assertEqual(res.status_code,200,res.text);self.assertIn('00:00:00,500',res.text);self.assertIn('Test words',res.text)
                r.save(self.job,'page_001','c0000',self.payload(subtitles='off'));self.assertEqual(client.get(url,headers=AUTH).status_code,404)
        finally:controller.close()
    def test_position_sampling_and_persistence(self):
        r.prepare(self.job,'page_001','c0000');data=self.payload(placement='auto',style='boxed')
        with patch.object(pos,'choose',wraps=pos.choose) as choose:
            saved=r.save(self.job,'page_001','c0000',data);self.assertEqual(choose.call_count,1)
            self.assertIn(saved['resolved_placement'],('top','bottom'))
            f,_,c=r.lookup(self.job,'page_001','c0000');self.assertEqual(r.state(f,c)['review'],saved)
        with patch.object(pos,'choose',side_effect=AssertionError('Unnecessary placement sampling')):
            self.assertEqual(r.render_position(saved),saved['resolved_placement'])

class ReviewCache(unittest.TestCase):
    def test_approved_cache_cleanup(self):
        from test_v65 import StorageTests
        with tempfile.TemporaryDirectory() as d:
            job,old,video=StorageTests().fixture(Path(d));ident=json.loads((old/'source.json').read_text())['identity'];key=hashlib.sha256(json.dumps(ident,sort_keys=True).encode()).hexdigest()[:24]
            new=job/'page_001/review_hd/c0000'/key;new.parent.mkdir(parents=True);shutil.move(old,new)
            variant='fit-text-'+'b'*20+'-review-v74-boxed';(new/'fit').rename(new/variant);record=new/variant/'export.json';data=json.loads(record.read_text());data['variant']=variant;write_json(record,data)
            self.assertEqual(storage.evict(job)['removed'],1);self.assertTrue((new/variant/'video.mp4').exists());self.assertFalse((new/'source.mp4').exists())

if __name__=='__main__':unittest.main()
