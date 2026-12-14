"""Compact, request-bounded discovery over immutable V6.7 evidence.
No source transcript or storyboard frame is omitted. Each original batch is
independently validated and saved. Grouping is an experimental transport change,
not a new editorial ground truth. All state stays local to the job.
"""
from __future__ import annotations
import json
from pathlib import Path
import pipeline as p
import cloud_editor as cloud

MAX_GROUP = 3
MAX_TEXT = 85_000  # UTF-8 bytes, not tokens
MAX_IMAGES = 12
PROMPT = p.INSTRUCTIONS + """
The evidence object can cover up to three original batches, ordered by review priority, not chronology. Times are absolute seconds. All original block IDs and eligible line/frame IDs remain listed. Tracks contain [id,start,end,text] rows, frames contain [id,absolute_seconds] rows; the matching contact sheets retain the frame IDs. Repeated contact-sheet frames are the same evidence, not additional events. Heat and chat, if present, are audience hints only.
Be highly selective: a routine demonstration, loud reaction, standard question, travel or friendly interaction is NOT by itself a compelling clip. Require a concrete surprising action, reversal, punchline, unusual competitive outcome or genuinely moving payoff that stands on its own. High priority means unusually strong potential, not merely unusual scenery. Do not nominate a new event just because a block is present; reject routine blocks, and use insufficient_evidence if a specific payoff cannot reasonably be inferred. A single event belongs to one block; adjacent blocks do not each need a candidate. No target clip count. Retain every block decision, even rejects. Return the exact decisions array format described above.
"""


def compact(packet):
    # All semantic rows, time bounds and allowed refs survive. Remove provenance
    # hashes other than batch identity, repeated source filenames, prior-review
    # metadata and redundant booleans. Original evidence stays unchanged on disk.
    return dict(schema=packet['schema'],video_id=packet['video_id'],batch_id=packet['batch_id'],duration=packet['duration'],
        blocks=[{k:b[k] for k in ('id','core','context','line_ids','frame_ids','heat','chat') if k in b and (k not in ('heat','chat') or b[k])} for b in packet['blocks']],
        tracks=packet['tracks'],frames=[r[:2] for r in packet['frames']],
        audience_available=packet['audience_available'],replay_available=packet['replay_available'])


def merged(m,group):
    return p.v43.packet(m,[b for _,packet in group for b in packet['blocks']])


def encoded(packet):
    return json.dumps(compact(packet),ensure_ascii=False,separators=(',',':'))


def groups(m,packets):
    current=[]
    for pair in packets:
        trial=current+[pair]
        if current and (len(trial)>MAX_GROUP or sum(len(row['images']) for row,_ in trial)>MAX_IMAGES or len(encoded(merged(m,trial)).encode())>MAX_TEXT):
            yield current
            current=[]
        current.append(pair)
    if current:yield current


def content_for(job,state,m,group):
    packet=merged(m,group)
    parts=[dict(type='input_text',text=encoded(packet))]
    seen=set()
    for row,original in group:
        for image in p.content_for(job,row,original,state)[1:]:
            # Exact duplicate contact sheets only. Never downsample or discard
            # distinct images just to fit an arbitrary budget.
            key=image['image_url']
            if key not in seen:parts.append(image);seen.add(key)
    if len(json.dumps(parts).encode())>p.MAX_PACKET:raise ValueError('Oversized grouped evidence request')
    return packet,parts


