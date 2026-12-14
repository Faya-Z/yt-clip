"""Offline research importer. Validate proxies and optionally use the existing Base worker."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import wave
import zipfile

import dense
import footage_collect as fc
import preview
import refine_v41
import short_asr_v41
from sections import MIB, SectionError

ROOT=Path(__file__).resolve().parent.parent


def validate_bundle(bundle,plan,temp,*,keep_pcm=False):
    jobs=fc.jobs_for(plan)
    names=bundle.namelist()
    if (len(names)>13 or len(set(names))!=len(names) or
        any(not re.fullmatch(r'footage\.json|section_0[1-6]\.(?:json|mp4)',n) for n in names)
        or sum(i.file_size for i in bundle.infolist())>65*MIB
        or any(i.file_size>(24*MIB if i.filename.endswith('.mp4') else MIB) for i in bundle.infolist())):
        raise SectionError('unexpected_contents')
    r=json.loads(bundle.read('footage.json'))
    if (r.get('schema')!=1 or r['video_id']!=plan['video_id'] or r['duration']!=plan['duration']
        or r['plan_sha256']!=fc.initial(plan)['plan_sha256']):
        raise SectionError('plan_mismatch')
    seen=set()
    rows=[]
    for row in r['sections']:
        name=row['name']
        if (not re.fullmatch('section_0[1-6]',name) or name in seen or int(name[-1])>len(jobs)):
            raise SectionError('unexpected_section')
        seen.add(name)
        job=jobs[int(name[-1])-1]
        a,b=row['source_start'],row['source_end']
        if (not all(map(fc.number,(a,b))) or not 0<=a<b<=plan['duration'] or b-a>160
            or a>job['a']+5 or b<job['b']-5
            or not all(a<=i['start']<i['end']<=b for i in job['items'])):
            raise SectionError('wrong_section_time')
        if [(c['clip_id'],c['start'],c['end']) for c in row['clips']]!=[(i['clip_id'],i['start'],i['end']) for i in job['items']]:
            raise SectionError('unexpected_clips')
        data=bundle.read(name+'.mp4')
        if len(data)!=row['bytes'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
            raise SectionError('proxy_checksum')
        file=temp/(name+'.mp4')
        file.write_bytes(data)
        check=preview.validate_proxy(file,b-a)
        if (max(check['width'],check['height'])>640 or min(check['width'],check['height'])>360 or check['audio']!=row['audio']
            or any(row.get(k)!=check[k] for k in ('width','height','duration'))):
            raise SectionError('unexpected_proxy')
        pcm=temp/(name+'.s16le') if keep_pcm and check['audio'] else None
        evidence=dense.measure(file,check | dict(source_start=a,source_end=b),pcm_path=pcm)
        rows.append(dict(name=name,start=a,end=b,items=job['items'],path=file,evidence=evidence,pcm=pcm))
    if set(names)!={'footage.json'}|{name+ext for name in seen for ext in ('.mp4','.json')}:
        raise SectionError('unlisted_sections')
    expected='complete' if len(rows)==len(jobs) else 'partial' if rows else 'failed'
    if r['status']!=expected:
        raise SectionError('incomplete_package')
    return r,rows


def transcribe(rows,tmp,home,language):
    """Batch separate audio ranges as independent jobs with a single model load."""
    speech=home/'.speech'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    wav=tmp/'audio.wav'
    jobs=[]
    inputs=[]
    with wave.open(str(wav),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        for row in rows:
            if not row['evidence']['audio_available'] or row['evidence']['no_audible_signal']:
                continue
            pcm=(row['pcm'].read_bytes() if row.get('pcm') else
                 dense.decode(row['path'],row['end']-row['start'],'-vn','-ar','16000','-ac','1','-f','s16le'))
            a=f.tell()/16000
            f.writeframes(pcm)
            jobs.append(dict(a=a,b=f.tell()/16000,file=str(tmp/(row['name']+'.words.json'))))
            inputs.append(row)
    if not jobs:
        return
    manifest=tmp/'jobs.json'
    fc.save(manifest,dict(jobs=jobs,path=str(wav),lang=language))
    subprocess.run([str(speech),str(ROOT/'StreamCut'/'speech_worker.py'),'work',str(home/'speech-model'),'base',
                    str(manifest)],env=dict(os.environ,HF_HUB_OFFLINE='1'),check=True,timeout=900)
    for row,j in zip(inputs,jobs):
        convert=lambda t:round(min(row['end'],max(row['start'],row['start']+t-j['a'])),3)
        words=json.loads(Path(j['file']).read_text('utf-8'))
        row['words']=[[convert(a),convert(b),text,conf] for a,b,text,conf in words if convert(a)<convert(b)]


def inspect(source,plan,output,*,whisper=False,home=None,language='',subtitles=None):
    with tempfile.TemporaryDirectory() as d,zipfile.ZipFile(source) as z:
        temp=Path(d)
        report,rows=validate_bundle(z,plan,temp,keep_pcm=whisper or subtitles is not None)
        if not rows:
            failed = dict(video_id=plan['video_id'],status='failed',errors=report['errors'],sections=[])
            output.parent.mkdir(exist_ok=True,parents=True)
            fc.save(output,failed)
            return failed
        if whisper:
            transcribe(rows,temp,(home or ROOT/'runtime').resolve(),language)
        matches = (short_asr_v41.check(rows,plan,subtitles,(home or ROOT/'runtime').resolve())
                   if subtitles is not None else {})
        result=dict(schema=1,video_id=plan['video_id'],status=report['status'],errors=report['errors'],
                    plan_sha256=report['plan_sha256'],sections=[],verified=False)
        for row in rows:
            ev=row['evidence']
            cuts=[]
            for item in row['items']:
                audit = matches.get(item['clip_id'], {})
                cut = refine_v41.propose(item,ev,row.get('words', []),audit.get('matched', []))
                cut.update(original=[item['start'],item['end']],short_speech=audit)
                cuts.append(cut)
            result['sections'].append(dict(name=row['name'],source_start=row['start'],source_end=row['end'],
                suggestions=cuts,words=row.get('words',[]),observations={k:v for k,v in ev.items() if k not in ('rms_dbfs','frame_change')}))
        output.parent.mkdir(exist_ok=True,parents=True)
        fc.save(output,result)
        return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('zip',type=Path)
    p.add_argument('--plan',type=Path,default=fc.DEFAULT)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--whisper',action='store_true')
    p.add_argument('--home',type=Path)
    p.add_argument('--language',default='',help='Leave blank for per-section detection')
    p.add_argument('--match-subtitles',type=Path,
                   help='Optional local ASR check against timed YouTube words, also works without a full pass')
    args=p.parse_args()
    result=inspect(args.zip,json.loads(args.plan.read_text('utf-8')),args.output,whisper=args.whisper,
                   home=args.home,language=args.language,
                   subtitles=json.loads(args.match_subtitles.read_text('utf-8')) if args.match_subtitles else None)
    print(result['status'],len(result['sections']),'sections',result.get('errors',[]))
    raise SystemExit(1 if result['status']=='failed' else 0)
