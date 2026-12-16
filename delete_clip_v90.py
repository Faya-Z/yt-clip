"""Explicit one-click retirement. Never treats a published clip as rejected.
Only exact clip-owned files and verified delivered copies are removed.
"""
from pathlib import Path
import re, shutil
import review_v73 as review
import download_exports_v83 as delivery
import bulk_recovery_v84 as bulk


def linked(p):
    return p.is_symlink() or getattr(p,'is_junction',lambda:False)() or bool(getattr(p.lstat(),'st_file_attributes',0)&0x400)


def safe(path,root):
    path=Path(path);root=Path(root)
    if not path.is_relative_to(root) or not path.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe deletion path')
    for p in (path,*path.parents):
        if not p.is_relative_to(root):break
        if (p.exists() or p.is_symlink()) and linked(p):raise ValueError('Linked files are protected')
    return path


def tree_safe(path,root):
    safe(path,root)
    if path.is_dir():
        for p in path.rglob('*'):safe(p,root)
    return path


def owned(job,folder,c):
    cid=c['clip_id'];page=folder.name
    targets=[folder/'previews'/c['file'],review.review_path(folder,c),folder/'caption_regeneration'/(cid+'.json')]
    targets.extend(folder/d/cid for d in ('human_exports','review_hd','production'))
    archive=job/'Exports'
    safe(archive,job)
    targets.extend(p for p in archive.glob(f'{job.name}_{page}_{cid}_*.mp4') if delivery.NAME.fullmatch(p.name))
    # Immutable collection/section evidence is shared or may be needed by other clips.
    manifest=review.read(folder/'previews/manifest.json')
    if not any(x['clip_id']!=cid and x.get('source_section')==c.get('source_section') and x.get('source_sha256')==c.get('source_sha256') and not review.deleted(folder,x) for x in manifest['clips']):
        try:
            if review.cached(folder,c,verify=True):targets.extend(review.cache_paths(folder,c))
        except (OSError,ValueError,KeyError,TypeError):pass
    return [tree_safe(p,job) for p in targets if p.exists() or p.is_symlink()]


def delivered(root,job,folder,c,targets,destinations):
    # Only search the app's known export folders. A matching filename AND full
    # SHA256 of an archived variant are required; never delete by title alone.
    archive=job/'Exports';archives=[p for p in targets if p.parent==archive]
    if not archives:return []
    stem=delivery.short_stem(c.get('title') or 'streamcut_clip')
    names=re.compile(re.escape(stem)+r'(?:_[0-9]+)?\.mp4\Z')
    digests={};others=set()
    for p in archives:
        digest=review.batch.sha(p)
        if not digest.startswith(delivery.NAME.fullmatch(p.name)[1]):raise ValueError('Archived export identity changed; files protected')
        digests[digest]=(p.stat().st_size,p.name)
    # Equal exports may be shared by two clips; preserve their delivered copy.
    for p in (Path(root)/'Jobs').glob('*/Exports/*.mp4'):
        if p in archives:continue
        m=delivery.NAME.fullmatch(p.name)
        if m:others.add(m[1])
    paths=set();rows=[]
    for d in {delivery.folder(root),delivery.default_folder(),*destinations}:
        d=Path(d)
        if not d.is_absolute() or not d.is_dir() or d.is_symlink():continue
        # Do not traverse junctions or symlinks, even in external destinations.
        if any(linked(x) for x in (d,*d.parents) if x.exists()):continue
        for p in d.glob('*.mp4'):
            if p in paths or p.is_symlink() or not p.is_file() or linked(p):continue
            if not names.fullmatch(p.name) and p.name not in {n for _,n in digests.values()}:continue
            if p.stat().st_size not in {s for s,_ in digests.values()}:continue
            digest=review.batch.sha(p)
            if digest not in digests or digest[:12] in others:continue
            if p.resolve().is_relative_to(job.resolve()):continue
            paths.add(p);rows.append({'path':str(p),'sha256':digest})
    return rows


def marker(folder,c):return review.deleted_path(folder,c)


