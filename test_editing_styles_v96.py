"""Offline style routing, rendered pixels, stored approvals and HD source reuse."""
import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import cloud_editor as cloud
import editing_styles_v96 as styles
import presentation_v80 as video
import reaction_v91 as rx
import review_hd as hd
import review_v73 as review
import streamcut_styles

SOURCE = 'Wait what did you just say'
BASE = dict(style='v3',caption='He really said that?',overlay=True,placement='auto',
            start_ms=10000,end_ms=14000,status='approved',size=58,
            subtitles='primary',subtitle_size=94,subtitle_offset=0)


class Looks(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(set(styles.BRANCHES)-{'General'}, {s[0] for s in streamcut_styles.STYLES})
        for title, expected in [('A heartfelt reunion', styles.WHITE), ('A failed landing','classic'),
                                ('Final round','classic'),('The backflip','classic'),
                                ('Crowd cheers',styles.WHITE),('Guest impersonation',styles.GOLD),
                                ('He replies to the joke',styles.GOLD),('Ronaldo statue',styles.WHITE),
                                ('Unclassified',styles.CLASSIC)]:
            self.assertEqual(styles.route(dict(title=title))['suggested'],expected)
        for name,hint in streamcut_styles.PROFILES.values():
            self.assertIn(hint,styles.route(dict(title=name+' reacts'))['reason'])
        self.assertIn('both sides',styles.route(dict(title='IShowSpeed and Kai Cenat'))['reason'])
        self.assertIsNone(rx.suggestion(dict(title='Sincere heartfelt reunion',start=0,end=25,payoff=19)))

    def test_matrix_preserves_every_word_and_clock(self):
        raw=dict(timing='source',cues=[dict(text=SOURCE,start_ms=360,end_ms=2240),
                                        dict(text='Keep this line',start_ms=2500,end_ms=2680)])
        for face in styles.FONTS:
            for colour,rgb in styles.COLOURS.items():
                for mode in styles.MODES:
                    key='.'.join((mode,face,colour))
                    data=video.subtitle_groups(raw,key)
                    cues=data['cues']
                    self.assertEqual(' '.join(c['text'] for c in cues),SOURCE+' Keep this line')
                    self.assertEqual((cues[0]['start_ms'],cues[-2]['end_ms']),(360,2240))
                    self.assertEqual((cues[-1]['start_ms'],cues[-1]['end_ms']),(2500,2680))
                    self.assertTrue(all(c['colour']==rgb for c in cues))
                    self.assertTrue(all(a['end_ms']<=b['start_ms'] for a,b in zip(cues,cues[1:])))
        self.assertNotIn('colour',raw['cues'][0])

    def test_legacy_and_invalid_inputs(self):
        c=dict(clip_id='c001',sha256='a'*64,start=10,end=14)
        choice=review.valid_choice(c,BASE)
        self.assertEqual(choice,review.valid_choice(c,dict(BASE,look='classic')))
        self.assertNotIn('look',choice)
        for bad in ['auto','thin.tahoma.white','clean.unknown.white','clean.calibri.{x}',
                    'clean.tahoma.red\n','../../a',True,None,[],{}]:
            with self.assertRaises(ValueError):
                review.valid_choice(c,dict(BASE,look=bad))
        with self.assertRaises(ValueError):
            review.valid_choice(c,dict(BASE,look=styles.WHITE,subtitles='off'))

    def test_style_preferences_and_conflicting_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            def edit(action,n):
                return styles.update_preferences(tmp,dict(action=action,look=styles.GOLD,
                    branch='Game stakes',revision=n),cloud.atomic_json)
            self.assertEqual(edit('like',0)['ratings'][styles.GOLD],'like')
            self.assertRaises(ValueError,edit,'clear',0)
            self.assertEqual(edit('use',1)['defaults']['Game stakes'],styles.GOLD)
            self.assertEqual(edit('hide',2)['defaults'],{})
            self.assertRaises(ValueError,edit,'use',3)
            self.assertEqual(edit('clear',3)['ratings'],{})
            self.assertEqual(styles.read_preferences(tmp)['revision'],4)
            self.assertFalse((Path(tmp)/'Jobs').exists())
            styles.preferences_path(tmp).write_text('invalid')
            self.assertIn('warning',styles.library(tmp))
            self.assertRaises(ValueError,edit,'like',0)

    def test_output_clock(self):
        choice=dict(start_ms=2000,end_ms=30000,reaction_ms=19000)
        self.assertEqual(review.sample_at(choice,None,320)[:2],(19320,320))
        self.assertEqual(review.sample_at(choice,None,1500)[:2],(2000,1500))
        choice.pop('reaction_ms')
        choice['skips']=[dict(start_ms=6000,end_ms=8000)]
        self.assertEqual(review.sample_at(choice,None,4000)[0],8000)
        self.assertEqual(review.sample_at(choice,None,100000)[0],29999)
        self.assertRaises(ValueError,review.sample_at,choice,None,True)

    def test_markup_is_inert(self):
        raw=dict(timing='source',cues=[dict(text=r'{\pos(1,1)} Test',start_ms=50,end_ms=1100)])
        data=video.subtitle_groups(raw,styles.GOLD)
        ass=video.ass(data,video.geometry(1080,1920,1920,1080),94)
        self.assertNotIn(r'\pos(1,1)',ass)
        self.assertIn('50D4FF',ass)


def make_video(path,width,height):
    path.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',
        f'color=color=0x195358:size={width}x{height}:rate=12:duration=4',
        '-f','lavfi','-i','sine=duration=4','-threads','2','-c:v','libx264','-preset','ultrafast',
        '-pix_fmt','yuv420p','-c:a','aac',str(path)],check=True,timeout=40)


