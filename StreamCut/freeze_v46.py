"""Freeze a blind editorial pass before any user ratings are incorporated.
Validate complete/partial review scope, explicit priority order and exact media plan.
No automatic approvals or network operations.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, zipfile
from pathlib import Path
import chatgpt_research as cr, research_v43 as v43, research_v44 as v44


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def read_pairs(folder,review,m):
    index=cr.read(folder/'queue_index.json');pairs=[];seen=set();directories=set();blocks={b['id']:b for b in m['blocks']}
    for row in index:
        directory=row['directory'].replace('\\','/')
        if directory in directories:raise ValueError('duplicate queue directory')
        directories.add(directory)
        if not re.fullmatch(r'queue/batch_\d{3,4}',directory.replace('\\','/')):raise ValueError('invalid queue directory')
        batch=cr.read(folder/directory/'evidence.json')
        v43.assert_identity(batch,'batch_id')
        if any(k not in blocks for k in row['blocks']) or len(set(row['blocks']))!=len(row['blocks']) or batch!=v43.packet(m,[blocks[k] for k in row['blocks']]):raise ValueError('packet does not match source manifest')
        if batch['batch_id']!=row['batch_id'] or [b['id'] for b in batch['blocks']]!=row['blocks'] or seen.intersection(row['blocks']):raise ValueError('queue index mismatch')
        seen.update(row['blocks'])
        path=review/(Path(directory).name+'.json')
        if path.is_file():pairs.append((batch,cr.read(path)))
    return pairs,seen


def freeze(folder,review,order,output,*,max_seconds=480,max_jobs=6):
    """`order` is a list of ledger-event indices in editorial preference order.
    Every deferred event remains in the ledger; explicit exclusion reasons required.
    Review responses may be partial but unreviewed blocks remain clearly unreviewed.
    """
    m=cr.read(folder/'manifest.json');v43.assert_identity(m,'package_id');status=cr.read(folder/'status.json')
    if status.get('package_id')!=m['package_id'] or status.get('video_id')!=m['video_id']:raise ValueError('wrong prepared package')
    pairs,seen=read_pairs(folder,review,m)
    if seen!={b['id'] for b in m['blocks']}:raise ValueError('incomplete queue index')
    ledger=v43.ledger(m,pairs);events=ledger['events'];ordered=order['ordered_event_indices'];excluded=order['excluded']
    if not isinstance(ordered,list) or any(type(i) is not int for i in ordered) or len(set(ordered))!=len(ordered):raise ValueError('invalid editorial order')
    if not isinstance(excluded,list) or any(not isinstance(x,dict) or type(x.get('event_index')) is not int or not isinstance(x.get('reason'),str) or len(x['reason'].strip())<5 for x in excluded):raise ValueError('invalid exclusion reasons')
    omissions=[x['event_index'] for x in excluded]
    if len(set(omissions))!=len(omissions) or set(ordered)&set(omissions) or set(ordered+omissions)!=set(range(len(events))):raise ValueError('every hypothesis needs an explicit disposition')
    hypotheses=[]
    for j,i in enumerate(ordered,1):
        e=events[i]
        hypotheses.append(dict(id=f'c{j:03}',start=e['start'],end=e['end'],event_time=e['event_time'],premise=e['premise'],payoff_to_check=e['payoff_to_check'],uncertainty='Editorial hypothesis: confirm actual event, hook and complete reaction in returned media.',verified=False,evidence=e['evidence']))
    record=dict(schema=1,video_id=m['video_id'],package_id=m['package_id'],method='Frozen first-pass ordered hypotheses from explicitly scoped editorial responses, before user feedback.',events=hypotheses)
    record['record_id']=cr.digest(record);plan,decision=v44.ranked_plan(m,record,max_seconds,max_jobs)
    meta=dict(schema=1,video_id=m['video_id'],package_id=m['package_id'],source_bundle_sha256=status['source_sha256'],queue_sha256=sha(folder/'queue_index.json'),ledger_id=ledger['ledger_id'],record_id=record['record_id'],plan_sha256=cr.digest(plan),reviewed_blocks=ledger['reviewed_blocks'],total_blocks=ledger['total_blocks'],reviewed_core_seconds=ledger['reviewed_core_seconds'],review_complete=ledger['review_complete'],hypotheses=len(hypotheses),excluded=excluded,media_request=decision,verified_clips=0,user_feedback_included=False)
    meta['freeze_id']=cr.digest(meta)
    if output.exists() and any(output.iterdir()):raise ValueError('frozen result already exists; use a new directory')
    output.mkdir(exist_ok=True,parents=True)
    for name,obj in [('ledger.json',ledger),('hypotheses.json',record),('order.json',order),('freeze.json',meta),('Footage_Plan_'+m['video_id']+'_V46.json',plan)]:cr.write(output/name,obj)
    return meta


def summary(m,ledger,ratings=None,media=None):
    """Quality accounting: missing evidence, review coverage and ratings are separate.
    `ratings` are explicit user event ratings only; a group comment must stay group-level.
    """
    v43.assert_identity(m,'package_id');v43.assert_identity(ledger,'ledger_id')
    if ledger['package_id']!=m['package_id']:raise ValueError('wrong ledger')
    counts=ledger['counts'];known=ratings or {};allowed={'very good','good','alright','bad','unrated'}
    if any(not re.fullmatch(r'c\d{3,4}',k) or v not in allowed for k,v in known.items()):raise ValueError('invalid explicit event rating')
    rated=[v for v in known.values() if v!='unrated'];strong=sum(v in ('good','very good') for v in rated)
    if rated:state='user_rated_sample'
    elif ledger['events']:state='promising_hypotheses_need_media'
    elif not ledger['review_complete']:state='partially_reviewed'
    elif counts.get('insufficient_evidence',0):state='no_leads_found_some_evidence_insufficient'
    else:state='no_leads_found_in_reviewed_evidence'
    return dict(state=state,duration=m['duration'],reviewed_core_seconds=ledger['reviewed_core_seconds'],reviewed_fraction=round(ledger['reviewed_core_seconds']/m['duration'],4),counts=counts,media_status=(media or {}).get('status','not_reviewed'),event_ratings=known,rated=len(rated),good_or_very_good=strong,conditional=sum(x=='alright' for x in rated),bad=sum(x=='bad' for x in rated),strong_fraction=round(strong/len(rated),4) if rated else None,whole_stream_entertainment_score=None,note='Rates a selected sample; unreviewed time is unknown. No fixed output count and no automatic rejection based on missing chat, captions or heatmap.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('prepared',type=Path);p.add_argument('responses',type=Path);p.add_argument('order',type=Path);p.add_argument('output',type=Path);p.add_argument('--max-seconds',type=int,default=480);a=p.parse_args();print(json.dumps(freeze(a.prepared,a.responses,cr.read(a.order),a.output,max_seconds=a.max_seconds),indent=2))
