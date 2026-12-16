"""Explicit rejection: preserve immutable editorial records and finished exports."""
import review_v73 as review
import bulk_recovery_v84 as bulk

def rejected(folder,c):
    try:
        p=review.review_path(folder,c)
        if p.is_symlink() or not p.is_file():return False
        d=review.read(p)
        return isinstance(d,dict) and d.get('schema')==1 and d.get('identity')==review.identity(c) and d.get('status')=='rejected'
    except (OSError,ValueError,KeyError,TypeError):return False

def remove(job,page,cid):
    folder,m,c=review.lookup(job,page,cid,verify=True)
    if not rejected(folder,c):raise ValueError('Save rejection before cleanup')
    removed=[]
    def erase(p):
        if p.is_file() and not p.is_symlink():
            try:review.cloud.retry_file_lock(p.unlink);removed.append(p.name)
            except OSError:pass # Hidden by the saved rejection even if Windows locks it.
    # Stop unfinished queued exports of this clip, never touch completed ones.
    try:
        q=bulk.load(job)
        if q:
            items=[i for i in q['items'] if (i['page'],i['clip_id'])!=(page,cid) or i['status']=='complete']
            if items!=q['items']:
                if items:review.cloud.atomic_json(bulk.path(job),q|{'items':items})
                else:erase(bulk.path(job))
    except (OSError,ValueError,KeyError,TypeError):pass
    # Derived context is removable only when no sibling uses that section.
    if not any(x['clip_id']!=cid and x.get('source_section')==c.get('source_section') and x.get('source_sha256')==c.get('source_sha256') for x in m['clips']):
        try:
            if review.cached(folder,c,verify=True):
                for p in review.cache_paths(folder,c):erase(p)
        except (OSError,ValueError,KeyError,TypeError):pass
    erase(folder/'previews'/c['file'])
    return removed


def retry_rejected_previews(job):
    """Retry only exact, verified, rejected preview files after Windows releases them."""
    removed=[]
    for mf in job.glob('page_*/previews/manifest.json'):
        try:
            if any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (job,mf,mf.parent,mf.parent.parent)):continue
            if not mf.resolve().is_relative_to(job.resolve()):continue
            m=review.read(mf)
            if m.get('schema')!=1 or m.get('video_id')!=job.name[:11]:continue
            for c in m['clips']:
                if not rejected(mf.parent.parent,c):continue
                name=c.get('file','')
                if name!=c.get('clip_id','')+'.mp4' or not review.CID.fullmatch(c.get('clip_id','')):continue
                preview=mf.parent/name
                if not preview.is_file() or preview.is_symlink():continue
                try:removed.extend(remove(job,mf.parent.parent.name,c['clip_id']))
                except (OSError,ValueError,TypeError,KeyError):continue
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    return removed
