"""Bounded discovery repair: keep explicitly validated block decisions only."""
from __future__ import annotations
import hashlib,json
from pathlib import Path
import pipeline as p
import cloud_editor as cloud
import discovery_v68 as old
import editorial_policy_v79 as policy

MAX_GROUP=2
MAX_TEXT=60000
MARKER='active_discovery_v69.json'
PROMPT=p.INSTRUCTIONS+"""
The first field expected_block_ids lists EVERY required decision, in output order. Return exactly one decision per listed ID, including routine/rejected blocks. Before finishing compare the returned IDs to that list; do not skip a block. Keep reject/insufficient reasons concise (one specific sentence). Prioritise unusual physical comedy, surprising actions, memorable jokes, competitive payoffs or moving interactions. Routine demonstrations or loud reactions alone are not enough. Tracks are objects containing lines [id,start,end,text]; frames are [id,absolute_seconds]. Use only eligible references in each block. Extra context and contact-sheet frames do not authorize decisions for unlisted blocks. No quotas, no automatic rejections, no summaries.
"""

V76_PROMPT=PROMPT
PROMPT=V76_PROMPT+""" Seek genuinely stand-out, specific moments that would work for a viewer with no interest in the stream itself. A normal reaction to a new food, greeting, gift, activity or explanation is not automatically a strong lead. Look for the unexpected twist, escalation, physical gag, memorable line or consequential reaction; distinguish direct evidence from a speculative payoff_to_check. Keep visually promising uncertain leads where there is a concrete cue, not just because the scene looks unfamiliar. Repeated adjacent interactions must contain distinct comic payoffs to merit separate hypotheses. Propose the shortest plausible core that includes the essential setup and payoff; preserve uncertainty and context, but don't routinely ask for the full block. No fixed clip count."""


V78_PROMPT=PROMPT
V79_PROMPT=V78_PROMPT+policy.SELECTION
from editorial_refinement_v85 import GAMING
V85_PROMPT=V79_PROMPT+GAMING
from editorial_policy_v86 import CONTEXT, DISCOVERY
PROMPT=V79_PROMPT+CONTEXT+DISCOVERY

