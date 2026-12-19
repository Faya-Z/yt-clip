"""Offline replay bundle import, experimental retrieval, and complete editorial queue.
No paid model/API, auto-approval, footage request, or holdout feedback in discovery.
"""
from __future__ import annotations
import argparse, collections, hashlib, io, json, math, re, tempfile, zipfile
from pathlib import Path
import auto_research as ar, benchmark_v43 as bench, chatgpt_research as cr, coverage_v42 as cov
import focus_review as focus, research_v43 as v43, research_v44 as v44, moments, youtube_source as yt

MIB=1024**2
PROMPT='''Review evidence as a clip editor, not a popularity ranker. A distinctive premise + actual unexpected/funny/impressive payoff is the target. Reject routine talk, generic shouting, sightseeing or reactions without a specific event. Avoid repeated versions of one event. Preserve opening context and the completed reaction; no target number. Missing evidence is unknown, not bad content. Rank hints are navigation aids only. Keep the entire ownership-block queue, including quiet areas. Do not confuse stills, captions, ASR or chat with continuous video. Only request bounded media for a concrete hypothesis. After approving an actual clip, brainstorm 20–30 short captions independently. Be a TikTok clip account, not a marketing team: funny, unhinged, playful disrespect/roasting, absurd comparisons, spicy opinions, curiosity, clickbait and playful ragebait when they genuinely fit. A joke or exaggerated opinion can provoke disagreement; never invent an event/result, present a harmful false allegation as fact, or target protected traits. Use emojis and capitals naturally: all five can contain the same emoji if it works, and none is also fine. No emoji quota, required opener, or fixed stylistic slots. Re-read the pool and remove generic descriptions, filler, repeated punchlines, weak references and forced jokes. Select five genuinely competitive, distinct angles; order the best first, and replace weak alternatives instead of padding. Record a brief reason each selected caption works and an event anchor supporting it. No user approval until user rates. Automated checks are structural, not a humour or truth detector.'''

def safe_archive(z,max_members,max_total):
    names=z.namelist()
    if (len(names)>max_members or len(set(names))!=len(names) or any('/' in n or '\\' in n or n in ('.','..') for n in names)
        or sum(i.file_size for i in z.infolist())>max_total):raise ValueError('unexpected archive contents')
    return names

def load_bundle(source,folder,expected=None):
    """Verify outer hashes, bounded inner contents, source identity and duration.
    Preserve diagnostics; a visual-only source is valid, absence of all evidence is not a verdict.
    """
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    paths={};report={};saved=None;story=None
    with zipfile.ZipFile(source) as z:
        names=safe_archive(z,3,130*MIB)
        if z.getinfo('replay.json').file_size>MIB:raise ValueError('oversized replay manifest')
        meta=json.loads(z.read('replay.json'));vid=meta['video_id'];yt.watch(vid)
        if expected is not None and vid!=expected:raise ValueError('wrong replay ID')
        if meta.get('schema')!=1 or meta.get('media_downloaded') is not False or set(meta['inputs'])-{'signals','visuals'}:raise ValueError('unsupported replay bundle')
        allowed={'replay.json'}
        for kind,row in meta['inputs'].items():
            label='Signals' if kind=='signals' else 'Visuals';name=row['file']
            if not re.fullmatch(rf'StreamCut_{label}_{vid}(?:_partial|_diagnostic)?\.zip',name):raise ValueError('unexpected source name')
            allowed.add(name)
            if row['size']!=z.getinfo(name).file_size or row['size']>(24*MIB if kind=='signals' else 100*MIB):raise ValueError('source size mismatch')
            raw=z.read(name)
            if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('source checksum mismatch')
            with zipfile.ZipFile(io.BytesIO(raw)) as inner:
                entries=safe_archive(inner,2 if kind=='signals' else 201,48*MIB if kind=='signals' else 140*MIB)
                diag='diagnostics.json' if kind=='signals' else 'storyboards.json'
                report[kind]=json.loads(inner.read(diag))
                if report[kind]['video_id']!=vid:raise ValueError('inner source mismatch')
                if kind=='signals' and 'signals.json' in entries:
                    if set(entries)!={'diagnostics.json','signals.json'}:raise ValueError('unexpected signal entries')
                    if row['usable']:saved=json.loads(inner.read('signals.json'))
                elif kind=='visuals' and row['usable']:
                    story=report[kind]
                    if set(entries)!={'storyboards.json'}|{s['file'] for s in story['sheets']}:raise ValueError('unexpected visual entries')
                elif set(entries)!={diag}:raise ValueError('unexpected diagnostic entries')
            # Never use extractall on user archives; only fixed validated paths.
            path=folder/name
            if path.exists() and path.read_bytes()!=raw:raise ValueError('different evidence already saved to this folder')
            path.write_bytes(raw);paths[kind]=path
        if set(names)!=allowed:raise ValueError('unlisted archive entries')
    if saved is None and story is not None:
        saved=dict(id=vid,duration=story['duration'],title=vid,words=[],chat={},heat=[],chapters=[],caption='',warnings=['No usable signal track; visual-only review.'])
    if saved is None:return None,None,paths,report,meta
    d=saved['duration']
    if saved['id']!=vid or not v44.number(d) or not 0<d<=86400 or not v44.number(meta['duration']) or abs(d-meta['duration'])>1:raise ValueError('invalid source duration')
    if story is not None:story,_,_=v44.read_visuals(paths['visuals'],saved)
    v44.evidence_audit(saved,story)
    return saved,story,paths,report,meta

