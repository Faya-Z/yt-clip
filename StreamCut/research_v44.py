"""Independent dual-track discovery and evidence-grounded media requests.

Research only. Ranking is retrieval, never automatic clip approval. No external
model calls; the ordered media hypotheses come from a recorded editorial pass.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics
import zipfile

import auto_research as ar
import chatgpt_research as cr
import coverage_v42 as cov
import focus_review as focus
import research_v43 as v43


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def source_tracks(saved, alternate=None):
    tracks = {'primary': saved}
    alt = alternate if alternate is not None else saved.get('alternative')
    if alt:
        if not isinstance(alt, dict) or alt.get('id') != saved['id'] or alt.get('duration') != saved['duration']:
            raise ValueError('different caption source')
        tracks['alternative'] = alt
    return tracks


def gaps(ranges, duration):
    merged = cov.merge([(max(0, a), min(duration, b)) for a, b in ranges])
    out = []; t = 0
    for a, b in merged:
        if t < a: out.append([t, a])
        t = b
    if t < duration: out.append([t, duration])
    return out


def validated_frames(story, duration):
    step = story.get('frame_interval')
    if not number(step) or step <= 0: raise ValueError('invalid frame interval')
    frames = []
    seen = set(); files = set()
    for sheet in story['sheets']:
        name = sheet['file']
        if not re.fullmatch(r'sheet_\d{5}\.jpg', name) or name in files:
            raise ValueError('invalid or duplicated sheet')
        files.add(name)
        times = sheet['timestamps']
        if not isinstance(times,list) or not times: raise ValueError('empty sheet')
        for i,t in enumerate(times):
            if not number(t) or not 0 <= t < duration or t in seen or (i and t <= times[i-1]):
                raise ValueError('invalid or duplicated frame timestamp')
            frames.append([t,name,i]);seen.add(t)
    return sorted(frames), step


def read_visuals(path, saved):
    """Validate sheet geometry and bytes, without interpreting images as motion."""
    from PIL import Image
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        if len(set(names)) != len(names): raise ValueError('duplicate archive member')
        story=json.loads(z.read('storyboards.json'))
        if story['video_id'] != saved['id'] or abs(story['duration']-saved['duration']) > 1:
            raise ValueError('wrong visual source')
        frames,step=validated_frames(story,saved['duration'])
        for row in story['sheets']:
            name=row['file'];n=len(row['timestamps']);cols=min(4,n);rows=math.ceil(n/cols)
            if z.getinfo(name).file_size>8*1024*1024:raise ValueError('oversized image sheet')
            with Image.open(io.BytesIO(z.read(name))) as im:
                if im.width*im.height>12_000_000 or im.width%cols or im.height%rows or im.height//rows<=20:
                    raise ValueError('invalid image sheet geometry')
                im.verify()
    return story,frames,step


def word_spans(track, duration):
    out=[]
    for row in track.get('words',[]):
        if len(row)<3 or not all(map(number,row[:2])) or not 0<=row[0]<=row[1]<=duration+1 or not isinstance(row[2],str):
            raise ValueError('invalid word evidence')
        if row[0]<row[1] and row[2].strip():out.append((row[0],min(duration,row[1])))
    return out


def timing_comparison(tracks, n=5):
    """Unique exact phrase anchors; only a diagnostic, never auto-retime captions.

    Avoid matching repetitions and untranslated tags. Matched phrases can still
    contain timing errors, and both tracks may share recognition errors.
    """
    if 'alternative' not in tracks:return None
    def anchors(track):
        tokens=[]
        for a,b,text,*_ in track['words']:
            if '[' in text or ']' in text: continue
            for w in re.findall(r"[a-z0-9]+",text.casefold()):tokens.append((w,a))
        seen={};repeated=set()
        for i in range(len(tokens)-n+1):
            key=tuple(w for w,_ in tokens[i:i+n])
            if tokens[i+n-1][1]-tokens[i][1]>15:continue
            if key in seen:repeated.add(key)
            else:seen[key]=tokens[i][1]
        return {k:v for k,v in seen.items() if k not in repeated}
    a,b=map(anchors,(tracks['primary'],tracks['alternative']))
    deltas=[a[k]-b[k] for k in a.keys()&b.keys() if abs(a[k]-b[k])<=20]
    if not deltas:return {'anchors':0,'note':'No reliable exact phrase matches within 20 seconds.'}
    absolute=sorted(map(abs,deltas))
    return dict(anchors=len(deltas),median_primary_minus_alternative=round(statistics.median(deltas),3),
                p90_absolute_difference=round(absolute[math.ceil(.9*len(absolute))-1],3),
                min_difference=round(min(deltas),3),max_difference=round(max(deltas),3),
                note='Unique matching five-word anchors within 20 seconds; not verified word times or a correction offset.')


def evidence_audit(saved, story=None, alternate=None):
    duration=saved['duration']
    if not number(duration) or duration<=0:raise ValueError('invalid duration')
    tracks=source_tracks(saved,alternate); all_spans=[];report={}
    for name,track in tracks.items():
        spans=word_spans(track,duration);all_spans.extend(spans)
        report[name]=dict(words=len(track.get('words',[])),timed_seconds=round(cov.coverage(spans),3),
                          gaps_over_30s=[r for r in gaps(spans,duration) if r[1]-r[0]>30])
    out=dict(duration=duration,audience_available=bool(saved.get('chat')),replay_available=bool(saved.get('heat')),
             tracks=report,either_track_timed_seconds=round(cov.coverage(all_spans),3),
             neither_track_gaps_over_30s=[r for r in gaps(all_spans,duration) if r[1]-r[0]>30],
             timing_comparison=timing_comparison(tracks))
    if story:
        if story['video_id']!=saved['id'] or abs(story['duration']-duration)>1:raise ValueError('wrong visual source')
        frames,step=validated_frames(story,duration)
        span=[(max(0,t-step/2),min(duration,t+step/2)) for t,_,_ in frames]
        holes=gaps(span,duration)
        out['visuals']=dict(frames=len(frames),sheets=len(story['sheets']),frame_interval=step,
            nearest_sample_span_seconds=round(cov.coverage(span),3),
            nearest_sample_fraction=round(cov.coverage(span)/duration,6),
            longest_gap_seconds=round(max((b-a for a,b in holes),default=0),3),
            gaps_over_30s=[r for r in holes if r[1]-r[0]>30],
            note='Approximate half-cadence neighbourhood of stills, not continuous footage coverage.')
    return out


def dual_rank(saved, alternate=None, changes=()):
    """Interleave primary and supplemental speech leads, not two audience votes.

    Preserve the baseline order where the second track adds no distinct region.
    Context expansion is separate; unreviewed windows remain in the full queue.
    """
    tracks=source_tracks(saved,alternate)
    primary=focus.rank(saved,changes)
    if 'alternative' not in tracks or not tracks['alternative'].get('words'):return primary
    alt=dict(saved,words=tracks['alternative']['words'],chat={},heat=[],chapters=[])
    supplement=focus.rank(alt)
    # Allocate one supplementary discovery slot after two baseline slots.
    # This is a policy, not learned or proven optimal on a blind benchmark.
    chosen=[];seen=[]
    for i in range(max(math.ceil(len(primary)/2),len(supplement))):
        for seq,label in ((primary[2*i:2*i+2],'primary'),(supplement[i:i+1],'alternative')):
            for r in seq:
                if any(abs(r['peak']-t)<24 for t in seen):continue
                chosen.append(r|{'track':label});seen.append(r['peak'])
    return chosen


def fresh_manifest(saved, story, alternate=None):
    tracks=source_tracks(saved,alternate)
    prior=dict(video_id=saved['id'],duration=saved['duration'],windows=[])
    return v43.manifest(saved,tracks.get('alternative'),story,prior,[])


def validate_hypotheses(m,record):
    """Explicit editorial preference order; only provisional media hypotheses.

    Verify time and evidence provenance. Do not manufacture full-block decisions
    or claim that any supplied premise is true based solely on its references.
    """
    v43.assert_identity(m,'package_id');v43.assert_identity(record,'record_id')
    if record['package_id']!=m['package_id'] or record['video_id']!=m['video_id']:raise ValueError('wrong hypothesis source')
    events=record['events'];seen=set();lines={k:{r['id']:r for r in v['lines']} for k,v in m['tracks'].items()}
    if not isinstance(events,list):raise ValueError('invalid hypotheses')
    for e in events:
        key=e['id'];a,b,t=e['start'],e['end'],e['event_time']
        if not isinstance(key,str) or not re.fullmatch(r'c\d{3}',key) or key in seen:raise ValueError('invalid event ID')
        seen.add(key)
        if (not all(map(number,(a,b,t))) or not 0<=a<=t<b<=m['duration'] or not 8<=b-a<=90 or e.get('verified') is not False):raise ValueError('invalid provisional interval')
        for field in ('premise','payoff_to_check','uncertainty'):
            if not isinstance(e.get(field),str) or not 8<=len(e[field].strip())<=1000:raise ValueError('missing editorial rationale')
        refs=e.get('evidence')
        if not isinstance(refs,list) or not 1<=len(refs)<=30:raise ValueError('missing evidence')
        for ref in refs:
            if not isinstance(ref,list) or len(ref)!=2 or not isinstance(ref[0],str) or type(ref[1]) is not int:raise ValueError('bad evidence reference')
            kind,i=ref
            if kind=='frame' and 0<=i<len(m['frames']):lo=hi=m['frames'][i][0]
            elif kind in lines and i in lines[kind]:lo,hi=lines[kind][i]['start'],lines[kind][i]['end']
            else:raise ValueError('unknown evidence reference')
            if hi<a-15 or lo>b+15:raise ValueError('evidence unrelated in time')
    return events


def collector_jobs(items,duration):
    """Mirror the existing collector's 15-second handles / <=2s join rule."""
    jobs=[]
    for item in sorted(items,key=lambda i:i['start']):
        a=max(0,round(item['start']-15,6));b=min(duration,round(item['end']+15,6))
        if jobs and a<=jobs[-1][1]+2 and b-jobs[-1][0]<=150:
            jobs[-1][1]=max(b,jobs[-1][1])
        else:jobs.append([a,b])
    return jobs


