"""Development-only discovery benchmark: measure coverage, never claim clip approval.
A hit at the midpoint is weaker evidence than covering the original watched interval.
"""
from pathlib import Path
import json
import math
import re
import collections
import auto_research as ar
import focus_review as focus
import benchmark_research as bench
import coverage_v42 as cov

ROOT=Path(__file__).resolve().parent
STOP=set('the a an and of to in for at is are was were be been being it this that those these i me my you your he him his she her we us our they them their what which when why where how yes yeah no oh okay ok right well so really very just like bro chat man uh um gonna got get do did does doing not all can could would should will from with as on by here there one two three thanks thank please come go know want let s'.split())
ACTION=re.compile(r'\b(?:caught|catch|fell|fall|jump(?:ed|ing)?|flip(?:ped|ping)?|hit|beat|won|lost|dropped|broke|break|crash(?:ed)?|drift(?:ed|ing)?|kiss(?:ed)?|marry|married|arrest(?:ed)?|prank|trick(?:ed)?|lied|scared|shark|race|fight|challeng\w*|stole|grab(?:bed)?|throw|threw|dance|danc\w*|fail(?:ed)?|succeed(?:ed)?|subscrib\w*|recogniz\w*|recognis\w*|surpris\w*)\b',re.I)


def lexical_leads(saved):
    """Independent retrieval signal, not a humour classifier.

    Rare non-filler words around concrete actions may expose quieter events.
    Operates only on source text, with no stream names or labelled timestamps.
    """
    lines,fragmented=ar.lines_for(saved.get('words',[]))
    if fragmented or not lines: return []
    words=[set(re.findall(r"[a-z]+",l['text'].casefold()))-STOP for l in lines]
    df=collections.Counter(w for row in words for w in row)
    N=len(lines); duration=saved['duration']; ranked=[]
    for i,line in enumerate(lines):
        if not ACTION.search(line['text']):continue
        a=max(0,line['start']-9);b=min(duration,a+42)
        if b-a<8:continue
        context=set().union(*words[max(0,i-2):i+4])
        rare=sorted((min(5,math.log1p(N/(1+df[w]))) for w in context if len(w)>=4),reverse=True)
        reaction=any(ar.REACTION.search(ar.compact(r['text'])) for r in lines[i:min(N,i+8)] if r['start']<=line['end']+20)
        score=sum(rare[:5])/5+0.7*reaction
        ranked.append(dict(start=a,end=b,peak=line['start'],strength=score,via='concrete_language'))
    ranked.sort(key=lambda x:(-x['strength'],x['peak']))
    kept=[]
    for r in ranked:
        if all(abs(r['peak']-k['peak'])>=35 for k in kept):kept.append(r)
    return kept


def experimental(saved):
    """Interleave established evidence with an independent concrete-language queue.
    Every fourth slot is reserved for a lexical lead, if available. No replacement
    of the validated baseline until the development benchmark supports it.
    """
    old=focus.rank(saved);new=lexical_leads(saved);out=[];seen=[]
    for i in range(max(math.ceil(len(old)/3),len(new))):
        for r in old[i*3:i*3+3]+new[i:i+1]:
            if any(abs(r['peak']-x)<24 for x in seen):continue
            out.append(r);seen.append(r['peak'])
    return out


def measures(rows,labels,budget):
    selected=[];ranges=[]
    for r in rows:
        trial=cov.merge(ranges+[(r['start'],r['end'])])
        if cov.coverage(trial)<=budget:
            selected.append(r);ranges=trial
    midpoint=[];coverage80=[];full=[];negative=[];details=[]
    for l in labels:
        a,b=l['start'],l['end']; t=(a+b)/2
        overlap=cov.coverage([(max(a,x),min(b,y)) for x,y in ranges]);fraction=overlap/(b-a)
        hit=any(x<=t<=y for x,y in ranges)
        if l['positive']:
            if hit:midpoint.append(l['name'])
            if fraction>=.8:coverage80.append(l['name'])
            if fraction>=1-1e-8:full.append(l['name'])
        elif hit:negative.append(l['name'])
        details.append(dict(name=l['name'],positive=l['positive'],midpoint=hit,covered_fraction=round(fraction,4)))
    return dict(seconds=round(cov.coverage(ranges),3),windows=len(selected),midpoint=midpoint,coverage80=coverage80,full=full,known_rejected_midpoint=negative,details=details)


def run():
    data=ROOT/'research_data';fresh=ROOT/'research_v4'/'sources'/'StreamCut_Signals_MAkZ9PbEpWI.zip'
    out=[]
    for p in sorted(data.glob('StreamCut_Signals_*.zip'))+[fresh]:
        saved=ar.load(p);ratings=bench.labels(data/f'StreamCut_feedback_{saved["id"]}.json')
        methods={'V3':ar.hybrid(saved)[0],'V4':focus.rank(saved),'experimental_concrete_language':experimental(saved),
                 'context90':[r|dict(start=max(0,r['peak']-45),end=min(saved['duration'],r['peak']+45)) for r in focus.rank(saved)]}
        out.append(dict(source=str(p.relative_to(ROOT)),known_positive=sum(r['positive'] for r in ratings),budgets={str(b):{k:measures(v,ratings,b) for k,v in methods.items()} for b in (900,1800,3600)}))
    return dict(method='Retrospective discovery coverage only; no independent holdout; unlabelled time unknown; positive includes conditional',sources=out)

if __name__=='__main__':
    result=run();target=ROOT/'research_v43'/'development_benchmark.json';target.parent.mkdir(exist_ok=True);target.write_text(json.dumps(result,indent=2),encoding='utf-8')
    for s in result['sources']:
        print(s['source'])
        for b,rows in s['budgets'].items(): print(b,[(k,len(v['midpoint']),len(v['coverage80']),len(v['full'])) for k,v in rows.items()])
