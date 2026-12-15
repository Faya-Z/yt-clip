"""Persistent local HD authorization and verified, collision-safe export copies."""
from pathlib import Path
import os,shutil,tempfile
import review_v73 as review
CAP=192

def authorized(root):
    try:
        data=review.read(Path(root)/'Web_Runtime'/'export_preferences.json')
        return data.get('schema')==1 and data.get('selected_hd_authorized') is True
    except (OSError,ValueError,TypeError,AttributeError):return False

def set_authorized(root,enabled):
    if type(enabled) is not bool:raise ValueError('Invalid HD preference')
    review.cloud.atomic_json(Path(root)/'Web_Runtime'/'export_preferences.json',dict(schema=1,selected_hd_authorized=enabled))
    return enabled

def save_copy(job,page,cid,res,source,record):
    job=Path(job).resolve();source=review.inside(Path(source),job)
    digest=record['sha256']
    if review.batch.sha(source)!=digest:raise ValueError('Verified export changed before saving')
    out=review.inside(job/'Exports',job);out.mkdir(exist_ok=True)
    target=review.inside(out/f'{job.name}_{page}_{cid}_{res}p_{digest[:12]}.mp4',job)
    if target.exists():
        if review.batch.sha(target)!=digest:raise ValueError('Existing output file differs; not overwriting')
        return target
    fd,tmp=tempfile.mkstemp(prefix='.export-',suffix='.tmp',dir=out);os.close(fd)
    try:
        shutil.copyfile(source,tmp)
        if review.batch.sha(Path(tmp))!=digest:raise ValueError('Output copy failed verification')
        if os.name=='nt':os.rename(tmp,target)
        else:os.link(tmp,target);os.unlink(tmp)
    finally:Path(tmp).unlink(missing_ok=True)
    return target
