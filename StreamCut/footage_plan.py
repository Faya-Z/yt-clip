"""Turn validated file-review decisions into anonymous, bounded media requests."""
import argparse
from pathlib import Path
import zipfile
import json
import chatgpt_research as cr
import compact_review
import evaluate_review


def verify(folder):
    folder=Path(folder)
    m=cr.read(folder/'manifest.json')
    with zipfile.ZipFile(folder/'Focus.zip') as z:
        batch=json.loads(z.read('batch.json'))
        focus=json.loads(z.read('focus.json'))
    if focus!=cr.read(folder/'focus.json') or focus['package_id']!=m['package_id']:
        raise ValueError('different focus package')
    selected={f['window_id'] for f in focus['focus']}
    if batch!=compact_review.compact(m,[w for w in m['windows'] if w['window_id'] in selected]):
        raise ValueError('altered or incomplete evidence')
    v=cr.validate_batch(m,cr.read(folder/'response.json'),batch)
    if set(v['decisions'])!=selected:
        raise ValueError('incomplete review')
    return m,v


def build(m,review,alt=None,edits=None,language='en'):
    if review['video_id']!=m['video_id'] or review['package_id']!=m['package_id']:
        raise ValueError('wrong review')
    if alt and (alt['id']!=m['video_id'] or alt['duration']!=m['duration']):
        raise ValueError('different subtitle timeline')
    by_key={r['window_id']:r for r in (edits or [])}
    if len(by_key)!=len(edits or []) or set(by_key)-{c['window_id'] for c in review['clips']}:
        raise ValueError('ambiguous edits')
    items=[]
    for i,c in enumerate(review['clips']):
        row=by_key.get(c['window_id'])
        if row:
            if (not row['reason'].strip() or not c['download_start']<=row['start']<row['end']<=c['download_end']
                 or row['start']>=c['end'] or row['end']<=c['start']):
                raise ValueError('unsupported boundary edit')
            a,h,p,b=(row[k] for k in ('start','hook','payoff','end'))
        else:
            a,h,p,b=c['start'],c['hook_evidence']['start'],c['payoff_evidence']['start'],c['end']
        if not 0<=a<=h<=p<=b<=m['duration'] or h-a>3 or not 8<=b-a<=90:
            raise ValueError('invalid cut or late hook')
        item=dict(clip_id=f'c{i:03}',start=a,hook=h,payoff=p,end=b)
        if alt:
            item['speech']=[[x,y] for x,y,w,*_ in alt['words'] if w.strip()!='>>' and
                            a-5<=x<y<=min(b+6,m['duration'])]
        items.append(item)
    return dict(schema=1,video_id=m['video_id'],duration=m['duration'],language=language,items=items)


def run(folder,output,alt=None,language='en'):
    folder=Path(folder)
    m,review=verify(folder)
    edits=folder/'boundary_edits.json'
    plan=build(m,review,cr.read(alt) if alt else None,cr.read(edits) if edits.exists() else None,language)
    cr.write(folder/'validated.json',review)
    ratings=evaluate_review.rating_sheet(review)
    for r,t in zip(ratings['ratings'],plan['items']):
        r.update(start=t['start'],end=t['end'])
    ratings.update(package_id=m['package_id'],plan_sha256=cr.digest(plan))
    cr.write(folder/'Ratings.json',ratings)
    # Replace an old plan with an explicit empty plan when every lead is rejected.
    # The collector rejects zero-item plans rather than reusing a stale download.
    cr.write(output,plan)
    if not plan['items']:
        print('No proposals. Empty plan saved; no media request possible.')
    return plan

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder')
    p.add_argument('output')
    p.add_argument('--alternative-words')
    p.add_argument('--language',default='en')
    a=p.parse_args()
    run(a.folder,a.output,a.alternative_words,a.language)
