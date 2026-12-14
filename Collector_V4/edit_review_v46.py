"""Prepare evidence for editing selected short proxies. No automatic approval.
Uses real decoded frames, separate subtitle clocks, audio features and optional
locally produced ASR. The editor identifies the event and its complete payoff.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, math, re, tempfile, zipfile
from pathlib import Path
import dense, footage_collect as fc, inspect_footage as ins, refine_v41 as refine, preview, youtube_source as yt

PROMPT='''Watch the candidate if continuous playback is available; otherwise be explicit about sampled frames/audio/transcript limitations. Find the actual visual or verbal hook, minimum necessary setup, completed action, and final satisfying reaction. Reject weak events even with a good caption. Use the full section handles; an editorial anchor is not a detector peak. Choose a natural end, not a fixed clip length. Keep alternative edits when there are two worthwhile beats; avoid a hard cut that hides the payoff. ASR may hallucinate crowd dialogue, and subtitles may be offset: retain independent clocks, corroborate local words, never apply a global correction. Speech gaps or motion spikes alone do not identify a good boundary. After approving an actual clip, brainstorm 20–30 short captions independently. Be a TikTok clip account, not a marketing team: funny, unhinged, playful disrespect/roasting, absurd comparisons, spicy opinions, curiosity, clickbait and playful ragebait when they genuinely fit. A joke or exaggerated opinion can provoke disagreement; never invent an event/result, present a harmful false allegation as fact, or target protected traits. Use emojis and capitals naturally: all five can contain the same emoji if it works, and none is also fine. No emoji quota, required opener, or fixed stylistic slots. Re-read the pool and remove generic descriptions, filler, repeated punchlines, weak references and forced jokes. Select five genuinely competitive, distinct angles; order the best first, and replace weak alternatives instead of padding. Record a brief reason each selected caption works and an event anchor supporting it. No user approval until user rates. Automated checks are structural, not a humour or truth detector.'''

def read_signals(path,plan):
    if path is None:return {}
    with zipfile.ZipFile(path) as z:source=json.loads(z.read('signals.json'))
    if source['id']!=plan['video_id'] or abs(source['duration']-plan['duration'])>1:raise ValueError('signal source mismatch')
    tracks={'primary':source}
    if source.get('alternative'):
        alt=source['alternative']
        if alt['id']!=plan['video_id'] or alt['duration']!=source['duration']:raise ValueError('alternative source mismatch')
        tracks['alternative']=alt
    return tracks

def in_range(words,a,b):
    result=[]
    for row in words:
        if len(row)<3 or not all(fc.number(x) for x in row[:2]) or row[0]>row[1]:raise ValueError('invalid word time')
        if row[0]<b and row[1]>a:result.append(row)
    return result

def lines(words):
    """Keep approximate line times and exact text as independent evidence."""
    out=[];group=[]
    def flush():
        if group:out.append(dict(id=len(out),start=group[0][0],end=group[-1][1],text=' '.join(w[2] for w in group)))
    for w in words:
        if group and (w[0]-group[-1][1]>.65 or w[1]-group[0][0]>8 or re.search(r'[.!?]["\]]?$',group[-1][2])):flush();group=[]
        group.append(w)
    flush();return out

def frame_sheets(row,dest):
    from PIL import Image,ImageDraw
    # One frame per second across the full returned section, not just the first cut.
    # FFmpeg fps filter picks a nearby decoded frame; use finer playback for exact cuts.
    _,streams=preview.probe(row['path']);v=streams['video'];ratio=min(320/v['width'],180/v['height']);w=max(2,round(v['width']*ratio/2)*2);h=max(2,round(v['height']*ratio/2)*2)
    raw=dense.decode(row['path'],row['end']-row['start'],'-an','-vf',f'fps=1:start_time=0,scale={w}:{h}:flags=area,format=rgb24','-f','rawvideo')
    step=w*h*3;n=len(raw)//step
    if len(raw)%step or abs(n-(row['end']-row['start']))>1.1:raise ValueError('frame sample length mismatch')
    files=[];refs=[]
    for offset in range(0,n,20):
        count=min(20,n-offset);cols=min(4,count);rows=math.ceil(count/cols);cw,ch=320,180
        page=Image.new('RGB',(cols*cw,rows*(ch+24)),(22,22,22));draw=ImageDraw.Draw(page);name=f'frames_{offset//20+1:02}.jpg'
        for j in range(count):
            i=offset+j;t=round(row['start']+i,3);im=Image.frombytes('RGB',(w,h),raw[i*step:(i+1)*step]);x,y=j%cols*cw,j//cols*(ch+24)
            page.paste(im,(x+(cw-w)//2,y+(ch-h)//2));draw.text((x+4,y+ch+4),f'frame {i:03} | ~{t:.2f}s',fill='white')
            refs.append(dict(id=i,time=t,file=name,tile=j))
        page.save(dest/name,quality=86);files.append(name)
    return refs,files

def matched_asr(segments,tracks,a,b):
    """Only locally plausible consecutive pairs at comparable source times.
    ASR input must already be in absolute source seconds. Keep track matches separate.
    """
    results=[];matches={k:[] for k in tracks}
    for seg in segments:
        if not all(fc.number(seg.get(k)) for k in ('start','end')) or not a-.25<=seg['start']<seg['end']<=b+.25:continue
        words=in_range(seg.get('words',[]),a,b);check=refine.speech_check(words)
        good=check['usable'] or check['flags']==['low_confidence']
        row=dict(start=seg['start'],end=seg['end'],check=check,matched={})
        for name,ref in tracks.items():
            eligible=[w for w in ref if seg['start']-2<=w[0]<=seg['end']+2]
            points=refine.verified_spans(words,eligible,floor=.45 if check['usable'] else .7) if good else []
            row['matched'][name]=len(points);matches[name].extend(points)
        results.append(row)
    return dict(segments=results,matched={k:[list(x) for x in sorted({tuple(v) for v in rows})] for k,rows in matches.items()},note='Local exact-token pairs at similar times, not proof of the whole transcript or correct speaker.')

def prepare(bundle,plan,output,signals=None,asr_dir=None):
    tracks=read_signals(signals,plan);output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(bundle) as z:
        report,rows=ins.validate_bundle(z,plan,Path(td));sections=[]
        for row in rows:
            dest=output/row['name'];dest.mkdir(exist_ok=True);refs,images=frame_sheets(row,dest);a,b=row['start'],row['end'];ev=row['evidence']
            words={name:in_range(t.get('words',[]),a,b) for name,t in tracks.items()};asr=None
            if asr_dir:
                p=asr_dir/(row['name']+'_asr.json')
                if p.is_file():asr=matched_asr(json.loads(p.read_text('utf-8')),words,a,b)
            dips,attacks=refine.local_features(ev)
            data=dict(name=row['name'],source_start=a,source_end=b,frame_sampling='1 Hz nearby decoded frames; not continuous viewing',frames=refs,images=images,
                      tracks={k:dict(caption=tracks[k].get('caption',''),lines=lines(w)) for k,w in words.items()},
                      asr_corrob=asr,audio=dict(available=ev.get('audio_available',False),pauses=ev.get('pauses',[]),dips=dips,attacks=attacks,peaks=ev.get('peaks',[])),
                      picture_changes=ev.get('large_changes',[]),items=row['items'],automatic_suggestions=[refine.propose(item,ev,corroborated=sorted({tuple(x) for spans in (asr or {}).get('matched',{}).values() for x in spans})) for item in row['items']],verified=False)
            fc.save(dest/'evidence.json',data);sections.append(dict(name=row['name'],frames=len(refs),sheets=len(images),items=[i['clip_id'] for i in row['items']],evidence=hashlib.sha256((dest/'evidence.json').read_bytes()).hexdigest()))
        result=dict(schema=1,video_id=plan['video_id'],plan_sha256=report['plan_sha256'],status=report['status'],sections=sections,verified=False,approved_clips=0)
        fc.save(output/'manifest.json',result);(output/'EDITORIAL_PROMPT.txt').write_text(PROMPT,encoding='utf-8');return result

def anchor_options(item,ev,anchor,matched=(),*,radius=.8):
    """Give nearby alternatives only after editor identifies semantic bounds.
    Do not choose final cuts or let a quiet dip remove a confirmed event/reaction.
    """
    a,h,p,b=(anchor[k] for k in ('start','hook','payoff','end'))
    if not all(fc.number(t) for t in (a,h,p,b)) or not ev['source_start']<=a<=h<=p<=b<=ev['source_end'] or not 8<=b-a<=90:raise ValueError('invalid editorial anchors')
    if not fc.number(radius) or not 0<=radius<=2:raise ValueError('invalid radius')
    dips,attacks=refine.local_features(ev);spans=list(matched)
    def split(t):return any(x+.01<t<y-.01 for x,y in spans)
    def options(t,lo,hi):
        points=[(t,'editor_anchor')]
        points += [(round(x+.01,3),'matched_word_end') for _,x in spans if abs(x-t)<=radius]
        points += [(round(x-.02,3),'matched_word_start') for x,_ in spans if abs(x-t)<=radius]
        points += [(x,'relative_audio_dip') for x,_ in dips if abs(x-t)<=radius]
        points += [(x,'picture_change') for x,_ in ev.get('large_changes',[]) if abs(x-t)<=radius]
        out=[];seen=set()
        for x,k in sorted(points,key=lambda y:(abs(y[0]-t),y[0],y[1])):
            if not lo<=x<=hi or round(x,2) in seen:continue
            out.append(dict(time=x,source=k,possible_split_word=split(x),delta=round(x-t,3)));seen.add(round(x,2))
        return out[:8]
    return dict(clip_id=item['clip_id'],start_options=options(a,max(ev['source_start'],a-radius),min(h,a+radius)),end_options=options(b,max(p,b-radius),min(ev['source_end'],b+radius)),anchor=anchor,verified=False)

def caption_audit(cuts):
    """Style diagnostics, not a humour score or mandatory template.
    Exact duplicate alternatives are invalid. Repeated openers/emoji are suggestions.
    """
    openings=collections.Counter();emoji=collections.Counter();problems=[]
    for cut in cuts:
        options=cut['captions'];key=cut['clip_id']
        if not isinstance(options,list) or len(options)!=5 or any(not isinstance(c,str) or not 5<=len(c.strip())<=140 for c in options):raise ValueError('need five valid captions')
        normalized=[re.sub(r'[^\w]+',' ',c.casefold()).strip() for c in options]
        if len(set(normalized))!=5:raise ValueError('duplicate captions')
        starts=[]
        for c,n in zip(options,normalized):
            words=n.split();op=words[0] if words else '';starts.append(op);openings[op]+=1
            for ch in c:
                if ch in '💀😭😂🤣🔥😳😱':emoji[ch]+=1
        if max(collections.Counter(starts).values(),default=0)>=3:problems.append(dict(clip_id=key,flag='repeated_opening'))
    total=sum(openings.values());return dict(captions=total,opening_counts=dict(openings),emoji_counts=dict(emoji),review_flags=problems,humour_score=None,note='Variation hints only: do not suppress a strong joke or force emojis/controversy.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('footage',type=Path);p.add_argument('--plan',type=Path,required=True);p.add_argument('--signals',type=Path);p.add_argument('--asr-dir',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    print(json.dumps(prepare(a.footage,json.loads(a.plan.read_text('utf-8-sig')),a.output,a.signals,a.asr_dir),indent=2))