def commit(job,m,group,packet,raw,model):
    r=p.decode_discovery(raw,m,packet)
    if (not isinstance(r,dict) or r.get('schema')!=p.v43.SCHEMA or r.get('video_id')!=m['video_id'] or r.get('batch_id')!=packet['batch_id'] or not isinstance(r.get('decisions'),list)):
        raise ValueError('wrong response identity')
    owners={b['id']:q['batch_id'] for _,q in group for b in q['blocks']}
    by_batch={q['batch_id']:[] for _,q in group}
    for d in r['decisions']:
        if not isinstance(d,dict) or not isinstance(d.get('block_id'),str) or d['block_id'] not in owners:raise ValueError('invalid block decision')
        by_batch[owners[d['block_id']]].append(d)
    errors=[]
    for row,q in group:
        response=dict(schema=p.v43.SCHEMA,video_id=m['video_id'],batch_id=q['batch_id'],decisions=by_batch[q['batch_id']])
        try:
            p.v43.validate(m,q,response)
        except (ValueError,TypeError,KeyError) as exc:
            errors.append(exc);continue
        dest=Path(job)/'responses'/(q['batch_id']+'.json')
        if dest.exists():
            # Interrupted multi-file commit. Never replace earlier judgement.
            if p.load(dest)['response']!=response:errors.append(ValueError('Saved identity differs'))
        else:
            p.accept(job,m,q,response,model,'ChatGPT plan')
            print(f'Committed validated batch {row["directory"]}',flush=True)
    if errors:raise errors[0]


def review(job,session,model,max_requests,*,request):
    if type(max_requests) is not int or not 1<=max_requests<=10:raise ValueError('Explicit request limit must be 1–10')
    state,m,packets=p.job_scope(job);done={q['batch_id'] for q,_ in p.pairs_for(job,m,packets)}
    marker=Path(job)/'active_discovery_v68.json';by_id={q['batch_id']:(row,q) for row,q in packets}
    made=0
    while made<max_requests:
        remaining=[x for x in packets if x[1]['batch_id'] not in done]
        if not remaining and not marker.exists():break
        # Recover a V6.7 single-batch pending response before switching format.
        # Do not strand it or consume a new request on a mismatched fingerprint.
        if not marker.exists() and request.recoverable:
            row,q=remaining[0];old=p.content_for(job,row,q,state)
            if not request.has_pending(model,old,p.INSTRUCTIONS):raise cloud.CloudError('Saved discovery response cannot be matched. No new request sent.')
            request.editorial(session,model,old,p.INSTRUCTIONS,lambda raw:p.accept(job,m,q,p.decode_discovery(raw,m,q),model,'ChatGPT plan'))
            done.add(q['batch_id']);made+=1;continue
        if marker.exists():
            record=p.load(marker);ids=record.get('batches',[])
            if record.get('schema')!=1 or record.get('package_id')!=m['package_id'] or not isinstance(ids,list) or not 1<=len(ids)<=MAX_GROUP or any(not isinstance(i,str) or i not in by_id for i in ids) or len(set(ids))!=len(ids):raise ValueError('Invalid active discovery group')
            group=[by_id[i] for i in ids]
            packet,parts=content_for(job,state,m,group)
            if all(i in done for i in ids):
                # Crash after every batch committed but before pending cleanup.
                if request.has_pending(model,parts,PROMPT):
                    request.editorial(session,model,parts,PROMPT,lambda raw:commit(job,m,group,packet,raw,model))
                marker.unlink(missing_ok=True);continue
            if not request.has_pending(model,parts,PROMPT):
                if request.recoverable:raise cloud.CloudError('Saved discovery response cannot be matched. No new request sent.')
                # The user resumed after an explicit rejection or an interruption
                # before a response was saved. Only reconsider unfinished batches.
                marker.unlink();continue
        else:
            group=next(groups(m,remaining))
            while True:
                try:packet,parts=content_for(job,state,m,group);break
                except ValueError as exc:
                    if str(exc)!='Oversized grouped evidence request' or len(group)==1:raise
                    group=group[:-1]
            cloud.atomic_json(marker,dict(schema=1,package_id=m['package_id'],batches=[q['batch_id'] for _,q in group]))
        print(f'Discovery request: {len(group)} original batches, {len(packet["blocks"])} blocks, {len(parts)-1} contact sheets, {len(parts[0]["text"].encode())} text bytes.',flush=True)
        try:request.editorial(session,model,parts,PROMPT,lambda raw:commit(job,m,group,packet,raw,model))
        finally:
            # I/O interruptions retain the exact active grouping for recovery.
            if not request.has_pending(model,parts,PROMPT):marker.unlink(missing_ok=True)
        done.update(q['batch_id'] for _,q in group);made+=1
    return p.progress(job)