def channels(saved,changes=()):
    """Independent retrieval cues, no label input or subject-specific rules."""
    d=saved['duration'];tracks=v44.source_tracks(saved)
    # Strip audience from the speech channel so a crowd spike is not counted twice.
    speech=lambda s:dict(saved,words=s['words'],chat={},heat=[],chapters=[])
    sources={k:focus.rank(speech(t)) for k,t in tracks.items() if t.get('words')}
    concrete=[]
    for k,t in tracks.items():
        for r in bench.lexical_leads(speech(t)):concrete.append(r|{'track':k})
    concrete.sort(key=lambda x:(-x['strength'],x['peak'],x['track']))
    def peaks(rows,kind):
        out=[]
        for t,value in sorted(rows,key=lambda r:(-r[1],r[0])):
            if value<=0 or not 0<=t<d or any(abs(t-r['peak'])<35 for r in out):continue
            a,b=max(0,t-21),min(d,t+21)
            if b-a>=8:out.append(dict(peak=round(t,3),start=a,end=b,strength=round(value,4),via=kind))
        return out
    sources['concrete_language']=concrete
    sources['audience']=peaks(focus.reaction_peaks(saved),'reaction')
    sources['replay']=peaks([((a+b)/2,v) for a,b,v in moments.replay_bands(saved.get('heat',[]))],'replay_band')
    sources['visual_change']=peaks(changes,'visual_change')
    return {k:v for k,v in sources.items() if v}

def multichannel(saved,changes=()):
    """Rank by channel-balanced interleave, preserving independent visual-only leads.
    This is an experimental navigation order, not an entertainment score.
    """
    queues=channels(saved,changes);out=[];seen=[]
    for i in range(max(map(len,queues.values()),default=0)):
        for k,rows in queues.items():
            if i>=len(rows):continue
            r=rows[i];t=r['peak']
            if any(abs(t-x)<24 for x in seen):continue
            out.append(r|dict(channel=k));seen.append(t)
    return out

