"""Measure discovery coverage on known rated clips; not precision/recall of final clips.
Unlabelled time is unknown, not a negative. Development streams are not holdouts.
"""
import argparse,json
from pathlib import Path
import auto_research,candidate_plan

def labels(path):
    d=json.loads(Path(path).read_text(encoding='utf-8')); rows=[]
    for r in d.get('labels',[]):
        if r['rating']=='unrated': continue
        rows.append(dict(name=r['title'],start=r['start'],end=r['end'],positive=r['rating']!='reject'))
    for r in d.get('ratings',[]):
        # Only the original watched interval is confirmed, not proposed edits.
        rows.append(dict(name=r['event'],start=r['original_start'],end=r['original_end'],positive=r['user_rating'] not in ('bad','reject')))
    # First five rejected leads are points, not exact verified rejected clips.
    return rows

def union(rows):
    out=[]
    for a,b in sorted((r['start'],r['end']) for r in rows):
        if out and a<=out[-1][1]: out[-1][1]=max(out[-1][1],b)
        else: out.append([a,b])
    return out

def measure(rows,ratings,budget):
    picked=[]
    for row in rows:
        u=union(picked+[row]); size=sum(b-a for a,b in u)
        if size<=budget: picked.append(row)
    u=union(picked); hits=[]; misses=[]; negatives=[]
    for r in ratings:
        midpoint=(r['start']+r['end'])/2
        hit=any(a<=midpoint<=b for a,b in u)
        if r['positive']: (hits if hit else misses).append(r['name'])
        elif hit: negatives.append(r['name'])
    return dict(seconds=sum(b-a for a,b in u),windows=len(picked),positive_hits=hits,positive_misses=misses,negative_hits=negatives)

def compare(source,feedback):
    saved=auto_research.load(source); rated=labels(feedback); old=candidate_plan.plan(saved,100000)['selected']; new,frag=auto_research.discovery(saved); hybrid,_=auto_research.hybrid(saved)
    return dict(video_id=saved['id'],duration=saved['duration'],fragmented=frag,known_positives=sum(r['positive'] for r in rated),known_negatives=sum(not r['positive'] for r in rated),budgets={str(b):{'original':measure(old,rated,b),'new':measure(new,rated,b),'hybrid':measure(hybrid,rated,b)} for b in (900,1800,3600)})

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('signals');p.add_argument('feedback'); args=p.parse_args();print(json.dumps(compare(args.signals,args.feedback),indent=2))