def start(root,job,page,cid,destinations=()):
    folder,_,c=review.lookup(job,page,cid,verify=True)
    targets=owned(job,folder,c)
    q=bulk.load(job)
    if q and isinstance(q.get('destination'),str):destinations=(*destinations,Path(q['destination']))
    external=delivered(root,job,folder,c,targets,destinations)
    m=marker(folder,c);safe(m,job)
    doc=dict(schema=1,identity=review.identity(c),status='deleted',pending=True,internal=[p.relative_to(job).as_posix() for p in targets],external=external)
    review.cloud.atomic_json(m,doc)
    return finish(job,folder,c,doc)


def finish(job,folder,c,doc):
    """Retry only the fixed deletion plan. Never resurrect or reclassify a clip."""
    pending=[];external=[];removed=0
    # Drop only this clip from a persisted bulk queue, including completed items.
    queue_pending=False
    try:
        safe(bulk.path(job),job);q=bulk.load(job)
        if q:
            items=[i for i in q['items'] if (i['page'],i['clip_id'])!=(folder.name,c['clip_id'])]
            if items!=q['items']:
                if items:review.cloud.atomic_json(bulk.path(job),q|{'items':items})
                else:review.cloud.retry_file_lock(bulk.path(job).unlink)
    except (OSError,ValueError,KeyError,TypeError):queue_pending=True
    for row in doc['external']:
        p=Path(row['path'])
        try:
            if not p.exists():continue
            if not p.is_absolute() or not p.is_file() or any(linked(x) for x in (p,*p.parents) if x.exists()):continue
            if review.batch.sha(p)!=row['sha256']:continue # Replaced file is no longer ours.
            review.cloud.retry_file_lock(p.unlink);removed+=1
        except OSError:external.append(row)
    # Validate the persisted plan against the exact clip scope on every retry.
    cid=c['clip_id'];allowed={folder/'previews'/c['file'],review.review_path(folder,c),folder/'caption_regeneration'/(cid+'.json'),*(folder/d/cid for d in ('human_exports','review_hd','production'))}
    try:allowed.update(review.cache_paths(folder,c))
    except (ValueError,TypeError):pass
    for rel in doc['internal']:
        p=job/rel
        if p not in allowed and not (p.parent==job/'Exports' and p.name.startswith(f'{job.name}_{folder.name}_{cid}_') and delivery.NAME.fullmatch(p.name)):
            pending.append(rel);continue
        try:
            if not p.exists() and not p.is_symlink():continue
            tree_safe(p,job)
            if p.is_dir():review.cloud.retry_file_lock(shutil.rmtree,p)
            else:review.cloud.retry_file_lock(p.unlink)
            removed+=1
        except (OSError,ValueError):pending.append(rel)
    doc.update(internal=pending,external=external,pending=bool(pending or external or queue_pending))
    review.cloud.atomic_json(marker(folder,c),doc)
    return dict(deleted=True,pending=doc['pending'],removed=removed)


def retry(job):
    for mf in job.glob('page_*/previews/manifest.json'):
        try:
            safe(mf,job);folder=mf.parent.parent;m=review.read(mf)
            if m.get('schema')!=1 or m.get('video_id')!=job.name[:11]:continue
            for c in m['clips']:
                if not review.deleted(folder,c):continue
                doc=review.read(marker(folder,c))
                if doc.get('pending'):finish(job,folder,c,doc)
        except (OSError,ValueError,KeyError,TypeError,AttributeError):continue


def archive_deleted(job,path):
    match=re.fullmatch(re.escape(job.name)+r'_(page_[0-9]{3,4})_(c[0-9]{3,6})_(?:720|1080)p_[a-f0-9]{12}\.mp4',path.name)
    if not match:return False
    try:
        folder=job/match[1];m=review.read(folder/'previews/manifest.json')
        return any(c.get('clip_id')==match[2] and review.deleted(folder,c) for c in m['clips'])
    except (OSError,ValueError,KeyError,TypeError):return False
