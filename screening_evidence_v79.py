"""Give large-batch screening the same real cues as small-job assessment.

Reuses the original discovery contact sheets and independently timed captions.
No additional cloud call, source download or new discovery pass. Store exact
prepared input for interrupted-request recovery; do not mutate source evidence.
"""
from pathlib import Path
from bisect import bisect_left, bisect_right
import hashlib,json
import cloud_editor as cloud
import pipeline as p
import ranking_visual_v78 as visual

INSTRUCTIONS = """
When the packet contains timed_context and ranking_frame_refs, use them to
compare candidates with actual source evidence, not just their earlier model
summaries. Caption tracks are independent and may be wrong; still frames do
not establish motion. Consult only reference-labelled tiles assigned to the
candidate. Look for a concrete event/payoff, not just novelty, a loud reaction
or an interesting scene. Keep a compelling visual hypothesis even if speech is
missing. Defer a weak interaction even when the earlier summary sounds funny.
Do not infer a dialogue line or outcome merely from a nearby frame or caption.
Keep all required decision IDs and the existing JSON format.
"""


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def content(directory,source_root,m,ledger,parts):
    if source_root is None:return parts
    job=Path(source_root)/'discovery'
    if not (job/'job.json').is_file():return parts
    doc=json.loads(parts[0]['text']);ids=doc['expected_ids']
    if len(ids)>20 or [r['id'] for r in doc['candidates']]!=ids:raise ValueError('Invalid screening evidence scope')
    # Bind cache to the entire original packet, including previous outcomes.
    identity=dict(schema=1,package_id=m['package_id'],ledger_id=ledger['ledger_id'],base_sha256=digest(parts),ids=ids)
    path=Path(directory)/'screening_evidence_v79'/(digest(identity)+'.json')
    if path.is_file():
        saved=p.load(path);out=saved.get('parts')
        if any(saved.get(k)!=v for k,v in identity.items()) or not isinstance(out,list) or digest(out)!=saved.get('parts_sha256'):
            raise ValueError('Saved screening evidence differs')
        return out
    # Use only verified, pre-existing discovery evidence. Validate its identity.
    state,source,packets=p.job_scope(job)
    if source['package_id']!=m['package_id']:raise ValueError('Screening evidence identity mismatch')
    subset={'events':[ledger['events'][i] for i in ids]}
    refs,by_local=visual.select(m,subset)
    tracks={k:sorted(t['lines'],key=lambda r:(r['start'],r['id'])) for k,t in m.get('tracks',{}).items()}
    starts={k:[r['start'] for r in rows] for k,rows in tracks.items()}
    for j,row in enumerate(doc['candidates']):
        event=ledger['events'][row['id']];a,b,t=event['start'],event['end'],event['event_time'];context={}
        for k,rows in tracks.items():
            lo=bisect_left(starts[k],a-5);hi=bisect_right(starts[k],b+5)
            near=sorted(rows[lo:hi],key=lambda r:(abs((r['start']+r['end'])/2-t),r['id']))[:5]
            if near:context[k]=[[r['id'],round(r['start'],2),round(r['end'],2),r['text'][:200]] for r in sorted(near,key=lambda r:(r['start'],r['id']))]
        row['timed_context']=context
        row['ranking_frame_refs']=by_local[j]
        row['cited_frame_times']=[[i,round(m['frames'][i][0],2)] for i in by_local[j]]
    text=json.dumps(doc,ensure_ascii=False,separators=(',',':'))
    # Keep existing input limits. No new request or partial candidate drop.
    if len(text.encode('utf-8'))>visual.MAX_TEXT:return parts
    out=[dict(type='input_text',text=text),*visual.render_tiles(job,m,packets,state,refs)]
    if len(out)-1>visual.MAX_IMAGES or len(json.dumps(out,ensure_ascii=False).encode('utf-8'))>visual.MAX_PAYLOAD:return parts
    cloud.atomic_json(path,dict(**identity,parts=out,parts_sha256=digest(out)))
    return out
