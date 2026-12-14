"""Auditable editorial caption shortlist. No model calls or automatic comedy score."""
from __future__ import annotations
import hashlib, json, re, unicodedata
from pathlib import Path

POLICY = '''After approving an actual clip, brainstorm 20–30 short captions independently. Be a TikTok clip account, not a marketing team: funny, unhinged, playful disrespect/roasting, absurd comparisons, spicy opinions, curiosity, clickbait and playful ragebait when they genuinely fit. A joke or exaggerated opinion can provoke disagreement; never invent an event/result, present a harmful false allegation as fact, or target protected traits. Use emojis and capitals naturally: all five can contain the same emoji if it works, and none is also fine. No emoji quota, required opener, or fixed stylistic slots. Re-read the pool and remove generic descriptions, filler, repeated punchlines, weak references and forced jokes. Select five genuinely competitive, distinct angles; order the best first, and replace weak alternatives instead of padding. Record a brief reason each selected caption works and an event anchor supporting it. No user approval until user rates. Automated checks are structural, not a humour or truth detector.'''

def normal(text):
    # Ignore emoji, case and punctuation when detecting duplicate wording.
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',text).casefold()))

def validate(doc):
    if doc.get('schema')!=1 or not isinstance(doc.get('clip_id'),str) or not doc['clip_id'].strip():raise ValueError('invalid caption review identity')
    if not isinstance(doc.get('event_anchor'),str) or not doc['event_anchor'].strip():raise ValueError('event anchor required')
    pool=doc.get('pool');selected=doc.get('selected')
    if not isinstance(pool,list) or not 20<=len(pool)<=30:raise ValueError('brainstorm 20–30 options')
    if any(not isinstance(c,str) or not 5<=len(c.strip())<=140 or '\n' in c or not normal(c) for c in pool):raise ValueError('invalid caption text')
    if not isinstance(selected,list) or len(selected)!=5:raise ValueError('select exactly five options')
    indices=[]
    for item in selected:
        if not isinstance(item,dict) or type(item.get('index')) is not int or not 0<=item['index']<len(pool):raise ValueError('invalid selected index')
        if not isinstance(item.get('reason'),str) or not item['reason'].strip():raise ValueError('editorial reason required')
        indices.append(item['index'])
    options=[pool[i] for i in indices]
    if len(set(indices))!=5 or len({normal(c) for c in options})!=5:raise ValueError('duplicate selected captions')
    if doc.get('editorial_review')!='proposed':raise ValueError('do not imply user approval')
    # Advisory only: lexical resemblance can be a useful check, not a comedy score.
    flags=[]
    for i,a in enumerate(options):
        aa=set(normal(a).split())
        for j,b in enumerate(options[:i]):
            bb=set(normal(b).split());ratio=len(aa&bb)/len(aa|bb)
            if ratio>=.72:flags.append(dict(pair=[j,i],flag='similar_wording'))
    return dict(clip_id=doc['clip_id'],captions=options,pool_size=len(pool),flags=flags,
                pool_sha256=hashlib.sha256(json.dumps(doc,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
                user_approved=False,humour_score=None,note='Editorial proposals; no emoji quota or automatic humour/factual validation.')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('review',type=Path);a=p.parse_args()
    print(json.dumps(validate(json.loads(a.review.read_text('utf-8-sig'))),indent=2,ensure_ascii=False))
