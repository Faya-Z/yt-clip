"""Partial-label evaluation of proposed clips. Unrated footage is never a negative."""
import argparse,json
from pathlib import Path
import benchmark_research as br

def overlap(a,b):
    inter=max(0,min(a['end'],b['end'])-max(a['start'],b['start']))
    union=max(a['end'],b['end'])-min(a['start'],b['start'])
    return inter/union if union>0 else 0

def evaluate(review,labels):
    positives=[r for r in labels if r['positive']]; negatives=[r for r in labels if not r['positive']]
    matched=set(); rows=[]
    for c in review['clips']:
        hits=sorted(((overlap(c,r),i,r) for i,r in enumerate(labels)),key=lambda x:-x[0]);best=hits[0] if hits else (0,None,None)
        score,i,r=best
        status='unrated'
        if score>=.3:
            status='matches_known_accepted' if r['positive'] else 'matches_known_rejected';matched.add(i)
        rows.append(dict(start=c['start'],end=c['end'],event=c['event'],status=status,matched_label=r['name'] if status!='unrated' else None,iou=round(score,3)))
    return dict(video_id=review['video_id'],method='partial retrospective interval overlap, not blind or precision',known_accepted=len(positives),known_rejected=len(negatives),known_accepted_located=sum(labels[i]['positive'] for i in matched),known_rejected_located=sum(not labels[i]['positive'] for i in matched),unrated_proposals=sum(r['status']=='unrated' for r in rows),proposals=rows)

def rating_sheet(review):
    return dict(video_id=review['video_id'],instructions='Watch actual footage before rating. Rate strong / acceptable / caption-dependent / reject / unreviewed. Note exact corrected start/end in seconds if needed. Unknown is not reject. Do not include this file in AI review inputs.',ratings=[dict(id=i,start=c['start'],end=c['end'],event=c['event'],tiktok_captions=c['tiktok_captions'],rating='unreviewed',hook_ok=None,payoff_ok=None,corrected_start=None,corrected_end=None,preferred_caption=None,notes='') for i,c in enumerate(review['clips'])])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('review');p.add_argument('feedback');p.add_argument('--output',required=True);a=p.parse_args();r=json.loads(Path(a.review).read_text(encoding='utf-8'));Path(a.output).write_text(json.dumps(evaluate(r,br.labels(a.feedback)),indent=2,ensure_ascii=False),encoding='utf-8')
