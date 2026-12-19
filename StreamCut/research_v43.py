"""Research-only evidence batches, coverage ledger and bounded media requests.
No model calls, no claim of reviewed content until a response is supplied.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path
import zipfile
import json
from collections import Counter
import auto_research as ar
import chatgpt_research as cr
import coverage_v42 as cov
import youtube_source as yt

SCHEMA = 2
PROMPT = cov.PROMPT + '''
Review ONLY the listed core blocks; context is for interpreting the core. Both caption tracks are independent, fallible evidence. IDs in each track are separate. Chat rows are [3-second-bin, messages, participants, reactions], not proof of humour. The storyboard timestamps are approximate. A still of someone holding a chicken is NOT evidence of a chase, fall, or successful catch. For each block return exactly one decision: reject (specific reason), insufficient_evidence (reason; no forced footage request), or needs_media (one or more concrete event hypotheses with evidence references and time ranges). An ordinary event with no distinctive twist should be rejected, even if it is loud or popular. Do not generate TikTok captions or claim final timing until continuous footage confirms a worthwhile event. A media request is NOT a final clip. Never use an event merely because a caption could make it funny.
Response format: {"schema":2,"batch_id":"...","video_id":"...","decisions":[{"block_id":"b0000","outcome":"needs_media","reason":"why this warrants checking rather than a generic clip","events":[{"start":number,"end":number,"event_time":number,"premise":"specific observed/hypothesised action","payoff_to_check":"what would make it worth clipping","evidence":[["primary",line_id],["alternative",line_id],["frame",frame_id]],"priority":"high"}]}]}. Empty events required for other outcomes. Event_time must fall inside the core (not only context); provisional start/end inside context, 8–90 seconds. Return no event unless it is supported by the supplied evidence. Priority is high only for a distinctive premise with a plausible payoff; otherwise medium. No minimum quota. If unsure about motion, use insufficient_evidence rather than guessing.''' 


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def audience(saved, a, b):
    # Keep the original three-second bins; don't pretend summed distinct users
    # are unique across the full block. Missing bins are unknown, not zero.
    bins = []
    for k in range(max(0, math.floor(a/3)), math.ceil(b/3)):
        row = saved.get('chat', {}).get(str(k))
        if isinstance(row, list) and len(row) == 3 and all(type(v) is int and v >= 0 for v in row):
            bins.append([k, *row])
    return bins


def heat(saved, a, b):
    # Standard signals format: [start, end, value] triples.
    return [r for r in saved.get('heat', []) if isinstance(r, list) and len(r)==3
            and all(number(v) for v in r) and r[0] < b and r[1] > a]


def manifest(saved, alternative, storyboard, previous, reviewed):
    yt.watch(saved['id'])
    base = cov.build(saved, alternative, storyboard, previous, reviewed)
    # Retain raw source hashes so a refreshed subtitle track cannot silently
    # change evidence in an already-reviewed batch.
    base.update(schema=SCHEMA, prompt=PROMPT, source_sha256=cr.digest(saved),
                alternative_sha256=cr.digest(alternative) if alternative else None,
                storyboard_sha256=cr.digest(storyboard) if storyboard else None,
                audience_available=bool(saved.get('chat')), replay_available=bool(saved.get('heat')))
    for block in base['blocks']:
        a, b = block['context']
        block['chat'] = audience(saved,a,b)
        block['heat'] = heat(saved,a,b)
        block['speech_evidence'] = any(block['line_ids'].values())
        block['visual_evidence'] = bool(block['frame_ids'])
    base['package_id'] = cr.digest(base)
    return base


def assert_identity(obj, key):
    if not isinstance(obj,dict) or obj.get(key) != cr.digest({k:v for k,v in obj.items() if k!=key}):
        raise ValueError('evidence identity mismatch')


def packet(m, blocks):
    ids = {k: set() for k in m['tracks']}
    frames = set()
    for b in blocks:
        frames.update(b['frame_ids'])
        for k,v in b['line_ids'].items(): ids[k].update(v)
    out = dict(schema=SCHEMA, package_id=m['package_id'], video_id=m['video_id'], duration=m['duration'],
               audience_available=m['audience_available'], replay_available=m['replay_available'],
               blocks=blocks, tracks={k: {'fragmented':v['fragmented'],
                    'lines': [[r['id'],r['start'],r['end'],r['text']] for r in v['lines'] if r['id'] in ids[k]]}
                    for k,v in m['tracks'].items()},
               frames=[[i,*m['frames'][i]] for i in sorted(frames)])
    out['batch_id'] = cr.digest(out)
    return out


def batches(m, max_blocks=8, max_bytes=48000):
    assert_identity(m,'package_id')
    if type(max_blocks) is not int or max_blocks<1 or type(max_bytes) is not int or max_bytes<1024:
        raise ValueError('invalid batch limits')
    # First pass: previously unreviewed/partial cores, chronological order to
    # preserve story context. Second pass: already reviewed cores for comparison.
    groups = [[b for b in m['blocks'] if b['prior_review_status']!='full'],
              [b for b in m['blocks'] if b['prior_review_status']=='full']]
    out=[]
    for group in groups:
        current=[]
        for b in group:
            if current and (len(current)>=max_blocks or len(cr.canonical(packet(m,current+[b])))>max_bytes):
                out.append(packet(m,current)); current=[]
            current.append(b)
            if len(cr.canonical(packet(m,current)))>max_bytes:
                # Never silently truncate evidence to fit a context limit.
                raise ValueError('single block exceeds byte limit; use smaller core')
        if current: out.append(packet(m,current))
    return out


def validate(m,batch,response):
    assert_identity(m,'package_id')
    return _validate_batch(m,batch,response)


def _validate_batch(m,batch,response):
    # The caller verifies this manifest once per synchronous operation. Never
    # cache the verification across disk reads, requests or job boundaries.
    assert_identity(batch,'batch_id')
    expected={b['id']:b for b in batch['blocks']}
    original={b['id']:b for b in m['blocks']}
    if len(expected)!=len(batch['blocks']) or any(original.get(k)!=b for k,b in expected.items()) or packet(m,batch['blocks'])!=batch:
        raise ValueError('batch scope mismatch')
    if (not isinstance(response,dict) or response.get('schema')!=SCHEMA or response.get('batch_id')!=batch['batch_id']
            or response.get('video_id')!=m['video_id'] or not isinstance(response.get('decisions'),list)):
        raise ValueError('wrong response identity')
    seen=set(); events=[]
    for d in response['decisions']:
        if not isinstance(d,dict): raise ValueError('invalid decision')
        key=d.get('block_id'); reason=d.get('reason'); outcome=d.get('outcome'); items=d.get('events')
        if (key not in expected or key in seen or outcome not in ('reject','insufficient_evidence','needs_media')
            or not isinstance(reason,str) or not 5<=len(reason.strip())<=2000 or not isinstance(items,list)
            or bool(items)!=(outcome=='needs_media') or len(items)>5):
            raise ValueError('invalid block decision')
        seen.add(key); b=expected[key]
        for e in items:
            if not isinstance(e,dict): raise ValueError('invalid event')
            a,t,z=(e.get(k) for k in ('start','event_time','end'))
            if (not all(map(number,(a,t,z))) or not b['context'][0]<=a<=t<z<=b['context'][1]
                or not b['core'][0]<=t<b['core'][1] or not 8<=z-a<=90):
                raise ValueError('event outside reviewed scope')
            for k in ('premise','payoff_to_check'):
                if not isinstance(e.get(k),str) or not 8<=len(e[k].strip())<=1000: raise ValueError('missing event rationale')
            if e.get('priority') not in ('high','medium'): raise ValueError('invalid priority')
            refs=e.get('evidence')
            if not isinstance(refs,list) or not refs or len(refs)>20: raise ValueError('missing evidence')
            for ref in refs:
                if not isinstance(ref,list) or len(ref)!=2 or not isinstance(ref[0],str) or type(ref[1]) is not int:
                    raise ValueError('invalid evidence reference')
                kind,i=ref
                allowed=b['frame_ids'] if kind=='frame' else b['line_ids'].get(kind,[])
                if i not in allowed: raise ValueError('evidence outside block')
                if kind=='frame':
                    lo=hi=m['frames'][i][0]
                else:
                    line=next(r for r in m['tracks'][kind]['lines'] if r['id']==i)
                    lo,hi=line['start'],line['end']
                if hi<a-10 or lo>z+10: raise ValueError('evidence unrelated in time')
            events.append({k:e[k] for k in ('start','event_time','end','premise','payoff_to_check','evidence','priority')}
                          |dict(block_id=key, status='needs_media', verified=False))
    if seen!=set(expected): raise ValueError('incomplete response; missing blocks are not reviewed')
    return events


def ledger(m, pairs):
    # A 4-hour replay can have fifty batches sharing one large manifest.
    # Check every batch and decision even when they have been seen before.
    pairs=list(pairs)
    assert_identity(m,'package_id')
    seen=set(); events=[]; counts=Counter()
    for batch,response in pairs:
        ev=_validate_batch(m,batch,response)
        keys={d['block_id'] for d in response['decisions']}
        if seen&keys: raise ValueError('repeated block review')
        seen.update(keys); events.extend(ev); counts.update(d['outcome'] for d in response['decisions'])
    seconds=sum(b['core'][1]-b['core'][0] for b in m['blocks'] if b['id'] in seen)
    record=dict(schema=SCHEMA,video_id=m['video_id'],package_id=m['package_id'],reviewed_block_ids=sorted(seen),reviewed_blocks=len(seen),
                total_blocks=len(m['blocks']),reviewed_core_seconds=round(seconds,3),duration=m['duration'],
                review_complete=len(seen)==len(m['blocks']),counts=dict(counts),events=events,
                verified_clips=0,automatic_integration=False)
    record['ledger_id']=cr.digest(record)
    return record


def plan(m, record, max_seconds=240):
    # Bounded hypotheses only. Preserve competing takes in the ledger, avoid
    # downloading overlapping hypotheses twice. Existing collector limits apply.
    assert_identity(m,'package_id')
    assert_identity(record,'ledger_id')
    if record.get('package_id')!=m['package_id'] or record.get('video_id')!=m['video_id']:
        raise ValueError('wrong ledger')
    if not number(max_seconds) or not 0<=max_seconds<=540: raise ValueError('invalid media budget')
    items=[]; ranges=[]
    for e in sorted(record['events'],key=lambda e:(e['priority']!='high',e['event_time'],e['start'])):
        a,b=e['start'],e['end']
        if not all(map(number,(a,b))) or not 0<=a<b<=m['duration'] or not 8<=b-a<=90: raise ValueError('bad event interval')
        if any(abs(e['event_time']-i['event_time'])<8 or min(b,i['end'])-max(a,i['start'])>.65*min(b-a,i['end']-i['start']) for i in items):
            continue
        trial=cov.merge(ranges+[(max(0,a-15),min(m['duration'],b+15))])
        # Allow for collector's <=2 second merge gaps conservatively.
        if len(items)>=6 or cov.coverage(trial)+2*len(items)>max_seconds: continue
        if any(y-x>150 for x,y in trial): continue
        ranges=trial
        items.append(dict(clip_id=f'c{len(items):03}',start=a,end=b,event_time=e['event_time']))
    return dict(schema=1,video_id=m['video_id'],duration=m['duration'],language='',
                items=[{k:v for k,v in i.items() if k!='event_time'} for i in items])


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    q=sub.add_parser('prepare');q.add_argument('signals');q.add_argument('alternative');q.add_argument('visuals');q.add_argument('blind');q.add_argument('output')
    q=sub.add_parser('review');q.add_argument('folder');q.add_argument('responses',nargs='+');q.add_argument('--output',required=True);q.add_argument('--plan');q.add_argument('--max-seconds',type=float,default=240)
    a=p.parse_args()
    if a.cmd=='prepare':
        folder=Path(a.output);folder.mkdir(parents=True,exist_ok=True);blind=Path(a.blind)
        with zipfile.ZipFile(a.visuals) as z: story=json.loads(z.read('storyboards.json'))
        m=manifest(ar.load(a.signals),cr.read(a.alternative),story,cr.read(blind/'manifest.json'),[d['window_id'] for d in cr.read(blind/'response.json')['decisions']])
        packets=batches(m)
        existing=folder/'manifest.json'
        if existing.exists() and cr.read(existing).get('package_id')!=m['package_id']:
            raise ValueError('use a new folder for changed source evidence')
        for stale in folder.glob('batch_*.json'):
            if stale.stem.removeprefix('batch_').isdigit(): stale.unlink()
        cr.write(existing,m);(folder/'PROMPT.txt').write_text(PROMPT,encoding='utf-8')
        for i,b in enumerate(packets): (folder/f'batch_{i+1:03}.json').write_bytes(cr.canonical(b))
        print(f'{len(m["blocks"])} blocks, {len(packets)} batches; zero new reviews')
    else:
        folder=Path(a.folder);m=cr.read(folder/'manifest.json'); by_id={}
        for f in folder.glob('batch_*.json'):
            b=cr.read(f);by_id[b['batch_id']]=b
        pairs=[]
        for f in a.responses:
            r=cr.read(f);pairs.append((by_id[r['batch_id']],r))
        record=ledger(m,pairs);cr.write(a.output,record)
        if a.plan:
            data=plan(m,record,a.max_seconds)
            # Write even a zero-item plan: the collector refuses it, preventing
            # stale requests when a subsequent review rejects everything.
            cr.write(a.plan,data)
        print(record['reviewed_blocks'],'reviewed blocks;',len(record['events']),'unverified event hypotheses')

if __name__=='__main__':main()
