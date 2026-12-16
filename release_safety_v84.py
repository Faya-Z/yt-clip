"""Small release safeguards. No semantic guessing, cache eviction or AI calls."""
from pathlib import Path
import os,re,time,shutil
import storage_v65 as storage
import review_v73 as review


def exact_duplicates(cuts):
    """Only merge unmistakable same-anchor, near-identical-payoff new proposals.
    Do not infer that two neighbouring events or similar topics are duplicates.
    Prefer the fully supported, complete reaction, then more complete context.
    """
    kept=[];rejected=[]
    def anchor(c):return ' '.join(re.findall(r'\w+',c.get('event_anchor','').casefold()))
    def duplicate(a,b):
        return (a.get('editorial_version') in ('v84','v86','v90') and b.get('editorial_version') in ('v84','v86','v90') and bool(anchor(a)) and anchor(a)==anchor(b) and abs(a['payoff']-b['payoff'])<=2 and max(0,min(a['end'],b['end'])-max(a['start'],b['start']))>=.85*min(a['end']-a['start'],b['end']-b['start']))
    def score(c):
        r=c.get('boundary_review',{});return (r.get('uncertainty')=='none',r.get('reaction_end',c['payoff']),len(set(c.get('frame_refs',[]))),-abs(c['end']-r.get('reaction_end',c['end'])))
    for c in cuts:
        matches=[i for i,k in enumerate(kept) if duplicate(c,k)]
        if not matches:kept.append(c);continue
        i=matches[0];prior=kept[i];winner,loser=(c,prior) if score(c)>score(prior) else (prior,c)
        kept[i]=winner;rejected.append(dict(clip_id=loser['clip_id'],outcome='reject',reason='Duplicate edit of the same anchored payoff; retained '+winner['clip_id']))
    return kept,rejected


def cleanup_job(job,*,now=None):
    """Caller holds job lock. Only uncommitted renderer temps, older than a day.
    Never remove source, request receipts, delivered files, committed exports or unknown paths.
    """
    job=Path(job).resolve();now=time.time() if now is None else now;removed=[]
    def old(p):return now-p.stat().st_mtime>=86400
    def safe_tree(p):
        if not storage.safe_dir(p,job) or not old(p):return False
        for child in p.iterdir():
            if child.name=='result':
                if not storage.safe_dir(child,job) or not old(child):return False
                if any(x.name not in ('video.mp4','export.json') or not storage.regular(x,job) or not old(x) for x in child.iterdir()):return False
            elif child.name not in ('headline.png','subtitles.ass') or not storage.regular(child,job) or not old(child):return False
        return True
    for p in job.glob('page_*/review_hd/c*/[a-f0-9]*/.v3-*'):
        try:
            if not storage.PAGE.fullmatch(p.parents[3].name) or not storage.CLIP.fullmatch(p.parents[1].name) or not re.fullmatch('[a-f0-9]{24}',p.parent.name) or not re.fullmatch(r'\.v3-[a-z0-9_]{8}',p.name):continue
            if any(not storage.safe_dir(parent,job) for parent in p.parents if parent!=job and parent.is_relative_to(job)):continue
            if safe_tree(p):shutil.rmtree(p);removed.append(str(p.relative_to(job)))
        except OSError:continue
    archive=job/'Exports'
    if storage.safe_dir(archive,job):
        for p in archive.glob('.export-*.tmp'):
            try:
                if re.fullmatch(r'\.export-[a-z0-9_]{8}\.tmp',p.name) and storage.regular(p,job) and old(p):p.unlink();removed.append(str(p.relative_to(job)))
            except OSError:continue
    return removed


def correction(data,other):
    """Tiny spelling-only repair when a creator track corroborates the auto track.
    No guessing missing words, dialogue, names, speech ownership or translation.
    """
    if not data or not other or data.get('translated_lines') or other.get('translated_lines'):return data
    a=data.get('source_label','');b=other.get('source_label','')
    if not a.startswith('YouTube auto captions · ') or not b.startswith('Creator captions · '):return data
    if a.split(' · ')[-1].removesuffix('-orig')!=b.split(' · ')[-1].removesuffix('-orig'):return data
    def one_edit(x,y):
        if not re.fullmatch('[a-z]{3,}',x) or not re.fullmatch('[a-z]{3,}',y):return False
        if len(x)==len(y):return sum(i!=j for i,j in zip(x,y))==1 or any(x[:i]+x[i+1]+x[i]+x[i+2:]==y for i in range(len(x)-1))
        if abs(len(x)-len(y))!=1:return False
        if len(x)>len(y):x,y=y,x
        return any(y[:i]+y[i+1:]==x for i in range(len(y)))
    out=[];count=0
    for c in data['cues']:
        # Only exact phrase-size matches and one tiny edit; no ambiguous alternatives.
        options=[];words=c['text'].split()
        if len(words)>=5:
            for o in other['cues']:
                if abs(c['start_ms']-o['start_ms'])>350 or abs(c['end_ms']-o['end_ms'])>350:continue
                alt=o['text'].split()
                if len(alt)!=len(words):continue
                diff=[i for i,(x,y) in enumerate(zip(words,alt)) if x.casefold()!=y.casefold()]
                if len(diff)==1 and one_edit(words[diff[0]],alt[diff[0]]):
                    # Only common obvious typo forms; never replace a valid word with a different word.
                    typos={'recieve':'receive','definately':'definitely','seperate':'separate','occured':'occurred','becuase':'because','teh':'the','thier':'their','woudl':'would','freind':'friend'}
                    if typos.get(words[diff[0]])==alt[diff[0]]:
                        corrected=words.copy();corrected[diff[0]]=alt[diff[0]];options.append(' '.join(corrected))
        if len(set(options))==1:
            out.append(dict(c,text=options[0]));count+=1
        else:out.append(c)
    return dict(data,cues=out,timing=data['timing']+'; corroborated spelling correction') if count else data
