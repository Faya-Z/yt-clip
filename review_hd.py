"""Export exactly the approved source interval, not the original proposal.
Distinct cache keys bind source timing and resolution, not the caption choice.
No provider call without explicit authorization in the caller.
"""
from __future__ import annotations
import hashlib,json,sys,subprocess,tempfile,os
import presentation_v80 as v3
from pathlib import Path
import review_v73 as r
sys.path.insert(0,str(Path(__file__).resolve().parent/'Collector_V4'))
import production as p


def approved(job,page,cid,res,cap,*,verify=True):
    folder,m,c=r.lookup(job,page,cid,verify=verify)
    if type(res) is not int or res not in (720,1080) or type(cap) is not int or not 32<=cap<=256:raise ValueError('Invalid HD options')
    saved=r.read(r.review_path(folder,c))
    if saved.get('schema')!=1 or saved.get('identity')!=r.identity(c) or saved.get('status')!='approved':raise ValueError('Approve the cut first')
    ctx=r.cached(folder,c,verify=verify)
    choice=r.valid_choice(c,saved,ctx[1] if ctx else None)
    ident,_=p.request(folder/'previews/manifest.json',cid,res,'fit',max_mib=cap,verify=verify)
    ident.update(start=choice['start_ms']/1000,end=choice['end_ms']/1000)
    if not 0<=ident['start']<ident['end']<=ident['duration'] or ident['end']-ident['start']>=ident['duration']*.89:raise ValueError('Invalid approved source interval')
    # Source cache can be reused when only caption/placement changes.
    key=hashlib.sha256(json.dumps(ident,sort_keys=True).encode()).hexdigest()[:24]
    root=r.inside(folder/'review_hd'/cid/key,folder)
    return root,ident,choice,saved


def render(job,page,cid,res,cap,*,consent=False,local=None,worker=False):
    if consent is not True:raise ValueError('Explicit source retrieval permission required')
    root,ident,choice,saved=approved(job,page,cid,res,cap)
    subtitle_data=r.subtitle_data(root.parents[2],{'clip_id':cid},choice)
    placement=r.render_position(choice)
    settings=Path(job)/'settings.json';settings=r.read(settings) if settings.is_file() else {}
    local_sha=settings.get('local_sha256')
    if local_sha is not None and (local is None or r.batch.sha(local)!=local_sha):raise ValueError('Original local recording required')
    if local is not None and local_sha is None:raise ValueError('Local recording identity unavailable')
    if not worker:
        existing=available(job,page,cid,res,verify=True)
        if existing and r.batch.sha(existing[0])==existing[1]['sha256']:return existing[1]
    if worker:
        p.source_cache(root,ident,cap);return None
    if local is None and not (root/'source.json').exists():
        py=p.collect.bootstrap()
        subprocess.run([str(py),str(Path(__file__).resolve()),str(job),page,cid,str(res),str(cap),'--worker'],check=True,timeout=900)
    source,meta=p.source_cache(root,ident,cap,local=local)
    text=choice['caption'] if choice['overlay'] else ''
    if choice.get('style')=='v3':
        name=v3.variant(choice,subtitle_data);dest=root/name
        with tempfile.TemporaryDirectory(dir=root,prefix='.v3-') as d:
            work=Path(d);stage=work/'result';stage.mkdir();file=stage/'video.mp4'
            design=v3.render(source,file,work,choice,subtitle_data,meta['media'],choice['start_ms'],res)
            media=r.batch.probe(file)
            if abs(media['duration']-design['duration'])>.25 or not media['audio'] or (media['width'],media['height'])!=(res,round(res*16/9)):raise ValueError('V3 HD export media mismatch')
            subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-i',str(file),'-f','null','-'],check=True,timeout=600)
            result=dict(identity=ident,variant=name,source_sha256=meta['sha256'],sha256=r.batch.sha(file),bytes=file.stat().st_size,media=media,presentation=design,overlay=design['overlay'],subtitles=dict(track=subtitle_data['track'],cues=len(subtitle_data['cues'])) if subtitle_data else None,file='video.mp4')
            r.cloud.atomic_json(stage/'export.json',result);os.rename(stage,dest)
        return result
    result=p.export(root,ident,source,meta,'fit',50,50,text,placement,choice['size'],subtitle_data,choice.get('subtitle_size',54),review_style=True,boxed=choice.get('style')=='boxed')
    return result


def available(job,page,cid,res,*,verify=True):
    # Only expose exports matching the current approval. No remote operations.
    try:
        root,ident,choice,saved=approved(job,page,cid,res,192,verify=verify)
        text=choice['caption'] if choice['overlay'] else ''
        subtitle_data=r.subtitle_data(root.parents[2],{'clip_id':cid},choice)
        name=p.variant('fit',50,50,text,r.render_position(choice),choice['size'],subtitle_data,choice.get('subtitle_size',54))+(('-review-v74-boxed' if choice.get('style')=='boxed' else '-review-v74') if text else '')
        if choice.get('style')=='v3':name=v3.variant(choice,subtitle_data)
        path=r.inside(root/name/'video.mp4',Path(job));rec=r.read(path.parent/'export.json')
        if rec.get('identity')!=ident or rec.get('variant')!=name or rec.get('bytes')!=path.stat().st_size:return None
        return path,rec
    except (OSError,ValueError,KeyError,TypeError):return None

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('job',type=Path);ap.add_argument('page');ap.add_argument('cid');ap.add_argument('res',type=int);ap.add_argument('cap',type=int);ap.add_argument('--worker',action='store_true');a=ap.parse_args()
    if not a.worker:ap.error('Only the approved export worker may call this command')
    render(a.job,a.page,a.cid,a.res,a.cap,consent=True,worker=True)
