"""Local, explicit posting receipts, separate from mutable job data."""
from pathlib import Path
import datetime as dt
import re
import cloud_editor as cloud
import review_v73 as human


def location(root, video):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{11}',video):
        raise ValueError('Invalid replay')
    path=Path(root).resolve()/'Job_Feedback'/'Published'/(video+'.json')
    if path.resolve()!=path:
        raise ValueError('Linked publication history')
    return path


def history(root, video):
    path=location(root,video)
    if not path.exists():return []
    doc=human.read(path)
    if doc.get('video')!=video or doc.get('schema')!=1 or not isinstance(doc.get('posts'),list):
        raise ValueError('Invalid publication history')
    for r in doc['posts']:
        if not isinstance(r,dict) or not all(type(r.get(k)) is int for k in ('start_ms','end_ms')) or not 0<=r['start_ms']<r['end_ms'] or not isinstance(r.get('key'),str) or not isinstance(r.get('date'),str):
            raise ValueError('Invalid publication record')
    return doc['posts']


def match(posts,key,a,b):
    for r in reversed(posts):
        if r['key']==key:return dict(own=True,date=r['date'])
    for r in reversed(posts):
        left,right=r['start_ms'],r['end_ms']
        overlap=min(b,right)-max(a,left)
        if overlap>=.8*max(b-a,right-left):
            return dict(own=False,date=r['date'])
    return None


def mark(root,job,page,cid,value):
    if type(value) is not bool:raise ValueError('Choose posted or unposted')
    folder,m,c=human.lookup(job,page,cid,verify=True)
    key='/'.join((job.name,page,cid))
    video=m['video_id']
    rows=history(root,video)
    if value:
        if any(r['key']==key for r in rows):return
        saved=human.state(folder,c)['review']
        if not saved or saved.get('status')!='approved':
            raise ValueError('Approve the clip before marking it posted.')
        rows.append(dict(key=key,start_ms=saved['start_ms'],end_ms=saved['end_ms'],
                         date=dt.date.today().isoformat()))
    else:
        rows=[r for r in rows if r['key']!=key]
    path=location(root,video)
    path.parent.mkdir(parents=True,exist_ok=True)
    cloud.atomic_json(path,dict(schema=1,video=video,posts=rows))


def summary(root):
    directory=location(root,'abcdefghijk').parent
    result=[]
    for p in directory.glob('*.json'):
        if re.fullmatch(r'[a-zA-Z0-9_-]{11}',p.stem):
            result.extend(dict(row,video=p.stem) for row in history(root,p.stem))
    return sorted(result,key=lambda row:row['date'],reverse=True)


def forget(root,video,key):
    rows=history(root,video)
    if not any(r['key']==key for r in rows):raise ValueError('Publication entry missing')
    cloud.atomic_json(location(root,video),dict(schema=1,video=video,posts=[r for r in rows if r['key']!=key]))
