"""Bounded, receipt-safe section batching for new jobs, with no image downsampling.

A grouped response is validated in full before any section is written. A
write failure may leave a subset of section files; the exact original group
and request are recovered using the normal RequestBudget receipt. No silent
fallback or extra model call. Existing single-section journals are untouched.
"""
from pathlib import Path
import json
import cloud_editor as cloud
import edit_job as edit

MARKER='editorial_batch_v78.json'
MAX_SECTIONS=2
MAX_IMAGES=10
MAX_ITEMS=3
MAX_TEXT_BYTES=64*1024
MAX_PAYLOAD_BYTES=8*1024*1024
# Frozen for request identity: future versions must preserve this constant.
GROUP_FORMAT="""
GROUPED REVIEW FORMAT (overrides the single-section output envelope above):
Return exactly {"sections":[{"section":"section_01","decisions":[...]}]}.
Every supplied section must appear exactly once; within each, decide every
listed clip_id exactly once. Keep frame references, source clocks, transcripts
and caption pools local to their named section. Do not mix evidence or use a
clip ID from another section. Evaluate each section independently against the
same entertainment bar: zero, one or multiple clips may qualify. The number
of sections is NOT a target for clips. Do not compromise detail or caption
quality to finish the group. No summary or prose outside JSON.
"""


V78_PROMPT=edit.V78_PROMPT+GROUP_FORMAT
PROMPT=edit.V79_PROMPT+GROUP_FORMAT
V80_PROMPT=edit.V80_PROMPT+GROUP_FORMAT
V84_PROMPT=edit.V84_PROMPT+GROUP_FORMAT
V85_PROMPT=edit.V85_PROMPT+GROUP_FORMAT
V86_PROMPT=edit.V86_PROMPT+GROUP_FORMAT
V90_PROMPT=edit.V90_PROMPT+GROUP_FORMAT
V90_POST_PROMPT=edit.V90_POST_PROMPT+GROUP_FORMAT
V90_TRANSLATION_PROMPT=edit.V90_TRANSLATION_PROMPT+GROUP_FORMAT
HISTORY=(V78_PROMPT,PROMPT,V80_PROMPT)

def size(parts):
    return len(json.dumps(parts,ensure_ascii=False).encode('utf-8'))


def sections(root):
    m,rows=edit.scope(root)
    return m,{r['name']:e for r,e in rows}


def group_parts(root,m,by_name,names):
    identity=dict(video_id=m['video_id'],plan_sha256=m['plan_sha256'],expected_sections=list(names))
    parts=[dict(type='input_text',text=json.dumps(identity,separators=(',',':')))]
    for name in names:
        parts+=edit.image_content(root,by_name[name])
    return parts


def fits(parts,items):
    return (items<=MAX_ITEMS and sum(p['type']=='input_image' for p in parts)<=MAX_IMAGES
            and sum(len(p['text'].encode('utf-8')) for p in parts if p['type']=='input_text')<=MAX_TEXT_BYTES
            and size(parts)<=MAX_PAYLOAD_BYTES)


def plan(root,m,by_name):
    groups=[];current=[]
    for name in by_name:
        trial=current+[name]
        items=sum(len(by_name[n]['items']) for n in trial)
        if current and (len(trial)>MAX_SECTIONS or not fits(group_parts(root,m,by_name,trial),items)):
            groups.append(current);current=[]
        current.append(name)
    if current:groups.append(current)
    return dict(schema=1,video_id=m['video_id'],plan_sha256=m['plan_sha256'],groups=groups,
                fingerprints={name:edit.evidence_fingerprint(root,e) for name,e in by_name.items()})


def enable(root):
    """Only before the first edit request on a new multi-section page."""
    root=Path(root);marker=root/MARKER
    if marker.exists():return True
    if any((root/'cloud_responses').glob('*.json')) or (root/'Proposed_Edits.json').exists():return False
    m,by_name=sections(root)
    if len(by_name)<2:return False
    doc=plan(root,m,by_name)
    if not any(len(g)>1 for g in doc['groups']):return False
    # Don't force an oversized single section into a grouped request; use
    # the prior single-section path for such a page.
    if not all(fits(group_parts(root,m,by_name,g),sum(len(by_name[n]['items']) for n in g)) for g in doc['groups']):return False
    cloud.atomic_json(marker,doc);return True


def scope(root):
    root=Path(root);m,by_name=sections(root);doc=edit.load(root/MARKER)
    if doc!=plan(root,m,by_name):raise ValueError('Saved grouped editorial plan differs')
    return m,by_name,doc


