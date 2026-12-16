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
