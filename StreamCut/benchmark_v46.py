"""Retrospective navigation benchmark. No holdout labels, no automatic quality claims."""
import json
from pathlib import Path
import auto_research as ar, benchmark_research as old, benchmark_v43 as bench, focus_review as focus, research_v44 as v44, research_v46 as v46
ROOT=Path(__file__).resolve().parent

def run():
    specs=[];data=ROOT/'research_data'
    for f in sorted(data.glob('StreamCut_Signals_*.zip')):
        s=ar.load(f);specs.append((f,None,old.labels(data/f'StreamCut_feedback_{s["id"]}.json'),'known user ratings, positive includes conditional'))
    f=ROOT/'research_v4/sources/StreamCut_Signals_MAkZ9PbEpWI.zip';s=ar.load(f);specs.append((f,None,old.labels(data/f'StreamCut_feedback_{s["id"]}.json'),'same China stream with refreshed captions; not independent'))
    d=ROOT/'research_v44';ratings=json.loads((ROOT.parent/'research_v45/Shenzhen_V45_edits.json').read_text())['user_candidate_ratings'];h=json.loads((d/'blind_media_hypotheses.json').read_text())
    rows=[dict(name=e['id'],start=e['start'],end=e['end'],positive=ratings[e['id']] in ('good','very good'),rating=ratings[e['id']]) for e in h['events'] if e['id'] in ratings]
    # Alright is conditional; report it separately, never call it a rejection.
    rows=[r for r in rows if r['positive']]
    specs.append((d/'sources/StreamCut_Signals_iqaqNA77Vj0.zip',d/'sources/StreamCut_Visuals_iqaqNA77Vj0.zip',rows,'five good/very good; alright excluded, not negative'))
    out=[]
    for f,visual,labels,note in specs:
        s=ar.load(f);changes=focus.storyboard_deltas(visual,s) if visual else []
        methods={'primary':focus.rank(s,changes),'dual':v44.dual_rank(s,changes=changes),'multichannel':v46.multichannel(s,changes)}
        methods={k:[r|dict(start=max(0,r['peak']-45),end=min(s['duration'],r['peak']+45)) for r in rows] for k,rows in methods.items()}
        result={str(b):{k:bench.measures(v,labels,b) for k,v in methods.items()} for b in (900,1800,3600)}
        out.append(dict(video_id=s['id'],source=str(f.relative_to(ROOT)),note=note,positive=sum(r['positive'] for r in labels),budgets=result))
    return dict(method='Retrospective 90s navigation interval coverage, not candidate precision. Earlier labels include conditional; Shenzhen strict positive. Unlabelled time unknown. No new holdout used.',sources=out)
if __name__=='__main__':
    r=run();target=ROOT/'research_v46';target.mkdir(exist_ok=True);(target/'development_benchmark.json').write_text(json.dumps(r,indent=2))
    for s in r['sources']:
        print(s['video_id'],s['positive'],s['note'])
        for b,rows in s['budgets'].items():print(b,[(k,len(v['midpoint']),len(v['coverage80']),len(v['full'])) for k,v in rows.items()])