def ordered_blocks(m,leads):
    """High-priority cores first, then all others chronological. No missing core."""
    all_blocks={b['id']:b for b in m['blocks']};by_core={b['core'][0]//45:b['id'] for b in m['blocks']}
    order=[];seen=set()
    for l in leads:
        k=by_core.get(int(l['peak']//45))
        if k is not None and k not in seen:order.append(k);seen.add(k)
    order.extend(k for k in all_blocks if k not in seen)
    return order

def priority_batches(m,order,max_blocks=8,max_bytes=48000):
    v43.assert_identity(m,'package_id');blocks={b['id']:b for b in m['blocks']}
    if len(order)!=len(blocks) or set(order)!=set(blocks):raise ValueError('incomplete review order')
    result=[];current=[]
    for k in order:
        b=blocks[k]
        if current and (len(current)>=max_blocks or len(cr.canonical(v43.packet(m,current+[b])))>max_bytes):
            result.append(v43.packet(m,current));current=[]
        current.append(b)
        if len(cr.canonical(v43.packet(m,current)))>max_bytes:raise ValueError('block too large')
    if current:result.append(v43.packet(m,current))
    return result

def packet_images(packet,source,dest):
    """Make reference-labelled contact sheets from actual source tiles; no new imagery."""
    from PIL import Image, ImageDraw
    if not packet['frames'] or source is None:return []
    dest.mkdir(parents=True,exist_ok=True);written=[];frames=packet['frames']
    with zipfile.ZipFile(source) as z:
        story=json.loads(z.read('storyboards.json'));counts={s['file']:len(s['timestamps']) for s in story['sheets']};cache={}
        for n in range(0,len(frames),24):
            group=frames[n:n+24];w,h=240,145;cols=min(4,len(group));rows=math.ceil(len(group)/cols)
            page=Image.new('RGB',(cols*w,rows*(h+20)),(20,20,20));draw=ImageDraw.Draw(page)
            for j,(ref,t,name,i) in enumerate(group):
                if name not in cache:
                    with Image.open(io.BytesIO(z.read(name))) as im:cache[name]=im.convert('RGB')
                im=cache[name];sc=min(4,counts[name]);sr=math.ceil(counts[name]/sc);tw,th=im.width//sc,im.height//sr-20
                x,y=i%sc*tw,i//sc*(th+20);tile=im.crop((x,y,x+tw,y+th));tile.thumbnail((w,h),Image.Resampling.LANCZOS)
                px,py=j%cols*w,j//cols*(h+20);page.paste(tile,(px+(w-tile.width)//2,py+(h-tile.height)//2));draw.text((px+3,py+h+3),f'frame {ref} | ~{int(t)//3600}:{int(t)//60%60:02}:{int(t)%60:02}',fill='white')
            p=dest/f'frames_{n//24+1:02}.jpg';page.save(p,quality=86);written.append(p.name)
    return written

def prepare(source,output,expected=None,*,images=True,ranking='dual',schedule=None):
    output=Path(output)
    if output.exists() and any(output.iterdir()):raise ValueError('prepared directory already contains evidence; choose a new output directory')
    output.mkdir(parents=True,exist_ok=True)
    saved,story,paths,diag,meta=load_bundle(source,output/'sources',expected)
    if saved is None:
        result=dict(video_id=meta['video_id'],status='no_usable_evidence',diagnostics=diag,approved_clips=0,review_complete=False)
        cr.write(output/'status.json',result);return result
    m=v44.fresh_manifest(saved,story);audit=v44.evidence_audit(saved,story)
    changes=focus.storyboard_deltas(paths['visuals'],saved) if story else []
    methods={'primary':focus.rank(saved,changes),'dual':v44.dual_rank(saved,changes=changes),'multichannel':multichannel(saved,changes)}
    leads=methods[ranking]
    # If captions were absent, independently derived visual/audience leads still appear.
    if not leads:leads=methods['multichannel']
    order=ordered_blocks(m,leads)
    if schedule is None:
        packets=priority_batches(m,order)
    else:
        packets,measurement=schedule(m,order,priority_batches)
        if measurement:
            cr.write(output/'discovery_schedule.json',measurement)
    cr.write(output/'manifest.json',m);cr.write(output/'evidence_audit.json',audit);cr.write(output/'discovery_methods.json',methods)
    (output/'EDITORIAL_PROMPT.txt').write_text(v43.PROMPT+'\n'+PROMPT,encoding='utf-8')
    q=output/'queue';q.mkdir(exist_ok=True);index=[]
    for i,packet in enumerate(packets):
        sub=q/f'batch_{i+1:03}';sub.mkdir(exist_ok=True)
        p=sub/'evidence.json';cr.write(p,packet)
        assets=packet_images(packet,paths.get('visuals'),sub) if images and story else []
        index.append(dict(batch_id=packet['batch_id'],directory=sub.relative_to(output).as_posix(),blocks=[b['id'] for b in packet['blocks']],images=assets))
    cr.write(output/'queue_index.json',index)
    result=dict(video_id=saved['id'],status='ready_for_editorial_review',package_id=m['package_id'],blocks=len(order),batches=len(index),
                coverage_seconds=m['core_coverage_seconds'],reviewed_seconds=0,review_complete=False,approved_clips=0,
                evidence_only=True,ranking=ranking,leads={k:len(v) for k,v in methods.items()},source_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest())
    cr.write(output/'status.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('bundle');p.add_argument('output');p.add_argument('--expected');p.add_argument('--ranking',choices=('primary','dual','multichannel'),default='dual');p.add_argument('--no-images',action='store_true');a=p.parse_args();print(json.dumps(prepare(a.bundle,a.output,a.expected,images=not a.no_images,ranking=a.ranking),indent=2))
