"""Conservative, bounded cut ranges. Absolute milliseconds for review; source seconds for proposals."""
import math

def valid_ms(rows,a,b,*,minimum=1000):
    if not isinstance(rows,list) or len(rows)>3:raise ValueError('At most three internal cuts')
    out=[];last=a
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Invalid internal cut')
        x,y=row.get('start_ms'),row.get('end_ms')
        if type(x) is not int or type(y) is not int or not last+500<=x<y<=b-500 or not 700<=y-x<=6000:raise ValueError('Internal cuts must be ordered, 0.7–6s, inside the cut')
        out.append(dict(start_ms=x,end_ms=y));last=y
    if not minimum<=b-a-sum(r['end_ms']-r['start_ms'] for r in out)<=100000:raise ValueError('Edited duration outside allowed range')
    return out

def model_skips(d,frames):
    """Optional model advice: unsafe or unsupported skip => retain original footage."""
    try:
        a,b=d['start'],d['end'];rows=d.get('internal_skips',[])
        if not isinstance(rows,list):return []
        if rows and not isinstance(d.get('boundary_review'),dict):return []
        checked=[];protected=[d['hook'],d['payoff']];br=d.get('boundary_review',{})
        protected.extend(br[k] for k in ('essential_start','reaction_end') if k in br)
        for row in rows:
            x,y=row['start'],row['end'];reason=row['reason'];refs=row['frame_refs']
            if not all(type(v) in (int,float) and math.isfinite(v) for v in (x,y)) or not isinstance(reason,str) or not 5<=len(reason)<=300:return []
            if x<d['hook']+.5 or any(x-.25<=t<=y+.25 for t in protected):return []
            if not isinstance(refs,list) or not refs or any(type(i) is not int or i not in frames or not x<=frames[i]<=y for i in refs):return []
            checked.append(dict(start=x,end=y,reason=reason,frame_refs=refs))
        valid_ms([dict(start_ms=round(r['start']*1000),end_ms=round(r['end']*1000)) for r in checked],round(a*1000),round(b*1000),minimum=20000)
        if sum(r['end']-r['start'] for r in checked)>(b-a)*.20:return []
        return checked
    except (KeyError,TypeError,ValueError,AttributeError):return []

def segments(a,b,rows):
    """Return kept absolute intervals, preserving order."""
    rows=valid_ms(rows,a,b);out=[];pos=a
    for r in rows:
        out.append((pos,r['start_ms']));pos=r['end_ms']
    return out+[(pos,b)]

def remap(data,a,b,rows):
    if not data or not rows:return data
    kept=segments(a,b,rows);offset=0;windows=[]
    for x,y in kept:
        windows.append((x,y,offset));offset+=y-x
    out=[]
    for cue in data['cues']:
        # A cue straddling a removed interval must not repeat on both sides.
        # Keep its largest surviving piece only; original word timings are approximate.
        pieces=[]
        for x,y,offset in windows:
            lo=max(x,a+cue['start_ms']);hi=min(y,a+cue['end_ms'])
            if hi-lo>=180:pieces.append((hi-lo,offset+lo-x,offset+hi-x))
        if pieces:
            _,lo,hi=max(pieces,key=lambda v:v[0]);out.append(dict(cue,start_ms=lo,end_ms=hi))
    return dict(data,cues=sorted(out,key=lambda q:q['start_ms']),timing=data['timing']+'; remapped after internal cuts')
