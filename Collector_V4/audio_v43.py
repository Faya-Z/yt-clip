"""Offline speech-activity evidence for bounded footage. No semantic labels.
Uses the Silero ONNX VAD already packaged with faster-whisper. No new downloads.
"""
from __future__ import annotations
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

RATE=16000


def absolute_segments(raw, start, end):
    if not math.isfinite(start) or not math.isfinite(end) or not 0<=start<end:
        raise ValueError('invalid media interval')
    out=[]
    for item in raw:
        a,b=item['start'],item['end']
        if type(a) is not int or type(b) is not int or not 0<=a<b<=round((end-start)*RATE)+RATE//4:
            raise ValueError('invalid activity timestamp')
        lo,hi=round(start+a/RATE,3),round(min(end,start+b/RATE),3)
        if not lo<hi: continue
        if out and lo<out[-1][0]: raise ValueError('out-of-order activity')
        if out and lo<=out[-1][1]:out[-1][1]=max(out[-1][1],hi)
        else:out.append([lo,hi])
    return out


def intersection(x,y):
    out=[];i=j=0
    while i<len(x) and j<len(y):
        a,b=max(x[i][0],y[j][0]),min(x[i][1],y[j][1])
        if a<b:out.append([a,b])
        if x[i][1]<y[j][1]:i+=1
        else:j+=1
    return out


def boundary_flags(segments,a,b):
    # A detected speech span is not a verified utterance. Report nearby gaps
    # and possible clipped syllables; never auto-apply a boundary from VAD.
    result={}
    for key,t in [('start',a),('end',b)]:
        around=[s for s in segments if s[0]-.5<=t<=s[1]+.5]
        flags=[]
        if any(x+.12<t<y-.12 for x,y in around):flags.append('inside_speech_like_activity')
        elif around:flags.append('near_speech_like_activity')
        result[key]=dict(time=t,flags=flags,nearby_spans=around)
    return result


def worker(manifest):
    import numpy as np
    from faster_whisper.vad import VadOptions,get_speech_timestamps
    path=Path(manifest);rows=json.loads(path.read_text('utf-8'))
    for row in rows:
        pcm=np.fromfile(row['pcm'],dtype='<i2').astype(np.float32)/32768
        if abs(len(pcm)/RATE-(row['end']-row['start']))>.3:raise ValueError('PCM length mismatch')
        detections=[]
        for threshold in (.5,.65):
            cfg=VadOptions(threshold=threshold,min_speech_duration_ms=180,min_silence_duration_ms=300,speech_pad_ms=80)
            detections.append(absolute_segments(get_speech_timestamps(pcm,cfg),row['start'],row['end']))
        agreement=intersection(*detections)
        row['activity']={'normal':detections[0],'strict':detections[1],'agreement':agreement,
                         'agreement_fraction':round(sum(b-a for a,b in agreement)/(row['end']-row['start']),3)}
    path.write_text(json.dumps(rows,allow_nan=False),encoding='utf-8')


def analyse(bundle,plan,home,output):
    # Import in the system interpreter only. Worker needs only numpy + VAD.
    import inspect_footage as ins
    import footage_collect as fc
    with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(bundle) as z:
        tmp=Path(td);report,rows=ins.validate_bundle(z,plan,tmp,keep_pcm=True)
        requests=[dict(name=r['name'],start=r['start'],end=r['end'],pcm=str(r['pcm'])) for r in rows if r['pcm'] and not r['evidence'].get('no_audible_signal')]
        if requests:
            p=tmp/'requests.json';p.write_text(json.dumps(requests),encoding='utf-8')
            exe=home/'.speech'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
            t=time.perf_counter()
            subprocess.run([str(exe),str(Path(__file__).resolve()),'--worker',str(p)],check=True,timeout=180,env=dict(os.environ,HF_HUB_OFFLINE='1'))
            runtime=round(time.perf_counter()-t,3);requests=json.loads(p.read_text('utf-8'))
        else:runtime=0
        by_name={r['name']:r['activity'] for r in requests};result=[]
        for row in rows:
            data=by_name.get(row['name']);clips=[]
            for item in row['items']:
                clips.append(dict(clip_id=item['clip_id'],boundaries=boundary_flags(data['agreement'],item['start'],item['end']) if data else None))
            result.append(dict(name=row['name'],source_start=row['start'],source_end=row['end'],speech_activity=data,clips=clips))
        out=dict(schema=1,video_id=plan['video_id'],plan_sha256=report['plan_sha256'],status=report['status'],runtime_seconds=runtime,
                 method='Silero VAD at two thresholds; agreement is speech-like activity, not verified dialogue or laughter',sections=result,verified=False)
        output.parent.mkdir(exist_ok=True,parents=True);fc.save(output,out);return out

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--worker':worker(sys.argv[2])
    else:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument('bundle',type=Path);p.add_argument('--plan',type=Path,required=True);p.add_argument('--home',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
        result=analyse(a.bundle,json.loads(a.plan.read_text('utf-8')),a.home,a.output);print(result['status'],result['runtime_seconds'],'seconds for VAD')
