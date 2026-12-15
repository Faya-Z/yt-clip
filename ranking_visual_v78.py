"""Reuse validated discovery storyboard tiles for comparative editorial ranking.
No source download, no extra request, and no claim of motion between stills.
Only cited frames are used; text-only jobs retain their existing ranking path.
"""
from pathlib import Path
from io import BytesIO
import base64,hashlib,json,math
from PIL import Image
import cloud_editor as cloud
import pipeline as p

MAX_FRAMES=128
MAX_PER_CANDIDATE=3
MAX_IMAGES=6
MAX_TEXT=64*1024
MAX_PAYLOAD=8*1024*1024
CACHE='initial_rank_visual_v78.json'
W,H=240,165 # exact discovery packet tile, including its existing reference label


def candidates(ledger):
    selected={};seen=set()
    # Round-robin by cue: first each candidate gets its nearest cited frame,
    # then the first/last remaining cited frames. No priority order bias.
    for i,e in enumerate(ledger['events']):
        selected[i]=sorted(set(r for k,r in e.get('evidence',[]) if k=='frame' and type(r) is int))
    return selected


def select(m,ledger):
    choices=candidates(ledger);ordered={};out=[];seen=set()
    for i,refs in choices.items():
        if any(r<0 or r>=len(m['frames']) for r in refs):raise ValueError('Invalid cited ranking frame')
        t=ledger['events'][i]['event_time']
        nearest=min(refs,key=lambda r:(abs(m['frames'][r][0]-t),r)) if refs else None
        ordered[i]=list(dict.fromkeys([nearest,*refs[:1],*refs[-1:]])) if refs else []
    for level in range(MAX_PER_CANDIDATE):
        for refs in ordered.values():
            if level<len(refs) and refs[level] not in seen and len(out)<MAX_FRAMES:
                seen.add(refs[level]);out.append(refs[level])
    return sorted(out),{i:[r for r in ordered[i] if r in seen] for i in ordered}


def render_tiles(job,m,packets,state,refs):
    sources={};wanted=set(refs)
    for row,packet in packets:
        for index,frame in enumerate(packet['frames']):
            fid=frame[0]
            if fid not in wanted or fid in sources:continue
            # Discovery's existing reference-labelled sheets have 24 tiles per
            # file, four columns (fewer only for the final tiny page).
            n=index//24;j=index%24;count=min(24,len(packet['frames'])-n*24);cols=min(4,count);rows=math.ceil(count/cols)
            if n>=len(row['images']):raise ValueError('Missing cited ranking frame image')
            rel=row['directory']+'/'+row['images'][n];path=p.safe_file(job/'review',rel)
            if p.digest(path)!=state['evidence_hashes'][rel] or path.stat().st_size>2*1024*1024:raise ValueError('Changed ranking frame image')
            sources[fid]=(path,j,cols,rows)
    if set(sources)!=wanted:raise ValueError('Missing cited ranking frame image')
    sheets=[];loaded={}
    try:
        for n in range(0,len(refs),24):
            chunk=refs[n:n+24];cols=min(4,len(chunk));rows=math.ceil(len(chunk)/cols)
            page=Image.new('RGB',(cols*W,rows*H),(20,20,20))
            for j,fid in enumerate(chunk):
                path,idx,sc,sr=sources[fid]
                if path not in loaded:
                    with Image.open(path) as im:
                        if im.format!='JPEG' or im.size!=(sc*W,sr*H):raise ValueError('Unsupported discovery contact-sheet layout')
                        loaded[path]=im.convert('RGB')
                im=loaded[path];x=(idx%sc)*W;y=(idx//sc)*H
                page.paste(im.crop((x,y,x+W,y+H)),((j%cols)*W,(j//cols)*H))
            mem=BytesIO();page.save(mem,format='JPEG',quality=86,subsampling=0)
            sheets.append(dict(type='input_image',image_url='data:image/jpeg;base64,'+base64.b64encode(mem.getvalue()).decode('ascii')))
            page.close()
    finally:
        for im in loaded.values():im.close()
    return sheets


def content(root,m,ledger,text_parts):
    """Return a receipt-stable packet or None when visual rank is not applicable.

    Cache only locally derived, already authorized evidence. Bind it to the
    complete source and ledger identities, original text, and validated frames.
    """
    root=Path(root);job=root/'discovery'
    if not m.get('frames') or not (job/'job.json').is_file():return None
    refs,by_id=select(m,ledger)
    if not refs:return None
    state,source,packets=p.job_scope(job)
    if source['package_id']!=m['package_id']:raise ValueError('Ranking evidence identity mismatch')
    rows=json.loads(text_parts[0]['text'])['candidates']
    for row in rows:row['ranking_frame_refs']=by_id[row['id']]
    text=json.dumps(dict(candidates=rows),ensure_ascii=False,separators=(',',':'))
    if len(text.encode('utf-8'))>MAX_TEXT:return None
    identity=dict(schema=1,package_id=m['package_id'],ledger_id=ledger['ledger_id'],frame_ids=refs,text_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest())
    cache=root/CACHE
    if cache.exists():
        saved=p.load(cache);parts=saved.get('parts')
        if any(saved.get(k)!=v for k,v in identity.items()) or not isinstance(parts,list) or not parts or parts[0]!=dict(type='input_text',text=text) or p.cr.digest(parts)!=saved.get('parts_sha256'):raise ValueError('Saved visual ranking evidence differs')
    else:
        parts=[dict(type='input_text',text=text),*render_tiles(job,m,packets,state,refs)]
    if len(parts)-1>MAX_IMAGES or len(json.dumps(parts,ensure_ascii=False).encode('utf-8'))>MAX_PAYLOAD:return None
    if not cache.exists():cloud.atomic_json(cache,dict(**identity,parts=parts,parts_sha256=p.cr.digest(parts)))
    return parts
