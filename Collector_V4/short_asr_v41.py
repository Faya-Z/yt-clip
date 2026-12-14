"""Optional sparse speech check. Run with the private speech interpreter, never online."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from refine_v41 import speech_check, verified_spans


def windows(item, row):
    """Short context around the hook and payoff. Skip a redundant second decode."""
    a, b = max(row['start'],item['start']-1), min(row['end'],item['end']+1)
    left, right = (a,min(b,a+12)), (max(a,b-15),b)
    return [left, right] if right[1]-left[1] > 1.5 else [left]


def align(raw, subs):
    result = {}
    for job in raw:
        key = job['clip_id']
        record = result.setdefault(key,dict(matched=[],checks=[]))
        check = speech_check(job['words'])
        a,b = job['start'], job['end']
        eligible = [s for s in subs if a-1.5 <= s[0] <= b+1.5]
        # A weak whole passage can still contain locally clear words. A repetition
        # veto applies even to high-probability pairs. Never import the whole passage.
        spans = []
        if check['usable'] or check['flags']==['low_confidence']:
            spans = verified_spans(job['words'],eligible,floor=.4 if check['usable'] else .7)
        for pair in spans:
            if pair not in record['matched']:
                record['matched'].append(pair)
        record['matched'].sort()
        record['checks'].append(dict(start=a, end=b, corroborated=len(spans), **check))
    # Overlapping probes can report two slightly different timings for one word.
    # Consolidate overlap, while preserving gaps and adjacent word boundaries.
    for entry in result.values():
        merged=[]
        for a,b in entry['matched']:
            if merged and a < merged[-1][1]:
                merged[-1][1]=max(b,merged[-1][1])
            else:
                merged.append([a,b])
        entry['matched']=merged
    return result


def check(rows, plan, subtitles, home):
    if subtitles.get('id')!=plan['video_id'] or abs(subtitles['duration']-plan['duration']) > .2:
        raise ValueError('Subtitle track does not match the selected replay')
    jobs=[]
    for row in rows:
        if not row['evidence'].get('audio_available') or row['evidence'].get('no_audible_signal'):
            continue
        if speech_check(row.get('words',[]))['usable']:
            continue
        for item in row['items']:
            for start,end in windows(item,row):
                if any(start-1.5 <= x <= end+1.5 for x,*_ in subtitles['words']):
                    jobs.append(dict(file=str(row['pcm'].resolve()),clip_id=item['clip_id'],
                                start=start,end=end,offset=round(start-row['start'],4)))
    if not jobs:
        return {}
    with tempfile.TemporaryDirectory() as td:
        manifest = Path(td)/'requests.json'
        manifest.write_text(json.dumps(jobs),encoding='utf-8')
        exe = home/'.speech'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        subprocess.run([str(exe),str(Path(__file__).resolve()),str(home/'speech-model'/'base'),
                    str(manifest),plan.get('language','')],check=True,timeout=600,
                    env=dict(os.environ,HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1'))
        return align(json.loads(manifest.read_text('utf-8')), subtitles['words'])


def worker(model_dir, manifest, language):
    import numpy as np
    from faster_whisper import WhisperModel
    model = WhisperModel(model_dir,device='cpu',compute_type='int8',cpu_threads=min(4,os.cpu_count() or 2),
                         local_files_only=True)
    path = Path(manifest)
    jobs = json.loads(path.read_text('utf-8'))
    for j in jobs:
        # Reuse exactly the mono samples from the 20 Hz loudness pass.
        start=round(j['offset']*16000)
        count=round((j['end']-j['start'])*16000)
        pcm=np.fromfile(j['file'],dtype='<i2',count=count,offset=2*start)
        segments,_ = model.transcribe(pcm.astype(np.float32)/32768,language=language or None,
            beam_size=3,temperature=0.0,condition_on_previous_text=False,word_timestamps=True,
            vad_filter=False,no_repeat_ngram_size=4)
        j['words']=[]
        def clock(t):
            return round(min(j['end'],max(j['start'],j['start']+t)),3)
        for s in segments:
            for w in s.words or ():
                if w.word.strip() and clock(w.start)<clock(w.end):
                    j['words'].append([clock(w.start),clock(w.end),w.word.strip(),round(w.probability,3)])
    path.write_text(json.dumps(jobs),encoding='utf-8')


if __name__=='__main__':
    worker(*sys.argv[1:])
