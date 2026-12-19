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


EFFICIENT=PROMPT+"""
For this packet only, line_ids and frame_ids are lists of inclusive [first,last] ranges. Cite individual integer IDs within them. A track with same_as uses that track's identical lines. Use brief specific reject reasons (about 5–10 words).
"""

def ranges(ids):
    out=[]
    for ref in sorted(set(ids)):
        if out and ref==out[-1][1]+1:out[-1][1]=ref
        else:out.append([ref,ref])
    return out

def efficient_text(compact):
    blocks=[dict(b,line_ids={k:ranges(v) for k,v in b['line_ids'].items()},
                 frame_ids=ranges(b['frame_ids'])) for b in compact['blocks']]
    tracks=compact['tracks'].copy()
    if 'alternative' in tracks and tracks['alternative']==tracks.get('primary'):
        tracks['alternative']=dict(same_as='primary',fragmented=tracks['primary']['fragmented'])
    return dict(compact,blocks=blocks,tracks=tracks)

def repack(job,state,group,packet):
    # Only the V4.6 24-tile layout. Verify the original files first.
    import base64,io
    from PIL import Image,ImageDraw
    wanted={r[0] for r in packet['frames']}
    tiles={}
    for row,q in group:
        images=p.content_for(job,row,q,state)[1:]
        if len(images)!=(len(q['frames'])+23)//24:return None
        for n,image in enumerate(images):
            refs=q['frames'][24*n:24*n+24]
            cols=min(4,len(refs))
            with Image.open(io.BytesIO(base64.b64decode(image['image_url'].split(',',1)[1]))) as im:
                if im.size!=(240*cols,165*((len(refs)+cols-1)//cols)):return None
                for j,(ref,*_) in enumerate(refs):
                    if ref not in wanted or ref in tiles:continue
                    x,y=j%cols*240,j//cols*165
                    tiles[ref]=im.crop((x,y,x+240,y+145)).resize((192,116),Image.Resampling.LANCZOS)
    if wanted!=tiles.keys():raise ValueError('Incomplete discovery images')
    result=[]
    for i in range(0,len(packet['frames']),24):
        rows=packet['frames'][i:i+24]
        cols=min(4,len(rows))
        sheet=Image.new('RGB',(192*cols,136*((len(rows)+cols-1)//cols)),(20,20,20))
        draw=ImageDraw.Draw(sheet)
        for j,(ref,t,*_) in enumerate(rows):
            x,y=j%cols*192,j//cols*136
            sheet.paste(tiles[ref],(x,y))
            draw.text((x+3,y+119),f'frame {ref} | ~{int(t)//3600}:{int(t)//60%60:02}:{int(t)%60:02}',fill='white')
        raw=io.BytesIO()
        sheet.save(raw,format='JPEG',quality=90)
        result.append(dict(type='input_image',image_url='data:image/jpeg;base64,'+base64.b64encode(raw.getvalue()).decode('ascii')))
    return result

def packet_text(packet, ids, efficient):
    compact = old.compact(packet)
    if efficient:
        compact = efficient_text(compact)
    return json.dumps(dict(expected_block_ids=ids, **compact), ensure_ascii=False, separators=(',', ':'))


def fits_pair(text_bytes, images):
    return text_bytes <= MAX_TEXT and images <= old.MAX_IMAGES


def content_for(job,state,m,group,ids,efficient=False):
    all_blocks=[b for _,q in group for b in q['blocks']];by_id={b['id']:b for b in all_blocks}
    if not ids or len(ids)!=len(set(ids)) or any(i not in by_id for i in ids):raise ValueError('Invalid active discovery group')
    packet=p.v43.packet(m,[by_id[i] for i in ids])
    text=packet_text(packet,ids,efficient)
    # Reuse the original validated contact sheets, including neighbouring context.
    # For partial repairs, send text for only the missing blocks.
    images=repack(job,state,group,packet) if efficient else None
    if images is None:images=old.content_for(job,state,m,group)[1][1:]
    parts=[dict(type='input_text',text=text),*images]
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
    # The normal case checks the entire packet together. Only malformed
    # answers require individual validation to rescue every usable decision.
    try:
        p.v43.validate(m,packet,r)
        valid=rows
    except (ValueError,TypeError,KeyError):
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
    state,m,packets=p.job_scope(job)
    marker=Path(job)/MARKER;legacy=Path(job)/'active_discovery_v68.json'
    # Keep old pending fingerprints recoverable. Never reinterpret an old answer.
    if not marker.exists() and request.recoverable:
        return old.review(job,session,model,1,request=request)
    if legacy.exists():legacy.unlink()
    if not marker.exists() and not request.recoverable and latest_rejected(request):
        done={q['batch_id'] for q,_ in p.pairs_for(job,m,packets)}
        salvage_legacy(job,state,m,packets,done,model,request)
    by_id={q['batch_id']:(row,q) for row,q in packets}
    for _ in range(max_requests):
        done={q['batch_id'] for q,_ in p.pairs_for(job,m,packets)}
        remaining=[x for x in packets if x[1]['batch_id'] not in done]
        prompt=PROMPT
        if marker.exists():
            rec=p.load(marker);batches=rec.get('batches');ids=rec.get('blocks')
            if rec.get('schema')!=1 or rec.get('package_id')!=m['package_id'] or not isinstance(batches,list) or not 1<=len(batches)<=MAX_GROUP or any(not isinstance(i,str) or i not in by_id for i in batches) or len(batches)!=len(set(batches)) or not isinstance(ids,list) or any(not isinstance(i,str) for i in ids):raise ValueError('Invalid active discovery group')
            group=[by_id[i] for i in batches]
            efficient=rec.get('compact_version')==1
            if efficient:prompt=EFFICIENT
            packet,parts=content_for(job,state,m,group,ids,efficient)
            if request.has_pending(model,parts,V76_PROMPT):prompt=V76_PROMPT
            elif request.has_pending(model,parts,V78_PROMPT):prompt=V78_PROMPT
            elif request.has_pending(model,parts,V79_PROMPT):prompt=V79_PROMPT
            elif request.has_pending(model,parts,V85_PROMPT):prompt=V85_PROMPT
            if not request.has_pending(model,parts,prompt):
                if request.recoverable:raise cloud.CloudError('Saved discovery response cannot be matched. No new request sent.')
                marker.unlink();return p.progress(job)
        else:
            prompt=EFFICIENT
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
            def wanted(g):
                ids = []
                for _, q in g:
                    done_ids = saved(job, m, q, model)
                    ids.extend(b['id'] for b in q['blocks'] if b['id'] not in done_ids)
                return ids
            ids=wanted(group)
            if not ids:raise ValueError('Invalid active discovery group')
            packet,parts=content_for(job,state,m,group,ids,True)
            if len(group)>1 and not fits_pair(len(parts[0]['text'].encode()),len(parts)-1):
                group=group[:1];ids=wanted(group);packet,parts=content_for(job,state,m,group,ids,True)
            cloud.atomic_json(marker,dict(schema=1,compact_version=1,package_id=m['package_id'],batches=[q['batch_id'] for _,q in group],blocks=ids))
        print(f'Discovery request: {len(group)} original batches, {len(ids)} required blocks, {len(parts)-1} contact sheets, {len(parts[0]["text"].encode())} text bytes.',flush=True)
        try:request.editorial(session,model,parts,prompt,lambda raw:commit(job,m,group,packet,raw,model))
        finally:
            if not request.has_pending(model,parts,prompt):marker.unlink(missing_ok=True)
    return p.progress(job)
