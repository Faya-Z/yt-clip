"""Offline end-to-end check using the three returned proxies. Never write to a real cache."""
import json
from pathlib import Path
import shutil
import tempfile
from time import perf_counter
from unittest.mock import patch
import zipfile

import footage_collect as fc
import inspect_footage
import refine_v41
import review_v41 as review


def fail(*args,**kwargs):
    raise AssertionError('unnecessary provider or decoder call')


def exercise():
    research=review.RESEARCH
    plan=review.read(fc.DEFAULT)
    source=research/'sources'/('StreamCut_Footage_'+plan['video_id']+'.zip')
    with tempfile.TemporaryDirectory() as t,zipfile.ZipFile(source) as z:
        temp=Path(t)
        report,rows=inspect_footage.validate_bundle(z,plan,temp)
        assert report['status']=='complete'
        folder=temp/'.footage-cache'
        folder.mkdir()
        key=fc.fingerprint(plan,None)
        for i,row in enumerate(rows):
            # Seed validated proxies as if the Windows run had just completed.
            video=folder/(key+'_'+('%016x'%i)+'.mp4')
            shutil.copyfile(row['path'],video)
            meta=next(m.copy() for m in report['sections'] if m['name']==row['name'])
            for k in ('clips','name','cached'):
                meta.pop(k)
            fc.save(video.with_suffix('.json'),meta)
        timings=[]
        for n in (1,2):
            before=perf_counter()
            if n==1:
                result,zout=fc.collect_ranges(plan,temp,provider=fail)
            else:
                with patch.object(fc.dense,'measure',side_effect=fail):
                    result,zout=fc.collect_ranges(plan,temp,provider=fail)
            timings.append(round(perf_counter()-before,3))
            assert result['status']=='complete' and result['media_bytes']==result['range_requests']==0
            assert all(r['measurements_reused']==(n==2) and 'measurement' not in r for r in result['sections'])
            with zipfile.ZipFile(zout) as out:
                for row in rows:
                    assert json.loads(out.read(row['name']+'.json'))==row['evidence']
        # Broken local analysis must cost only one fresh analysis, never another download.
        meta_path=next(folder.glob('*.json'))
        bad=review.read(meta_path)
        bad['measurement']['data']['rms_dbfs'][0]=-991
        fc.save(meta_path,bad)
        repaired,_=fc.collect_ranges(plan,temp,provider=fail)
        assert repaired['status']=='complete' and sum(r['measurements_reused'] for r in repaired['sections'])==2
        assert repaired['media_bytes']==0
        # Confirm that the reviewed cuts regenerate the same blank sheet.
        edits=review.read(research/'decisions.json')
        sheet,_=review.sheet_for(edits,report,rows)
        assert sheet==review.read(research/'Ratings.json')
        passes=[review.read(research/'sources'/f)['sections'] for f in ('whisper.json','whisper_en.json')]
        checks=[refine_v41.speech_check(item['words']) for sections in passes for item in sections]
        assert len(checks)==6 and all('repetition' in c['flags'] for c in checks)
        return dict(seconds_initial_analysis=timings[0],seconds_on_reuse=timings[1],
            frames=sum(len(r['evidence']['frame_change']) for r in rows),
            audio_windows=sum(len(r['evidence']['rms_dbfs']) for r in rows),
            warm_run_media_bytes=result['media_bytes'],warm_run_media_decodes=0,
            remeasured_after_corruption=1,rejected_full_asr_passes=len(checks),review_id=sheet['review_id'])

if __name__=='__main__':
    print(json.dumps(exercise(),indent=2))
