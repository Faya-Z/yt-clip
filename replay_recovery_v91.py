"""Explicit, job-bound rechecks only for failed metadata before any media."""
import contextlib
import hashlib
import json
from pathlib import Path
import re
import uuid
import zipfile

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()

def safe(path,cap=131072):
    return path.resolve()==path and path.is_file() and path.stat().st_size<=cap and path.stat().st_nlink==1

def report(path,entry,vid):
    if not safe(path):return {}
    with zipfile.ZipFile(path) as z:
        if z.namelist()!=[entry] or z.getinfo(entry).file_size>65536:return {}
        row=json.loads(z.read(entry))
    return row if isinstance(row,dict) and row.get('video_id')==vid and row.get('status')=='failed' else {}

def candidate(job):
    """Return a hash of the exact failed attempt and its local control files."""
    job=Path(job).absolute()
    vid=job.name[:11]
    if not re.fullmatch('[A-Za-z0-9_-]{11}',vid) or job.resolve()!=job:return None
    try:
        if not (job/'source.zip').exists():
            d=job/'collection'/vid
            f=d/f'StreamCut_Signals_{vid}_diagnostic.zip'
            if report(f,'diagnostics.json',vid).get('stage')!='metadata':return None
            if any(x!=f for pat in ('StreamCut_Signals*.zip','StreamCut_Visuals*.zip') for x in d.glob(pat)):return None
            paths=[f]
        else:
            for marker in sorted(job.glob('page_*/media_attempt.json')):
                page=marker.parent
                if not re.fullmatch(r'page_[0-9]{3,4}',page.name) or not safe(marker):continue
                record=json.loads(marker.read_text('utf-8'))
                if record.get('status')!='stopped':continue
                plan=page/'plan.json'
                if not safe(plan,1048576):continue
                key=digest(json.loads(plan.read_text('utf-8-sig')))
                d=page/'collection'/vid
                f=d/f'StreamCut_Footage_{vid}_diagnostic.zip'
                r=report(f,'footage.json',vid)
                if (not r or r.get('plan_sha256')!=key or record.get('plan_sha256')!=key
                        or r.get('mode')!='network' or r.get('sections')!=[]
                        or r.get('media_bytes')!=0 or r.get('range_requests')!=0
                        or r.get('media_diagnostics',{}).get('stage')!='metadata'
                        or any(x!=f for x in d.glob('StreamCut_Footage*.zip'))):continue
                paths=[marker,f]
                break
            else:return None
        token=digest([[str(x.relative_to(job)),hashlib.sha256(x.read_bytes()).hexdigest()] for x in paths])
        return token,paths
    except (ValueError,KeyError,TypeError,AttributeError,OSError,RuntimeError,zipfile.BadZipFile):
        return None

@contextlib.contextmanager
def recheck(job,token):
    if not token:
        yield
        return
    hit=candidate(job)
    if not hit or token!=hit[0]:raise ValueError('Saved failure changed. Refresh the job.')
    # Called by the runner under its job lock. Preserve
    # each original record, restoring it if no replacement was produced.
    moved=[]
    try:
        for path in hit[1]:
            dest=path.with_name('.previous-'+uuid.uuid4().hex+'-'+path.name+'.bak')
            path.rename(dest)
            moved.append((path,dest))
        yield
    finally:
        for path,dest in reversed(moved):
            if not path.exists():dest.rename(path)