def ranked_plan(m,record,max_seconds=480,max_jobs=6):
    """Select by editorial priority rather than earliest timestamp.

    Exact collector job budgets, including merged gaps and handles; preserve all
    deferred hypotheses in the selection report. No fixed quota.
    """
    if not number(max_seconds) or not 0<=max_seconds<=540 or type(max_jobs) is not int or not 1<=max_jobs<=6:raise ValueError('invalid media budget')
    events=validate_hypotheses(m,record);items=[];selected=[];deferred=[]
    for e in events:
        if len(items)>=12:deferred.append({'id':e['id'],'reason':'item_limit'});continue
        a,b=e['start'],e['end']
        if any(abs(e['event_time']-x['event_time'])<8 or min(b,x['end'])-max(a,x['start'])>.65*min(b-a,x['end']-x['start']) for x in selected):
            deferred.append({'id':e['id'],'reason':'overlapping_event'});continue
        item=dict(clip_id=e['id'],start=a,end=b)
        jobs=collector_jobs(items+[item],m['duration']);cost=sum(y-x for x,y in jobs)
        if len(jobs)>max_jobs or cost>max_seconds or cost>=m['duration']*.9:
            deferred.append({'id':e['id'],'reason':'media_budget'});continue
        items.append(item);selected.append(e)
    jobs=collector_jobs(items,m['duration'])
    plan=dict(schema=1,video_id=m['video_id'],duration=m['duration'],language='',items=items)
    return plan,dict(selected=[e['id'] for e in selected],deferred=deferred,sections=len(jobs),
                     planned_seconds=round(sum(b-a for a,b in jobs),3),ranges=jobs,verified_clips=0)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('signals');p.add_argument('visuals');p.add_argument('output');a=p.parse_args()
    saved=ar.load(a.signals);story,_,_=read_visuals(a.visuals,saved);folder=Path(a.output);folder.mkdir(parents=True,exist_ok=True)
    m=fresh_manifest(saved,story);cr.write(folder/'manifest.json',m)
    cr.write(folder/'evidence_audit.json',evidence_audit(saved,story))
    leads=dual_rank(saved,changes=focus.storyboard_deltas(a.visuals,saved));cr.write(folder/'dual_discovery.json',leads)
    packets=v43.batches(m);q=folder/'queue';q.mkdir(exist_ok=True)
    for f in q.glob('batch_*.json'):f.unlink()
    for i,b in enumerate(packets): (q/f'batch_{i+1:03}.json').write_bytes(cr.canonical(b))
    print(f'{len(m["blocks"])} blocks prepared, {len(packets)} batches, {len(leads)} discovery leads. No automatic approvals.')

if __name__=='__main__':main()
