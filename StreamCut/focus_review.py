"""Feedback-free, event-centred research pass. Keep V3 IDs in the original manifest."""
from __future__ import annotations

import argparse
import bisect
import io
import json
import math
import re
from pathlib import Path
import statistics
import zipfile

import auto_research as ar
import chatgpt_research as cr
import compact_review
import moments
import youtube_source as yt


def storyboard_deltas(path, saved):
    """Coarse context only. No motion inference across holes in the storyboard."""
    if not path:
        return []
    from PIL import Image, ImageChops, ImageStat
    frames = []
    with zipfile.ZipFile(path) as z:
        d = json.loads(z.read('storyboards.json'))
        if d['video_id'] != saved['id'] or abs(d['duration']-saved['duration']) > 1:
            raise ValueError('storyboard source mismatch')
        step = d['frame_interval']
        for sheet in d['sheets']:
            times = sheet['timestamps']
            if not times:
                continue
            with Image.open(io.BytesIO(z.read(sheet['file']))) as img:
                cols = min(4, len(times))
                w = img.width//cols
                h = img.height//math.ceil(len(times)/cols)-20
                if min(w,h) <= 0 or img.width*img.height > 12_000_000:
                    raise ValueError('invalid sheet')
                for i,t in enumerate(times):
                    x,y = (i%cols)*w,(i//cols)*(h+20)
                    tile = img.crop((x,y,x+w,y+h)).convert('RGB').resize((12,7),Image.Resampling.BOX)
                    frames.append((t,tile))
    frames.sort(key=lambda x:x[0])
    changes = []
    for (a,before),(b,after) in zip(frames,frames[1:]):
        if .7*step <= b-a <= 1.3*step:
            diff = statistics.mean(ImageStat.Stat(ImageChops.difference(before,after)).mean)
            changes.append(((a+b)/2,diff))
    if len(changes) < 5:
        return []
    values = sorted(v for _,v in changes)
    mid, high = statistics.median(values),values[int(len(values)*.95)]
    return [(round(t,2),round(max(0,min(1,(v-mid)/max(10,high-mid))),3)) for t,v in changes]


def reaction_peaks(saved, lag=3):
    """Measure changes in reaction share even when raw message volume saturates."""
    chat = {int(k):v for k,v in saved.get('chat',{}).items()}
    points = []
    for k in sorted(chat):
        near = [chat[j] for j in range(k-1,k+2) if j in chat]
        base = [chat[j] for j in range(k-40,k+41) if j in chat and abs(k-j) >= 6]
        n,u,x = (sum(r[i] for r in near) for i in range(3))
        N,X = (sum(r[i] for r in base) for i in (0,2))
        if N < 40 or n < 10 or u < 8 or x < 4 or u < .30*n:
            continue
        p = (X+4)/(N+40)
        q = (x+4*p)/(n+4)
        z = (q-p)/math.sqrt(max(.025,p*(1-p))*(1/(n+4)+1/(N+40)))
        if z < 2.6 or q-p < .06:
            continue
        strength = math.log1p(z)*math.sqrt(q-p)
        points.append((max(0,k*3+1.5-lag), round(strength,5)))
    return points


# A setup separated from a reaction by action, or a timed claim followed
# by a challenge, can be worth inspecting even without any audience spike.
SETUP = re.compile(r'(?:areyouready|youready|herewego|onyourmark|watchthis|watchme|imgoingto|imgonna|letstry|let[\x27’]?sdo|comeonlets|iwantyouto|ican[\x27’]?t|yousaid|doyouthink|howlong|howmuch|howold|whatif|onemoretime|lookatthis|(?:one|1)(?:two|2)(?:three|3))')
TURN = re.compile(r'(?:actually|didit|didthat|justdid|wemade|hegotit|shegotit|idid|youdid|no way|noway|noyou|ohmy|whoa|what(?:the|just)|areyouserious|didn[\x27’]?t|(?:\d+|one|two|three|five|ten|thirty)(?:seconds?|minutes?|years?)|never|kidding|cantbelieve|can[\x27’]tbelieve|really\??$)')
STALL = re.compile(r'(?:technicaldifficult|stillwaiting|waitforit|ifonly|wouldhave|would[\x27’]ve|imagineif)')

def exchanges(lines):
    texts = [ar.compact(l['text']) for l in lines]
    points=[]
    for i,line in enumerate(lines):
        if not SETUP.search(texts[i]):
            continue
        start=line['start']
        payoff=[]
        distinct=set()
        j=i+1
        while j<len(lines) and lines[j]['start']-start<=32:
            if lines[j]['start']-start>=1.5:
                match=TURN.search(texts[j])
                if match and match[0] not in distinct:
                    distinct.add(match[0])
                    payoff.append(j)
            j+=1
        if not payoff or any(STALL.search(t) for t in texts[i:j]):
            continue
        last=payoff[-1]
        gap=max((lines[k]['start']-lines[k-1]['end'] for k in range(i+1,last+1)), default=0)
        strength=min(3,len(distinct))+.5*(1<gap<10)+.25*('?' in line['text'])
        points.append(((start+lines[last]['end'])/2,strength,'exchange'))
    return sorted(points,key=lambda r:(-r[1],r[0]))


def rank(saved, changes=()):
    """Interleave V3 leads with reaction-share peaks. Never use stream IDs, labels or subjects."""
    duration = float(saved['duration'])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('invalid duration')
    rows, _ = ar.hybrid(saved)
    speech = []
    for i,row in enumerate(rows):
        if row['score'] <= 0:
            continue
        p = row.get('pair')
        if p:
            t = (p['start']+p['end'])/2
        else:
            t = (row['start']+row['end'])/2
        speech.append((t,1/(i+1),'hybrid'))
    peaks = reaction_peaks(saved)
    def support(t):
        return max((v for s,v in changes if t-19 <= s <= t+6), default=0)
    audience = sorted(((t,v*(1+.18*support(t)),'reaction') for t,v in peaks if t < duration),
                      key=lambda r:(-r[1],r[0]))
    # Collapse the 3-second bins of one outburst *before* interleaving.
    distinct = []
    for x in audience:
        if all(abs(x[0]-y[0]) >= 35 for y in distinct):
            distinct.append(x)
    dialogue = []
    for x in exchanges(ar.lines_for(saved['words'])[0]):
        if all(abs(x[0]-y[0]) >= 35 for y in dialogue):
            dialogue.append(x)
    leads = []
    for i in range(max(len(distinct),math.ceil(len(speech)/2),len(dialogue))):
        for t,value,kind in speech[2*i:2*i+2]+distinct[i:i+1]+dialogue[i:i+1]:
            if any(abs(r['peak']-t)<34 for r in leads):
                continue
            a = max(0,math.floor(t - (28 if kind=='reaction' else 21)))
            b = min(duration,a+42)
            if b-a < 8:
                continue
            leads.append(dict(peak=round(t,3),start=a,end=b,via=kind,
                              strength=round(value,4),scene_change=support(t)))
    return leads


def select(leads, budget):
    """Reserve exact timeline seconds once. Distinct events can share context."""
    if not math.isfinite(budget) or budget<0:
        raise ValueError('invalid budget')
    picked = []
    intervals = []
    for row in leads:
        merged = []
        for a,b in sorted(intervals+[(row['start'],row['end'])]):
            if merged and merged[-1][1]>=a:
                merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
            else:
                merged.append((a,b))
        if sum(b-a for a,b in merged)<=budget:
            intervals=merged
            picked.append(row)
    return picked,round(sum(b-a for a,b in intervals),3)


def prepare(source, output, budget=900, visuals=None):
    saved = ar.load(source)
    yt.watch(saved['id'])
    output = Path(output)
    output.mkdir(exist_ok=True,parents=True)
    manifest = compact_review.complete_manifest(saved)
    delta = storyboard_deltas(visuals,saved)
    ranked = rank(saved,delta)
    chosen,seconds = select(ranked,budget)
    lines, _ = ar.lines_for(saved['words'])
    times = [x['start'] for x in lines]
    def interval(a,b):
        return [r['id'] for r in lines[max(0,bisect.bisect_left(times,a)-1):bisect.bisect_left(times,b)] if r['end']>a]
    scope = []
    for lead in chosen:
        t = lead['peak']
        w = min(manifest['windows'],key=lambda w:abs(t-(w['start']+w['end'])/2))
        scope.append(lead | dict(window_id=w['window_id'],line_ids=interval(lead['start'],lead['end'])))
    report = dict(schema=1,video_id=saved['id'],package_id=manifest['package_id'],
                  method='V4 focus windows for semantic review, not automatic approvals',
                  budget=budget,seconds=seconds,storyboard_pairs=len(delta),focus=scope,
                  deferred=len(ranked)-len(chosen))
    cr.write(output/'manifest.json',manifest)
    cr.write(output/'focus.json',report)
    ids = {r['window_id'] for r in scope}
    windows = [w for w in manifest['windows'] if w['window_id'] in ids]
    batch = compact_review.compact(manifest,windows)
    with zipfile.ZipFile(output/'Focus.zip','w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('focus.json',cr.canonical(report))
        z.writestr('batch.json',cr.canonical(batch))
        z.writestr('PROMPT.txt',compact_review.PROMPT+
                   '\nFocus ranges identify activity within each 90s review window. Use its full line table to hear the setup and finish the reaction. Ignore duplicated events. Return one decision for each supplied window. A high score does not require a proposal.')
    return report


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('signals')
    p.add_argument('output')
    p.add_argument('--seconds',type=int,default=900)
    p.add_argument('--visuals')
    args=p.parse_args()
    r=prepare(args.signals,args.output,args.seconds,args.visuals)
    print(len(r['focus']), 'focus ranges;',r['seconds'],'unique seconds. No automatic approvals.')