def checked_group(raw,m,by_name,names,*,v79=False,v80=False,v84=False,v86=False,v90=False,post_text=False,translate=False):
    try:result=json.loads(raw)
    except ValueError:raise ValueError('Invalid grouped editorial JSON') from None
    if not isinstance(result,dict) or set(result)!={'sections'} or not isinstance(result['sections'],list):raise ValueError('Invalid grouped editorial envelope')
    rows={}
    for row in result['sections']:
        if not isinstance(row,dict) or set(row)!={'section','decisions'}:raise ValueError('Invalid grouped editorial section')
        name=row['section']
        if not isinstance(name,str) or name not in names or name in rows:raise ValueError('Invalid grouped editorial section identity')
        e=by_name[name];response=edit.decode(json.dumps({'decisions':row['decisions']},ensure_ascii=False),m,e,v79=v79,v80=v80,v84=v84,v86=v86,v90=v90,post_text=post_text,translate=translate)
        cuts,_=edit.validate(m,e,response);rows[name]=(response,cuts)
    if set(rows)!=set(names):raise ValueError('Incomplete grouped editorial response')
    return rows


def history(root,*,create=False):
    suffix=edit.calibration80.suffix(root,create=create)
    return HISTORY+((V80_PROMPT+suffix,) if suffix else ())+(V84_PROMPT+suffix,V85_PROMPT+suffix,V86_PROMPT+suffix,V90_PROMPT+suffix,V90_POST_PROMPT+suffix,V90_TRANSLATION_PROMPT+suffix)

def has_pending(root,model,request):
    if not request.recoverable:return False
    m,by_name,doc=scope(root)
    return any(request.has_pending(model,group_parts(root,m,by_name,names),pr) for names in doc['groups'] for pr in history(root))


def review(root,session,model,max_requests,request):
    if type(max_requests) is not int or not 1<=max_requests<=6:raise ValueError('Explicit request cap 1–6 required')
    root=Path(root);m,by_name,doc=scope(root);out=root/'cloud_responses';out.mkdir(exist_ok=True);made=0
    for names in doc['groups']:
        parts=group_parts(root,m,by_name,names)
        prompts=history(root,create=not request.recoverable)
        prompt=next((pr for pr in prompts if request.has_pending(model,parts,pr)),prompts[-1])
        pending=request.has_pending(model,parts,prompt)
        existing={}
        for name in names:
            f=out/(name+'.json')
            if f.exists():
                value=edit.load(f)
                if value['fingerprint']!=doc['fingerprints'][name] or value['model']!=model:raise ValueError('Saved grouped editorial identity differs')
                edit.validate(m,by_name[name],value['response']);existing[name]=value
        if len(existing)==len(names) and not pending:continue
        if len(existing)>0 and not pending:raise ValueError('Partial grouped editorial commit without receipt')
        if made>=max_requests:break
        if request.recoverable and not pending:continue
        def commit(raw):
            checked=checked_group(raw,m,by_name,names,v79=prompt==PROMPT,v80=prompt.startswith((V80_PROMPT,V84_PROMPT,V85_PROMPT)),v84=prompt.startswith((V84_PROMPT,V85_PROMPT)),v86=prompt.startswith(V86_PROMPT),v90=prompt.startswith((V90_PROMPT,V90_POST_PROMPT,V90_TRANSLATION_PROMPT)),post_text=prompt.startswith((V90_POST_PROMPT,V90_TRANSLATION_PROMPT)),translate=prompt.startswith(V90_TRANSLATION_PROMPT))
            values={name:dict(model=model,provider='ChatGPT plan',fingerprint=doc['fingerprints'][name],response=checked[name][0]) for name in names}
            if any(values[name]!=value for name,value in existing.items()):raise ValueError('Saved grouped editorial response differs')
            for name in names:
                if name in existing:continue
                edit.headline_advisories(checked[name][1],name)
                cloud.atomic_json(out/(name+'.json'),values[name])
        print(f'Grouped editorial review: {len(names)} sections, {sum(len(by_name[n]["items"]) for n in names)} candidates, {sum(p["type"]=="input_image" for p in parts)} contact sheets.',flush=True)
        request.editorial(session,model,parts,prompt,commit);made+=1
    if request.recoverable:raise cloud.CloudError('Saved grouped editing response cannot be matched. No new request sent.')
    return edit.finish(root,allow_partial=True)