def build_fixture(root, name='abcdefghijk'):
    job=root/'Jobs'/name
    page=job/'page_001'
    file=page/'previews'/'c001.mp4'
    make_video(file,640,360)
    sha=review.batch.sha(file)
    clip=dict(title='His comeback',clip_id='c001',start=10,end=14,file=file.name,sha256=sha,
              source_sha256=sha,source_section='section_01',media=review.batch.probe(file),
              captions=['He really said that?']*5)
    cloud.atomic_json(file.parent/'manifest.json',dict(schema=1,video_id=job.name,
                      source_duration=60,clips=[clip]))
    evidence=page/'editing'/'section_01'/'evidence.json'
    cloud.atomic_json(evidence,dict(name='section_01',source_start=10,source_end=14,
        items=[dict(clip_id='c001')],tracks={'primary':dict(lines=[dict(id=1,start=10,end=13.8,text=SOURCE)])}))
    cloud.atomic_json(page/'editing'/'manifest.json',dict(schema=1,video_id=job.name,sections=[
        dict(items=['c001'],name='section_01',evidence=review.batch.sha(evidence))]))
    context,meta=review.cache_paths(page,clip)
    context.parent.mkdir(parents=True)
    shutil.copyfile(file,context)
    cloud.atomic_json(meta,dict(sha256=sha,bytes=file.stat().st_size,media=clip['media'],start_ms=10000,end_ms=14000))
    return job,page,clip


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Requires local FFmpeg')
class StyleExports(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.job,self.page,self.clip=build_fixture(self.root)
        self.args=(self.job,self.page.name,'c001')
        for mod,fn in [(cloud,'respond'),(hd.p.collect,'bootstrap')]:
            guard=patch.object(mod,fn,side_effect=AssertionError('Unexpected provider or install'))
            guard.start()
            self.addCleanup(guard.stop)

    def test_live_frame_draft_and_local_mp4(self):
        for look in [styles.WHITE,styles.GOLD]:
            edit=dict(BASE,look=look,status='pending')
            preview=review.presentation_preview(*self.args,edit)
            self.assertEqual(preview['look'],look)
            self.assertFalse(preview['upper'])
            self.assertTrue(preview['layout']['subtitle_below'])
            self.assertEqual(preview['cues'][0]['colour'],styles.presentation(look)['rgb'])
            frame=review.preview_caption(*self.args,dict(edit,styled_frame=True,position_ms=200))
            self.assertTrue(frame['has_cue'])
            im=Image.open(io.BytesIO(base64.b64decode(frame['image'].split(',')[1])))
            self.assertEqual(im.size,(1080,1920))
            region=im.crop((90,1260,990,1410))
            colours=region.get_flattened_data() if hasattr(region,'get_flattened_data') else region.getdata()
            if look==styles.WHITE:
                self.assertTrue(any(min(rgb)>210 for rgb in colours))
            else:
                self.assertTrue(any(r>210 and g>150 and b<130 for r,g,b in colours))
            saved=review.save(*self.args,edit)
            self.assertEqual(review.state(self.page,self.clip)['review'],saved)
        approved=review.save(*self.args,dict(BASE,look=styles.GOLD))
        self.assertEqual(review.build_review(*self.args,approved)[1],approved)
        rendered=review.render_local(*self.args)
        self.assertEqual(rendered['presentation']['look'],styles.GOLD)
        self.assertFalse((self.job/'requests').exists())

    def test_frame_at_end_without_speech(self):
        frame=review.preview_caption(*self.args,dict(BASE,subtitles='off',
            styled_frame=True,position_ms=4000))
        self.assertEqual(frame['elapsed_ms'],3999)
        self.assertFalse(frame['has_cue'])
        self.assertTrue(frame['image'].startswith('data:image/jpeg;base64,'))

    def prepare_hd(self,args):
        folder,ident,_,_=hd.approved(*args,1080,192)
        source=folder/'source.mp4'
        make_video(source,1920,1080)
        source_sha=review.batch.sha(source)
        cloud.atomic_json(folder/'source.json',dict(identity=ident,media=review.batch.probe(source),
                          sha256=source_sha,network_bytes=0))
        return source_sha

    def test_all_jobs_bulk_export_keeps_each_style(self):
        import web_app as web
        controller=web.Controller(self.root,account=object())
        other,page,_=build_fixture(self.root,'klmnopqrst0')
        examples=[(self.args,styles.WHITE),((other,page.name,'c001'),styles.GOLD)]
        items=[]
        for args,look in examples:
            job,pg,cid=args
            review.save(*args,BASE)
            self.prepare_hd(args)
            items.append(dict(job_id=job.name,page=pg,clip_id=cid,review=dict(BASE,look=look)))
        destination=self.root/'Test Downloads'
        with patch.object(web.delivery,'folder',return_value=destination):
            controller.bulk_export('*',dict(items=items,consent=True))
            controller.worker.join(60)
        self.assertEqual(controller.run['exit_code'],0,controller.run.get('error'))
        results=controller.run['bulk_results']
        self.assertEqual(len(results),2)
        self.assertEqual(len(set(r['download_path'] for r in results)),2)
        for (args,look),row in zip(examples,results):
            self.assertEqual(row['status'],'complete')
            _,record=hd.available(*args,1080,verify=True)
            self.assertEqual(record['presentation']['look'],look)
            self.assertEqual(review.batch.sha(Path(row['download_path'])),record['sha256'])
            self.assertFalse((args[0]/'requests').exists())

    def test_hd_cache_kept_and_variants_separate(self):
        approved=review.save(*self.args,dict(BASE,look=styles.WHITE))
        source_sha=self.prepare_hd(self.args)
        first=hd.render(*self.args,1080,192,consent=True)
        self.assertEqual(first['presentation']['look'],styles.WHITE)
        review.save(*self.args,dict(BASE,look=styles.GOLD))
        self.assertIsNone(hd.available(*self.args,1080))
        second=hd.render(*self.args,1080,192,consent=True)
        self.assertEqual(second['presentation']['look'],styles.GOLD)
        self.assertEqual(second['source_sha256'],source_sha)
        self.assertNotEqual(first['variant'],second['variant'])
        self.assertNotEqual(first['sha256'],second['sha256'])
        self.assertEqual(second['media']['width'],1080)
        self.assertEqual(second['media']['height'],1920)
        self.assertTrue(second['media']['audio'])
        review.save(*self.args,approved)
        with patch.object(video,'render',side_effect=AssertionError('Rendered twice')):
            self.assertEqual(hd.render(*self.args,1080,192,consent=True)['sha256'],first['sha256'])
        self.assertFalse((self.job/'requests').exists())
