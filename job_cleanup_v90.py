"""Safe cleanup of completed, genuinely empty replay jobs. Fail closed."""
import json, os, re, shutil, uuid
from pathlib import Path
import rejection_v85 as rejection
import feedback_v80 as feedback
import review_v73 as review
import bulk_recovery_v84 as bulk

JOB=re.compile(r'[A-Za-z0-9_-]{11}(?:-[A-Za-z0-9_-]{1,40})?\Z')

def linked(p):
    return p.is_symlink() or getattr(p,'is_junction',lambda:False)() or bool(getattr(p.lstat(),'st_file_attributes',0)&0x400)

def inspect(job):
    """Return deletion plan or None. A missing preview is not a rejection."""
    try:
        if not JOB.fullmatch(job.name) or not job.is_dir() or linked(job):return None
        status=json.loads((job/'status.json').read_text('utf-8-sig'))
        if status.get('status') not in ('no_media_candidates','previews_ready','previews_ready_with_deferred_leads'):return None
        # A terminal legacy run may have optional deferred leads, no adaptive flag,
        # and no preview manifest at all. A completed discovery with zero proposals
        # is eligible: the user does not want to retain optional future work.
        discovery=status.get('discovery')
        complete_discovery=isinstance(discovery,dict) and discovery.get('review_complete') is True
        empty_terminal=type(status.get('previews')) is int and status['previews']==0 and complete_discovery
        if not empty_terminal and not complete_discovery:
            if status.get('status')=='previews_ready_with_deferred_leads' and status.get('adaptive_complete') is not True:return None
            if any(status.get(k,0) for k in ('adaptive_pending','adaptive_unassessed','adaptive_over_budget')):return None
        # Avoid walking large active libraries every idle sweep when a surviving proposal is known.
        for mf in job.glob('page_*/previews/manifest.json'):
            if linked(mf) or linked(mf.parent) or linked(mf.parent.parent):return None
            m=json.loads(mf.read_text('utf-8-sig'))
            if not isinstance(m.get('clips'),list) or any(not (rejection.rejected(mf.parent.parent,c) or review.deleted(mf.parent.parent,c)) for c in m['clips']):return None
        queue=bulk.load(job)
        if queue:return None # Even a completed queue may refer to archived exports.
        size=0;rejects=[];count=0;manifests=0
        for base,dirs,files in os.walk(job,followlinks=False,onerror=lambda e: (_ for _ in ()).throw(e)):
            root=Path(base)
            for name in dirs+files:
                p=root/name
                if linked(p):return None
            for name in files:
                p=root/name;rel=p.relative_to(job);parts=rel.parts
                if not p.is_file():return None
                size+=p.stat().st_size
                # Protect delivered or undelivered outputs, even with missing metadata.
                if any(x.lower() in ('exports','human_exports','review_hd','production') for x in parts):return None
                if name.lower() in ('export.json','video.mp4') and 'previews' not in parts:return None
                # No manifest must not mean no surviving preview. Protect orphaned
                # media and unfamiliar historical preview layouts.
                if empty_terminal and 'previews' in parts and p.suffix.lower() in ('.mp4','.webm','.mov','.mkv'):return None
                if 'previews' in parts and not (len(parts)>=3 and re.fullmatch(r'page_[0-9]{3,4}',parts[0]) and parts[1]=='previews' and (job/parts[0]/'previews'/'manifest.json').is_file()):return None
                if len(parts)==3 and re.fullmatch(r'page_[0-9]{3,4}',parts[0]) and parts[1:] == ('previews','manifest.json'):
                    manifests+=1;m=json.loads(p.read_text('utf-8-sig'))
                    if m.get('video_id')!=job.name[:11] or not isinstance(m.get('clips'),list):return None
                    for c in m['clips']:
                        count+=1
                        if review.deleted(root.parent,c):
                            if review.read(review.deleted_path(root.parent,c)).get('pending') is not False:return None
                            continue
                        if not rejection.rejected(root.parent,c):return None
                        rejects.append({'page':parts[0],'clip_id':c['clip_id'],'title':c.get('title'),'captions':c.get('captions',[]),'start':c.get('start'),'end':c.get('end')})
        if type(status.get('previews')) is not int or status['previews']<0 or status['previews']!=count:return None
        if not manifests and status['status']!='no_media_candidates' and not empty_terminal:return None
        return {'id':job.name,'bytes':size,'rejected':rejects,'feedback':feedback.bundle(job)}
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return None

def archive_and_remove(job,plan,archive,trash):
    """Keep tiny rejection/feedback record, isolate job then remove its files."""
    for folder in (archive,trash):
        folder.mkdir(exist_ok=True)
        if linked(folder) or not folder.is_dir():raise OSError('Unsafe cleanup folder')
    suffix=uuid.uuid4().hex
    review.cloud.atomic_json(archive/(job.name+'-'+suffix+'.json'),{'schema':1,'job':job.name,'rejected':plan['rejected'],'feedback':plan['feedback']})
    target=trash/(job.name+'-'+suffix)
    job.rename(target)
    try:shutil.rmtree(target)
    except OSError:return False # Isolated folder retained, report incomplete reclamation.
    return True
