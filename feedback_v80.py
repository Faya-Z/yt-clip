"""Explicit user feedback only, independent of approvals and model proposals."""
from __future__ import annotations
import review_v73 as review
import cloud_editor as cloud


def path(folder,c):return review.inside(folder/'editorial_feedback'/(c['clip_id']+'.json'),folder)

def load(folder,c):
    try:
        doc=review.read(path(folder,c))
        if doc['identity']!=review.identity(c) or doc['captions']!=c['captions']:return None
        return doc
    except (OSError,ValueError,KeyError,TypeError):return None

def save(job,page,cid,data):
    folder,_,c=review.lookup(job,page,cid,verify=True)
    if not isinstance(data,dict):raise ValueError('Invalid feedback')
    rating=data.get('quality');labels=data.get('labels');timing=data.get('timing');notes=data.get('notes','')
    if rating not in ('Unrated','Bad','Mid','Good','Excellent') or timing not in ('Unrated','Good','Slightly early end','Starts too early','Starts too late','Ends too late','Other') or not isinstance(labels,list) or len(labels)!=5 or any(x not in ('unknown','usable','not_usable') for x in labels) or not isinstance(notes,str) or len(notes)>2000:raise ValueError('Invalid rating or caption feedback')
    doc=dict(schema=1,identity=review.identity(c),title=c.get('title'),event_anchor=c.get('event_anchor'),captions=c['captions'],labels=labels,quality=rating,timing=timing,notes=notes)
    cloud.atomic_json(path(folder,c),doc);return doc

def bundle(job):
    job=job.resolve();out=[]
    for mf in sorted(job.glob('page_*/previews/manifest.json')):
        for c in review.read(mf)['clips']:
            f=load(mf.parent.parent,c)
            if f:out.append(dict(page=mf.parent.parent.name,**f))
    return dict(schema=1,job=job.name,feedback=out)
