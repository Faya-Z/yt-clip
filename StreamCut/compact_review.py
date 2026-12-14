"""Compact, lossless transcript batches and boundary-review packets (research only)."""
from __future__ import annotations
import argparse, bisect, math
from pathlib import Path
import auto_research as ar
import chatgpt_research as cr

PROMPT = cr.PROMPT + '''\nCompact input: each row in `lines` is [id,start,end,text]. Each window has `line_ids`; resolve them against that shared table. An empty line_ids array means speech evidence is missing: return needs_visual unless supplied media shows otherwise. A missing heatmap is not negative evidence. For each promising clip use five varied TikTok captions: one absurd comparison, one casual reaction, one provocative curiosity hook, one playful exaggeration and one event-specific joke; rank the best first, not by style order. Avoid five rewrites of the same premise, unsupported dangerous/romantic claims, and giving away every reveal. Review timings at the neighbouring sentences before finalizing, especially when the last reaction may extend beyond the window.'''

def complete_manifest(saved):
    data=cr.package(saved)
    present={w['start'] for w in data['windows']}
    # Include silent windows rather than incorrectly declaring full temporal coverage.
    for start in range(0,math.ceil(saved['duration']),45):
        if start not in present:
            data['windows'].append(dict(window_id=f'w{len(data["windows"]):04d}',start=start,end=min(start+90,saved['duration']),chat_score=None,replay_score=None,lines=[]))
    data['package_id']=cr.digest({k:v for k,v in data.items() if k!='package_id'})
    return data

def compact(data, windows):
    unique={}
    entries=[]
    for w in windows:
        ids=[]
        for line in w['lines']:
            row=[line[k] for k in ('id','start','end','text')]
            if row[0] in unique and unique[row[0]]!=row: raise ValueError('inconsistent shared line')
            unique[row[0]]=row; ids.append(row[0])
        entries.append({k:v for k,v in w.items() if k!='lines'}|{'line_ids':ids})
    return {k:v for k,v in data.items() if k!='windows'}|{'format':'shared_line_table_v1','windows':entries,'lines':[unique[k] for k in sorted(unique)]}

def expand(batch):
    lines={r[0]:dict(zip(('id','start','end','text'),r)) for r in batch['lines']}
    return [ {k:v for k,v in w.items() if k!='line_ids'}|{'lines':[lines[i] for i in w['line_ids']]} for w in batch['windows']]

def prepare(saved,folder,max_bytes=45000,max_windows=16):
    if max_bytes<2000 or max_windows<1: raise ValueError('invalid batch limits')
    data=complete_manifest(saved); folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    for old in folder.glob('batch_*.json'):
        if old.stem.removeprefix('batch_').isdigit(): old.unlink()
    cr.write(folder/'manifest.json',data);(folder/'PROMPT.txt').write_text(PROMPT,encoding='utf-8')
    # Re-use neighboring lines within batches, but retain ranking order between batches.
    pending=list(data['windows']); groups=[]
    while pending:
        seed=pending.pop(0); group=[seed]
        # Take adjacent windows near high-priority seed, then next ranked group.
        near=sorted(pending,key=lambda w:(abs(w['start']-seed['start'])>180,abs(w['start']-seed['start']) if abs(w['start']-seed['start'])<=180 else 0))
        for w in near:
            if len(group)>=max_windows: break
            if len(cr.canonical(compact(data,group+[w])))<=max_bytes:
                group.append(w);pending.remove(w)
        groups.append(group)
    stats=[]
    for i,group in enumerate(groups,1):
        b=compact(data,group); assert expand(b)==group
        raw=cr.canonical(b); (folder/f'batch_{i:03}.json').write_bytes(raw)
        old=cr.canonical({k:v for k,v in data.items() if k!='windows'}|{'windows':group})
        stats.append(dict(windows=len(group),compact_bytes=len(raw),original_bytes=len(old),oversize=len(raw)>max_bytes))
    summary=dict(video_id=data['video_id'],windows=len(data['windows']),silent_windows=sum(not w['lines'] for w in data['windows']),batches=len(groups),compact_bytes=sum(s['compact_bytes'] for s in stats),original_bytes=sum(s['original_bytes'] for s in stats),max_batch_bytes=max(s['compact_bytes'] for s in stats),oversize_batches=sum(s['oversize'] for s in stats))
    cr.write(folder/'stats.json',summary);return summary

def boundary_packet(saved,review,pad=25):
    if review['video_id']!=saved['id']: raise ValueError('wrong source')
    if not math.isfinite(pad) or not 0<=pad<=120: raise ValueError('invalid context padding')
    lines,frag=ar.lines_for(saved['words']); ts=[l['start'] for l in lines];items=[]
    for i,c in enumerate(review['clips']):
        a,b=float(c['start']),float(c['end'])
        if not 0<=a<b<=saved['duration']: raise ValueError('invalid original clip')
        lo,hi=max(0,a-pad),min(saved['duration'],b+pad)
        context=[l for l in lines[max(0,bisect.bisect_left(ts,lo)-1):bisect.bisect_right(ts,hi)] if l['end']>=lo]
        items.append(dict(clip_id=f'c{i:03}',start=a,end=b,context_start=lo,context_end=hi,event=c['event'],captions=c['tiktok_captions'],lines=context,visual_status='unverified'))
    return dict(schema=1,video_id=saved['id'],duration=saved['duration'],fragmented_captions=frag,items=items,instructions='Propose start/end line IDs using preceding context and final reactions. A real hook must be audible in the first 3 seconds or explicitly needs visual verification. Do not invent action. Keep original if no grounded improvement. All changes require media review. Return clip_id, start_line, hook_line, payoff_line, end_line, visual_hook, reason.')

def validate_boundary(packet,proposal):
    c=next((c for c in packet['items'] if c['clip_id']==proposal.get('clip_id')),None)
    if c is None: raise ValueError('unknown clip')
    lines={l['id']:l for l in c['lines']};ids=[proposal.get(k) for k in ('start_line','hook_line','payoff_line','end_line')]
    if any(type(x)!=int or x not in lines for x in ids) or ids!=sorted(ids):raise ValueError('invalid anchors')
    s,h,p,e=(lines[x] for x in ids); a,b=s['start'],e['end']; visual=proposal.get('visual_hook')
    if type(visual)!=bool or not isinstance(proposal.get('reason'),str) or not proposal['reason'].strip():raise ValueError('missing reason or visual flag')
    if not c['context_start']<=a<b<=c['context_end'] or not 8<=b-a<=90 or (not visual and h['start']-a>3): raise ValueError('invalid revised boundaries')
    if min(b,c['end'])-max(a,c['start'])<min(b-a,c['end']-c['start'])*.5: raise ValueError('revision changes event rather than trimming it')
    return dict(clip_id=c['clip_id'],start=a,end=b,start_delta=round(a-c['start'],3),end_delta=round(b-c['end'],3),download_start=max(0,a-15),download_end=min(packet['duration'],b+15),reason=proposal['reason'],status='needs_media_review',verified=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='mode',required=True)
    q=sub.add_parser('prepare');q.add_argument('source');q.add_argument('folder')
    q=sub.add_parser('boundaries');q.add_argument('source');q.add_argument('review');q.add_argument('output')
    a=p.parse_args(); saved=ar.load(a.source)
    if a.mode=='prepare': print(prepare(saved,a.folder))
    else: cr.write(a.output,boundary_packet(saved,cr.read(a.review)))
if __name__=='__main__':main()
