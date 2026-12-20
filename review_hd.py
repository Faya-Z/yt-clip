"""Export exactly the approved source interval, not the original proposal.
Distinct cache keys bind source timing and resolution, not the caption choice.
No provider call without explicit authorization in the caller.
"""
from __future__ import annotations
import hashlib,json,sys,subprocess,tempfile,os
import presentation_v80 as v3
import export_progress_v81 as progress
import time
import hd_session_v90 as session
from pathlib import Path
import review_v73 as r
# The collector also has older copies of the editor's modules. Keep its
# legacy imports scoped so opening an export first cannot shadow the editor.
_collector=str(Path(__file__).resolve().parent/'Collector_V4')
sys.path.insert(0,_collector)
try:
    import production as p
finally:
    sys.path.remove(_collector)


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


def covering_source(root,ident):
    """Only reuse a verified same-preview, same-resolution source covering the entire requested cut."""
    matches=[]
    for path in root.parent.glob('*/source.json'):
        try:
            candidate=r.inside(path.parent,root.parent)
            if candidate!=path.parent or path.is_symlink() or (candidate/'source.mp4').is_symlink():continue
            meta=r.read(path);old=meta['identity']
            if {k:v for k,v in old.items() if k not in ('start','end')}!={k:v for k,v in ident.items() if k not in ('start','end')}:continue
            if hashlib.sha256(json.dumps(old,sort_keys=True).encode()).hexdigest()[:24]!=candidate.name:continue
            if not old['start']<=ident['start']<ident['end']<=old['end']:continue
            matches.append((old['end']-old['start'],candidate,meta))
        except (OSError,ValueError,KeyError,TypeError):continue
    for _,candidate,meta in sorted(matches,key=lambda row:row[0]):
        try:
            source=candidate/'source.mp4'
            if r.batch.sha(source)!=meta['sha256']:continue
            p.validate_source(source,meta['identity'])
            return source,meta
        except (OSError,ValueError,KeyError,TypeError,p.SectionError):continue
    return None


_retrieval_worker=None

def close_retrieval_worker():
    global _retrieval_worker
    old,_retrieval_worker=_retrieval_worker,None
    if old is not None:old.close()

def render(job,page,cid,res,cap,*,consent=False,local=None,worker=False,callback=None,cancel=None,provider=None):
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
        if existing and r.batch.sha(existing[0])==existing[1]['sha256']:
            progress.emit(callback,'cached',percent=100);return existing[1]
    if worker:
        last=[0.0]
        def report(data):
            now=time.monotonic()
            if data['phase']!='downloading' or now-last[0]>=1:
                print('SC_PROGRESS '+json.dumps(data),flush=True);last[0]=now
        p.source_cache(root,ident,cap,progress=report,**({"provider":provider} if provider else {}));return None
    cached_exact=(root/'source.json').exists()
    reused=covering_source(root,ident) if choice.get('style')=='v3' and not cached_exact else None
    if local is None and not reused and not (root/'source.json').exists():
        progress.emit(callback,'preparing_download',limit_bytes=cap*1048576)
        global _retrieval_worker
        try:
            if _retrieval_worker is None:
                _retrieval_worker=session.Worker(p.collect.bootstrap(),Path(__file__).resolve())
            _retrieval_worker.retrieve(job,page,cid,res,cap,callback)
        except (OSError,ValueError,subprocess.SubprocessError):
            close_retrieval_worker()
            try:reason=r.read(root/'attempt.json').get('error','source retrieval failed')
            except (OSError,ValueError):reason='source retrieval failed'
            raise ValueError('HD source retrieval failed: '+str(reason)[:100]) from None
    if cancel is not None and cancel.is_set():raise progress.Cancelled('Export cancelled; saved approval retained.')
    source,meta=reused or p.source_cache(root,ident,cap,local=local,progress=callback)
    root.mkdir(parents=True,exist_ok=True)
    progress.emit(callback,'source_ready',received_bytes=0 if reused or cached_exact else meta.get('network_bytes',0),limit_bytes=cap*1048576,source_reused=bool(reused or cached_exact),playlists_reused=bool(meta.get("playlists_reused")) and not (reused or cached_exact),source_seconds=meta.get("source_seconds") if not (reused or cached_exact) else None,network_requests=meta.get("network_requests") if not (reused or cached_exact) else 0)
    text=choice['caption'] if choice['overlay'] else ''
    if choice.get('style')=='v3':
        name=v3.variant(choice,subtitle_data);dest=root/name
        with tempfile.TemporaryDirectory(dir=root,prefix='.v3-') as d:
            work=Path(d);stage=work/'result';stage.mkdir();file=stage/'video.mp4'
            design=v3.render(source,file,work,choice,subtitle_data,meta['media'],round(meta['identity']['start']*1000),res,callback=callback,cancel=cancel)
            media=r.batch.probe(file)
            if abs(media['duration']-design['duration'])>.25 or not media['audio'] or (media['width'],media['height'])!=(res,round(res*16/9)):raise ValueError('V3 HD export media mismatch')
            progress.verify(file,design['duration'],callback=callback,cancel=cancel)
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
    if sys.argv[1:]==['--session']:
        provider=session.ProviderCache(p.media.open_media)
        try:
            for line in sys.stdin:
                try:
                    job,page,cid,res,cap=json.loads(line)
                    render(Path(job),page,cid,res,cap,consent=True,worker=True,provider=provider)
                except Exception:
                    provider.close();print('SC_DONE failed',flush=True);break
                else:print('SC_DONE ok',flush=True)
        finally:provider.close()
        sys.exit(0)
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('job',type=Path);ap.add_argument('page');ap.add_argument('cid');ap.add_argument('res',type=int);ap.add_argument('cap',type=int);ap.add_argument('--worker',action='store_true');a=ap.parse_args()
    if not a.worker:ap.error('Only the approved export worker may call this command')
    render(a.job,a.page,a.cid,a.res,a.cap,consent=True,worker=True)
