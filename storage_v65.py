"""Read-only disk inventory and explicit, bounded eviction of finished HD source caches.
No deletion of user inputs, research evidence, previews, decisions, or finished exports.
"""
from __future__ import annotations
import hashlib,json,os,re,shutil,tempfile
from pathlib import Path

VARIANT=re.compile(r'(?:fit|original|(?:crop|track)-(?:100|[0-9]{1,2})-(?:100|[0-9]{1,2}))(?:-text-[a-f0-9]{20})?(?:-sub-[a-f0-9]{20})?(?:-cut-[a-f0-9]{20})?\Z')
PAGE=re.compile(r'page_[0-9]{3,4}\Z');CLIP=re.compile(r'c[0-9]{3,6}\Z')

def regular(p,root):
    return p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve())

def safe_dir(p,root):
    return p.is_dir() and not p.is_symlink() and not getattr(p,'is_junction',lambda:False)() and p.resolve().is_relative_to(root.resolve())

def read(p,root):
    if not regular(p,root) or p.stat().st_size>2*1024**2:return {}
    data=json.loads(p.read_text('utf-8-sig'));return data if isinstance(data,dict) else {}

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def cache_roots(job,page):
    for kind in ('production','review_hd'):
        prod=page/kind
        if not safe_dir(prod,job):continue
        for clip in prod.iterdir():
            if not CLIP.fullmatch(clip.name) or not safe_dir(clip,job):continue
            for root in clip.iterdir():
                if not safe_dir(root,job):continue
                if kind=='production' and root.name in ('720','1080'):yield root,clip.name,int(root.name),False
                elif kind=='review_hd' and re.fullmatch('[a-f0-9]{24}',root.name):yield root,clip.name,None,True

REVIEW_VARIANT=re.compile(VARIANT.pattern.removesuffix(r'\Z')+r'(?:-review-v74(?:-boxed)?)?\Z')
REVIEW_VARIANT=re.compile(r"(?:"+REVIEW_VARIANT.pattern.removesuffix(r"\Z")+r"|v3-[a-f0-9]{24})\Z")

def caches(job):
    job=Path(job).resolve()
    for page in job.glob('page_*'):
        if not PAGE.fullmatch(page.name) or not safe_dir(page,job):continue
        for root,cid,res,review in cache_roots(job,page):
            try:
                files=[root/'source.mp4',root/'source.json',root/'attempt.json']
                if not all(regular(p,root) for p in files):continue
                meta=read(files[1],root);attempt=read(files[2],root);identity=meta.get('identity',{})
                if attempt.get('status')!='complete' or identity.get('clip_id')!=cid or identity.get('video_id')!=job.name[:11]:continue
                if review:
                    if identity.get('resolution') not in (720,1080) or hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24]!=root.name:continue
                elif identity.get('resolution')!=res:continue
                for variant in root.iterdir():
                    pattern=REVIEW_VARIANT if review else VARIANT
                    if not pattern.fullmatch(variant.name) or not safe_dir(variant,root):continue
                    export=read(variant/'export.json',root);video=variant/'video.mp4'
                    if export.get('variant')==variant.name and export.get('identity')==identity and export.get('source_sha256')==meta.get('sha256') and regular(video,root) and export.get('bytes')==video.stat().st_size and re.fullmatch('[a-f0-9]{64}',export.get('sha256','')):
                        yield root,files,meta,video,export;break
            except (OSError,ValueError,TypeError,AttributeError):continue

def inventory(jobs,imports,root):
    root=Path(root).resolve();jobs=Path(jobs);imports=Path(imports)
    totals={'jobs_bytes':0,'imports_bytes':0,'export_bytes':0,'hd_source_bytes':0,'reclaimable_bytes':0,'reclaimable_count':0}
    for base,key in ((jobs,'jobs_bytes'),(imports,'imports_bytes')):
        if not safe_dir(base,root):continue
        for path,dirs,files in os.walk(base,followlinks=False):
            here=Path(path);dirs[:]=[d for d in dirs if safe_dir(here/d,base)]
            for name in files:
                p=here/name
                try:
                    if not regular(p,base):continue
                    size=p.stat().st_size;totals[key]+=size
                    if key=='jobs_bytes' and any(part in ('production','review_hd','human_exports') for part in p.relative_to(base).parts):
                        if name=='source.mp4':totals['hd_source_bytes']+=size
                        elif name=='video.mp4':totals['export_bytes']+=size
                except OSError:continue
    if safe_dir(jobs,root):
        for job in jobs.iterdir():
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}(?:-[A-Za-z0-9_-]{1,40})?',job.name) or not safe_dir(job,jobs):continue
            for _,files,*_ in caches(job):
                totals['reclaimable_bytes']+=sum(p.stat().st_size for p in files);totals['reclaimable_count']+=1
    totals['free_bytes']=shutil.disk_usage(root).free
    return totals

def evict(job):
    freed=0;removed=0;skipped=0
    for root,files,meta,video,export in list(caches(job)):
        # Verify both the source and the finished output before touching any cache.
        if digest(video)!=export['sha256'] or digest(files[0])!=meta.get('sha256'):skipped+=1;continue
        size=sum(p.stat().st_size for p in files);stage=Path(tempfile.mkdtemp(prefix='.evict-',dir=root));moved=[]
        try:
            for p in files:
                p.replace(stage/p.name);moved.append(p)
        except OSError:
            for p in reversed(moved):(stage/p.name).replace(p)
            stage.rmdir();raise
        # Only the explicitly identified source files are removed. Never recurse through job data.
        for p in moved:(stage/p.name).unlink()
        stage.rmdir();freed+=size;removed+=1
    return dict(freed_bytes=freed,removed=removed,skipped=skipped)
