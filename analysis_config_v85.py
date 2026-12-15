"""Duration-based defaults and evidence-driven adaptive footage expansion."""
from pathlib import Path
import math,json
import cloud_editor as cloud
NAME='auto_analysis_v85.json'

def recommend(duration,batches):
    if not isinstance(duration,(int,float)) or not math.isfinite(duration) or not 0<duration<=86400 or type(batches) is not int or batches<1:raise ValueError('Invalid analysis metadata')
    # Historical pilots: 95 min / 21 attempts; 4h51 / 40 attempts. These
    # are ceilings with reserve, not targets or a claim about plan percentages.
    if duration<1800:r,j,initial,extra=16,24,240,180
    elif duration<=3600:r,j,initial,extra=24,32,360,300
    elif duration<=7200:r,j,initial,extra=24,40,480,360
    elif duration<=14400:r,j,initial,extra=40,64,720,720
    elif duration<=21600:r,j,initial,extra=48,80,900,900
    else:r,j,initial,extra=64,120,1200,1200
    discovery=(batches+1)//2
    r=min(100,max(r,discovery+12));j=min(500,max(j,r,discovery+24))
    return dict(schema=1,requests=r,total=j,seconds=initial,adaptive_seconds=extra)

def load(root):
    f=Path(root)/NAME
    if not f.is_file():return None
    if f.is_symlink() or f.stat().st_size>4096:raise ValueError('Invalid saved automatic analysis configuration')
    d=json.loads(f.read_text('utf-8'))
    if set(d)!={'schema','requests','total','seconds','adaptive_seconds'} or d['schema']!=1 or any(type(d[k]) is not int or not a<=d[k]<=b for k,a,b in [('requests',1,100),('total',1,500),('seconds',60,3600),('adaptive_seconds',60,3600)]):raise ValueError('Invalid saved automatic analysis configuration')
    return d

def configure(root,duration,batches):
    d=load(root)
    if d is None:
        d=recommend(duration,batches);cloud.atomic_json(Path(root)/NAME,d)
    return d

def expanded(cap,duration,initial_used):
    # Same existing hard ceiling and selective retrieval restriction.
    limit=min(3600,max(60,math.floor(duration*.89-initial_used)))
    return max(cap,min(limit,max(cap+120,math.ceil(cap*1.5))))