def fingerprint(model,parts,prompt):
    return hashlib.sha256(json.dumps(dict(model=model,content=parts,instructions=prompt),sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def envelope(m,q,decisions):
    return dict(schema=p.v43.SCHEMA,video_id=m['video_id'],batch_id=q['batch_id'],decisions=decisions)


def validate_one(m,b,decision):
    q=p.v43.packet(m,[b]);p.v43.validate(m,q,envelope(m,q,[decision]))


def partial_path(job,q):return Path(job)/'partial_v69'/(q['batch_id']+'.json')


def saved(job,m,q,model):
    full=Path(job)/'responses'/(q['batch_id']+'.json')
    if full.exists():
        r=p.load(full);p.v43.validate(m,q,r['response'])
        if r['package_id']!=m['package_id'] or r['model']!=model or r['provider'] not in ('ChatGPT plan','manual import'):raise ValueError('Saved identity differs')
        return {d['block_id']:d for d in r['response']['decisions']}
    path=partial_path(job,q)
    if not path.exists():return {}
    r=p.load(path)
    if r.get('schema')!=1 or r.get('package_id')!=m['package_id'] or r.get('batch_id')!=q['batch_id'] or r.get('model')!=model or not isinstance(r.get('decisions'),list):raise ValueError('Saved identity differs')
    blocks={b['id']:b for b in q['blocks']};out={}
    for d in r['decisions']:
        if not isinstance(d,dict) or d.get('block_id') not in blocks or d['block_id'] in out:raise ValueError('invalid block decision')
        validate_one(m,blocks[d['block_id']],d);out[d['block_id']]=d
    return out


def content_for(job,state,m,group,ids):
    all_blocks=[b for _,q in group for b in q['blocks']];by_id={b['id']:b for b in all_blocks}
    if not ids or len(ids)!=len(set(ids)) or any(i not in by_id for i in ids):raise ValueError('Invalid active discovery group')
    packet=p.v43.packet(m,[by_id[i] for i in ids]);compact=old.compact(packet)
    text=json.dumps(dict(expected_block_ids=ids,**compact),ensure_ascii=False,separators=(',',':'))
    # Reuse the original validated contact sheets, including neighbouring context.
    # For partial repairs, send text for only the missing blocks.
    _,parts=old.content_for(job,state,m,group);parts[0]=dict(type='input_text',text=text)
    if len(json.dumps(parts).encode())>p.MAX_PACKET:raise ValueError('Oversized grouped evidence request')
    return packet,parts


def commit(job,m,group,packet,raw,model):
    r=p.decode_discovery(raw,m,packet)
    if not isinstance(r,dict) or r.get('schema')!=p.v43.SCHEMA or r.get('video_id')!=m['video_id'] or r.get('batch_id')!=packet['batch_id'] or not isinstance(r.get('decisions'),list):raise ValueError('wrong response identity')
    expected={b['id']:b for b in packet['blocks']};rows={};duplicates=set();errors=[]
    for d in r['decisions']:
        if not isinstance(d,dict) or not isinstance(d.get('block_id'),str) or d['block_id'] not in expected:
            errors.append(ValueError('invalid block decision'));continue
        i=d['block_id']
        if i in rows:duplicates.add(i)
        rows[i]=d
    valid={}
    for i,b in expected.items():
        if i in duplicates:errors.append(ValueError('invalid block decision'));continue
        if i not in rows:errors.append(ValueError('incomplete response; missing blocks are not reviewed'));continue
        try:validate_one(m,b,rows[i])
        except (ValueError,TypeError,KeyError) as exc:errors.append(exc);continue
        valid[i]=rows[i]
    for row,q in group:
        prior=saved(job,m,q,model);full=Path(job)/'responses'/(q['batch_id']+'.json')
        for b in q['blocks']:
            i=b['id']
            if i in valid:
                if i in prior and prior[i]!=valid[i]:errors.append(ValueError('Saved identity differs'))
                elif i not in prior:prior[i]=valid[i]
        if full.exists():continue
        if len(prior)==len(q['blocks']):
            p.accept(job,m,q,envelope(m,q,[prior[b['id']] for b in q['blocks']]),model,'ChatGPT plan')
            partial_path(job,q).unlink(missing_ok=True)
            print(f'Committed validated batch {row["directory"]}',flush=True)
        elif prior:
            cloud.atomic_json(partial_path(job,q),dict(schema=1,package_id=m['package_id'],batch_id=q['batch_id'],model=model,decisions=[prior[b['id']] for b in q['blocks'] if b['id'] in prior]))
            print(f'Preserved {len(prior)}/{len(q["blocks"])} validated blocks in {row["directory"]}; missing blocks still need review.',flush=True)
    missing=[i for i in expected if i not in valid]
    if missing:print('Blocks still needing a valid decision: '+', '.join(missing),flush=True)
    if errors:raise errors[0]


def latest_rejected(request):
    if not request.entries:return None
    entry=request.entries[-1];path=request.root/'rejected'/f'{entry["attempt"]:06}.json'
    if not path.is_file() or entry.get('status')!='received':return None
    r=p.load(path);raw=r.get('raw')
    if not isinstance(raw,str) or r.get('attempt')!=entry['attempt'] or r.get('request_sha256')!=entry.get('request_sha256') or r.get('response_sha256')!=entry.get('response_sha256') or hashlib.sha256(raw.encode()).hexdigest()!=entry.get('response_sha256'):raise ValueError('Pending response identity mismatch')
    return r


def salvage_legacy(job,state,m,packets,done,model,request):
    # V6.8 did not persist a partial block checkpoint. Reuse its last rejected
    # response only when the exact original prompt AND evidence fingerprint match.
    r=latest_rejected(request)
    if not r or r.get('reason')!='incomplete response; missing blocks are not reviewed':return
    try:raw=json.loads(r['raw'])
    except ValueError:return
    if not isinstance(raw,dict) or not isinstance(raw.get('decisions'),list):return
    owners={b['id']:q['batch_id'] for _,q in packets for b in q['blocks']}
    known=set()
    for d in raw['decisions']:
        if not isinstance(d,dict) or not isinstance(d.get('block_id'),str) or d['block_id'] not in owners:return
        known.add(owners[d['block_id']])
    first=next((q['batch_id'] for _,q in packets if q['batch_id'] not in done),None)
    if not first:return
    known.add(first)
    if len(known)>old.MAX_GROUP:return
    group=[pair for pair in packets if pair[1]['batch_id'] in known]
    if not group:return
    packet,parts=old.content_for(job,state,m,group)
    if fingerprint(model,parts,old.PROMPT)!=r['request_sha256']:return
    print('Recovered prior V6.8 response identity; checking individually valid decisions without a new AI request.',flush=True)
    try:commit(job,m,group,packet,r['raw'],model)
    except (ValueError,TypeError,KeyError):pass # original rejection remains recorded


def review(job,session,model,max_requests,*,request):
    if type(max_requests) is not int or not 1<=max_requests<=10:raise ValueError('Explicit request limit must be 1–10')
    state,m,packets=p.job_scope(job);done={q['batch_id'] for q,_ in p.pairs_for(job,m,packets)}
    marker=Path(job)/MARKER;legacy=Path(job)/'active_discovery_v68.json'
    # Keep old pending fingerprints recoverable. Never reinterpret an old answer.
    if not marker.exists() and request.recoverable:
        return old.review(job,session,model,1,request=request)
    if legacy.exists():legacy.unlink()
    if not marker.exists() and not request.recoverable:salvage_legacy(job,state,m,packets,done,model,request)
    by_id={q['batch_id']:(row,q) for row,q in packets}
    for _ in range(max_requests):
        done={q['batch_id'] for q,_ in p.pairs_for(job,m,packets)}
        remaining=[x for x in packets if x[1]['batch_id'] not in done]
        prompt=PROMPT
        if marker.exists():
            rec=p.load(marker);batches=rec.get('batches');ids=rec.get('blocks')
            if rec.get('schema')!=1 or rec.get('package_id')!=m['package_id'] or not isinstance(batches,list) or not 1<=len(batches)<=MAX_GROUP or any(not isinstance(i,str) or i not in by_id for i in batches) or len(batches)!=len(set(batches)) or not isinstance(ids,list) or any(not isinstance(i,str) for i in ids):raise ValueError('Invalid active discovery group')
            group=[by_id[i] for i in batches];packet,parts=content_for(job,state,m,group,ids)
            if request.has_pending(model,parts,V76_PROMPT):prompt=V76_PROMPT
            elif request.has_pending(model,parts,V78_PROMPT):prompt=V78_PROMPT
            elif request.has_pending(model,parts,V79_PROMPT):prompt=V79_PROMPT
            elif request.has_pending(model,parts,V85_PROMPT):prompt=V85_PROMPT
            if not request.has_pending(model,parts,prompt):
                if request.recoverable:raise cloud.CloudError('Saved discovery response cannot be matched. No new request sent.')
                marker.unlink();return p.progress(job)
        else:
            if not remaining:break
            if not request.remaining:break
            # Repair the first unfinished original batch alone after a rejection.
            # Otherwise use at most two, not the previous three-batch request.
            repair=bool(latest_rejected(request)) or partial_path(job,remaining[0][1]).exists()
            # Rebuild only unfinished work on explicit resume after a lost response.
            last=request.entries[-1] if request.entries else {}
            interrupted=last.get('status') in ('failed','interrupted','submitted')
            if interrupted:print('Resuming discovery with one smaller batch.',flush=True)
            group=remaining[:1 if repair or interrupted else MAX_GROUP]
            def wanted(g):return [b['id'] for _,q in g for b in q['blocks'] if b['id'] not in saved(job,m,q,model)]
            ids=wanted(group)
            if not ids:raise ValueError('Invalid active discovery group')
            packet,parts=content_for(job,state,m,group,ids)
            if len(group)>1 and (len(parts[0]['text'].encode())>MAX_TEXT or len(parts)-1>old.MAX_IMAGES):
                group=group[:1];ids=wanted(group);packet,parts=content_for(job,state,m,group,ids)
            cloud.atomic_json(marker,dict(schema=1,package_id=m['package_id'],batches=[q['batch_id'] for _,q in group],blocks=ids))
        print(f'Discovery request: {len(group)} original batches, {len(ids)} required blocks, {len(parts)-1} contact sheets, {len(parts[0]["text"].encode())} text bytes.',flush=True)
        try:request.editorial(session,model,parts,prompt,lambda raw:commit(job,m,group,packet,raw,model))
        finally:
            if not request.has_pending(model,parts,prompt):marker.unlink(missing_ok=True)
    return p.progress(job)
