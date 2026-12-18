import unittest
from unittest.mock import patch
from pathlib import Path
import streamcut_styles as styles
import tiktok_post_v90 as post
import review_v73 as review


class Styles(unittest.TestCase):
    def test_profiles(self):
        for tag,(name,_) in styles.PROFILES.items():
            self.assertIn('#'+tag,post.post_tags(dict(title=name),{}))
            self.assertIn(name,styles.guide())

    def test_mix(self):
        tags=post.post_tags(dict(title='IShowSpeed and Kai Cenat try a backflip challenge'),{})
        self.assertEqual(tags[:4],['#ishowspeed','#kaicenat','#backflip','#challenge'])
        self.assertLessEqual(len(tags),5)
        self.assertEqual(len(set(tags)),len(tags))

    def test_relevance(self):
        tags=post.post_tags(dict(title='Internet speed test and Fanum tax',captions=['xQc reacts']),{'gta6':1})
        self.assertEqual(tags,['#clips'])
        tags=post.post_tags(dict(title='Jynxzi plays Rainbow Six Siege'),{})
        self.assertIn('#rainbowsixsiege',tags)

    def test_selection(self):
        for i,title in enumerate(['Heartfelt reunion after a race','Failed landing','Final round','Backflip','Crowd cheers','Impression','Replies']):
            self.assertEqual(styles.select(dict(title=title))[0], styles.STYLES[i][0])
        self.assertEqual(styles.select({}),(None,'context'))

    def test_palette(self):
        clip=dict(clip_id='c001',sha256='a'*64,start=0,end=24,title='Heartfelt reunion')
        data=dict(start_ms=0,end_ms=24000,status='pending',caption='Test',overlay=False,style='v3',subtitles='primary')
        choice=review.valid_choice(clip,data)
        self.assertEqual(choice['subtitle_palette'],'steady')
        raw=dict(timing='test',cues=[dict(start_ms=0,end_ms=1200,text='Wait what')])
        with patch.object(review.subtitles,'load',return_value=raw):
            updated=review.subtitle_data(Path('.'),clip,choice)
            self.assertEqual(updated['cues'][0]['colour'],'FFDF00')
            old=review.v3.subtitle_groups(raw)
            self.assertEqual(old['cues'][0]['colour'],'62C6FF')
            saved=review.valid_choice(clip,dict(data,subtitle_key=review.subtitles.key(old,94)))
            self.assertNotIn('subtitle_palette',saved)
            self.assertEqual(review.subtitle_data(Path('.'),clip,saved),old)
