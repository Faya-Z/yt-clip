"""Short cold open from the same interval, followed by the uninterrupted cut."""
import math,re
from streamcut_styles import select

LENGTH=1500


def suggestion(clip):
    p=clip.get('payoff')
    if type(p) not in (float,int) or not math.isfinite(p):return None
    kind=select(clip)[0]
    if kind=='Sincere moments':return None
    a,b=round(clip['start']*1000),round(clip['end']*1000)
    start=round(p*1000)+150
    if start<a+6000 or start+LENGTH>b:return None
    return dict(start=start,recommended=kind in ('Comic reversal','Physical challenges','Game stakes')
                and re.search(r'\b(?:reaction|reacts?|screams?|laughs?|celebrates?|stunned|shocked|disbelief|cheers?|yells?)\b',
                             str(clip.get('title',''))+' '+str(clip.get('event_anchor','')),re.I) is not None
                and start-a>=12000 and b-a+LENGTH<=100000 and not clip.get('internal_skips'))


def validate(clip,choice,start):
    hint=suggestion(clip)
    if (type(start) is not int or not hint or hint['start']!=start or choice.get('style')!='v3'
            or choice.get('skips') or start<choice['start_ms']+6000
            or start+LENGTH>choice['end_ms'] or choice['end_ms']-choice['start_ms']+LENGTH>100000):
        raise ValueError('Turn off the reaction opener or choose a continuous cut including the reaction, up to 98.5 seconds.')
    choice['reaction_ms']=start


def captions(data,choice):
    if not data or not choice.get('reaction_ms'):return data
    offset=choice['reaction_ms']-choice['start_ms']
    opening=[]
    for c in data['cues']:
        x,y=max(0,c['start_ms']-offset),min(LENGTH,c['end_ms']-offset)
        if y-x>=180:opening.append(dict(c,start_ms=x,end_ms=y))
    return dict(data,cues=opening+[dict(c,start_ms=c['start_ms']+LENGTH,end_ms=c['end_ms']+LENGTH) for c in data['cues']])
