"""Persist explicitly approved bulk choices; resume only unchanged unfinished approvals."""
from pathlib import Path
import review_v73 as review
import hashlib,json

def path(job):return Path(job)/'bulk_export_v84.json'
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def new(job,pairs,destination):
    items=[]
    for pg,cid in pairs:
        folder,_,c=review.lookup(job,pg,cid)
        approved=review.state(folder,c)['review']
        if not approved or approved.get('status')!='approved':raise ValueError('Invalid saved bulk approval')
        items.append(dict(page=pg,clip_id=cid,approval=digest(approved),status='pending'))
    doc=dict(schema=1,items=items,destination=str(destination) if destination else None)
    review.cloud.atomic_json(path(job),doc);return doc

def load(job):
    p=path(job)
    if not p.is_file():return None
    if p.is_symlink() or p.stat().st_size>200000:raise ValueError('Invalid saved export queue')
    doc=review.read(p)
    if doc.get('schema')!=1 or not isinstance(doc.get('items'),list) or not 1<=len(doc['items'])<=20:raise ValueError('Invalid saved export queue')
    seen=set()
    for item in doc['items']:
        if not isinstance(item,dict) or not isinstance(item.get('page'),str) or not review.PAGE.fullmatch(item['page']) or not isinstance(item.get('clip_id'),str) or not review.CID.fullmatch(item['clip_id']) or not isinstance(item.get('approval'),str) or not review.SHA.fullmatch(item['approval']) or item.get('status') not in ('pending','complete','failed'):raise ValueError('Invalid saved export item')
        key=(item['page'],item['clip_id'])
        if key in seen:raise ValueError('Repeated saved export item')
        seen.add(key)
    return doc

def remaining(job,doc):
    pairs=[]
    for i in doc['items']:
        if i['status']=='complete':continue
        folder,_,c=review.lookup(job,i['page'],i['clip_id'])
        choice=review.state(folder,c)['review']
        if not choice or choice.get('status')!='approved' or digest(choice)!=i['approval']:raise ValueError('An unfinished approval changed. Select clips again to export the new choices.')
        pairs.append((i['page'],i['clip_id']))
    return pairs

def mark(job,doc,pg,cid,result):
    i=next(x for x in doc['items'] if (x['page'],x['clip_id'])==(pg,cid))
    i.update(status='complete' if result.get('status')=='complete' and result.get('download_path') else 'failed')
    review.cloud.atomic_json(path(job),doc)
