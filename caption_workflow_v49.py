"""Auditable editorial caption shortlist. No model calls or automatic comedy score."""
from __future__ import annotations
import hashlib, json, re, unicodedata
from pathlib import Path
import editorial_policy_v79 as policy

POLICY = '''After approving an actual clip, brainstorm 20–30 short captions independently. Be a TikTok clip account, not a marketing team: funny, unhinged, playful disrespect/roasting, absurd comparisons, spicy opinions, curiosity, clickbait and playful ragebait when they genuinely fit. A joke or exaggerated opinion can provoke disagreement; never invent an event/result, present a harmful false allegation as fact, or target protected traits. Use emojis and capitals naturally: all five can contain the same emoji if it works, and none is also fine. No emoji quota, required opener, or fixed stylistic slots. Re-read the pool and remove generic descriptions, filler, repeated punchlines, weak references and forced jokes. Select five genuinely competitive, distinct angles; order the best first, and replace weak alternatives instead of padding. Record a brief reason each selected caption works and an event anchor supporting it. No user approval until user rates. Automated checks are structural, not a humour or truth detector.'''

# Fresh editorial requests only. The legacy policy above is part of historical
# request fingerprints. Never alter historical caption selections on reopen.
POLICY_V77 = """Brainstorm 20–30 distinct, short captions only AFTER the clip passes the entertainment test. Write like a funny, informal TikTok clipping page reacting to the moment, not a documentary narrator, an editor describing the framing, or a polished comedy writer. The user disliked the restrained captions on the live wedding/basketball stream. Prefer natural internet speech, event-specific playful roasting, exaggerated reactions, absurd comparisons and occasional slang or mild profanity if it actually improves the joke. A cheeky opinion is fine; don't invent dialogue, relationships, events, allegations or target protected traits. At least three of the FIVE shortlisted options MUST use a contextually appropriate emoji (e.g. 😭, 💀, 🙏, or another fitting emoji); include enough genuinely funny emoji-bearing ideas in the initial pool to make that easy. Do not mechanically attach an emoji to a bland caption. Select the funniest five, not the five easiest to explain; keep the best first. Each must offer a different angle, and sound like something someone might spontaneously post. Prefer concise, readable wording. Avoid generic commentary, gift-bag/camera-operator observations that do not themselves add a joke, formal analogies, filler, and repeated stock phrases. Do not overcorrect by banning 'bro' or common TikTok slang; use it when natural. Check the selected five against the emoji requirement, specificity, variety and genuine humour before returning the SAME response. In caption_pool include emoji_reserves: up to three additional ranked, genuinely competitive emoji-bearing ideas from the same pool, each with index and reason, distinct from all selected options. These are a local fallback only if your selected five accidentally miss the emoji requirement; never nominate weak filler as a reserve. Never claim user approval or verified viral performance. No extra generation request."""

def has_emoji(text):
    # Common pictographic emoji ranges, sufficient for the intended captions.
    return bool(re.search(r'[\U0001f300-\U0001faff\u2600-\u27bf]',text))

def emoji_count(options):
    return sum(has_emoji(c) for c in options)

def normal(text):
    # Ignore emoji, case and punctuation when detecting duplicate wording.
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',text).casefold()))

def validate(doc,*,v79=False,v80=False):
    if v80:
        import editorial_policy_v80 as policy80
        v79=True
        rejected_examples=policy.REJECTED+tuple(c for _,c in policy80.LIVE_NEGATIVE)
    else:rejected_examples=policy.REJECTED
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
    # V7.7 optional model-vetted reserves are used only to correct the emoji
    # count, never to rewrite a joke or invent a caption. Keep the best option
    # first wherever possible, preserve original receipt and old documents.
    reserves=doc.get('emoji_reserves',[])
    if not v79 and emoji_count(options)<3 and isinstance(reserves,list):
        occupied=set(indices);words={normal(t) for t in options}
        for item in reserves[:3]:
            if emoji_count(options)>=3:break
            if not isinstance(item,dict):continue
            idx=item.get('index');reason=item.get('reason')
            if type(idx) is not int or not 0<=idx<len(pool) or idx in occupied or not isinstance(reason,str) or not reason.strip():continue
            candidate=pool[idx]
            if not has_emoji(candidate) or normal(candidate) in words:continue
            pos=next((j for j in range(4,-1,-1) if not has_emoji(options[j])),None)
            if pos is None:break
            options[pos]=candidate;occupied.add(idx);words.add(normal(candidate))
    if v79:
        options=[policy.censor(c) for c in options]
        if len({normal(c) for c in options})!=5:raise ValueError('duplicate selected captions')
        # Use only alternatives the model explicitly nominated as competitive
        # in the SAME response. Never generate another joke or silently pick
        # an unvetted brainstorm idea. Fix known rejected examples first.
        rejected={normal(policy.censor(c)) for c in rejected_examples}
        occupied=set(indices);words={normal(t) for t in options}
        for item in reserves[:3] if isinstance(reserves,list) else []:
            if not isinstance(item,dict):continue
            idx=item.get('index');reason=item.get('reason')
            if type(idx) is not int or not 0<=idx<len(pool) or idx in occupied or not isinstance(reason,str) or not reason.strip():continue
            candidate=policy.censor(pool[idx]);norm=normal(candidate)
            if not has_emoji(candidate) or norm in rejected or norm in words:continue
            pos=next((j for j in range(4,-1,-1) if normal(options[j]) in rejected),None)
            if pos is None and emoji_count(options)<3:pos=next((j for j in range(4,-1,-1) if not has_emoji(options[j])),None)
            if pos is None:break
            options[pos]=candidate;occupied.add(idx);words.add(norm)
    # Advisory only: lexical resemblance can be a useful check, not a comedy score.
    flags=[]
    for i,a in enumerate(options):
        aa=set(normal(a).split())
        for j,b in enumerate(options[:i]):
            bb=set(normal(b).split());ratio=len(aa&bb)/len(aa|bb)
            if ratio>=.72:flags.append(dict(pair=[j,i],flag='similar_wording'))
    if v79:
        rejected={normal(policy.censor(c)) for c in rejected_examples}
        for i,option in enumerate(options):
            if normal(option) in rejected:flags.append(dict(flag='exact_rejected_example',index=i))
        if emoji_count(options)<3:flags.append(dict(flag='insufficient_emoji_options'))
    return dict(clip_id=doc['clip_id'],captions=options,pool_size=len(pool),flags=flags,
                pool_sha256=hashlib.sha256(json.dumps(doc,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
                user_approved=False,humour_score=None,note=('Editorial proposals; target three emoji options; no automatic humour/factual validation.' if v79 else 'Editorial proposals; no emoji quota or automatic humour/factual validation.'))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('review',type=Path);a=p.parse_args()
    print(json.dumps(validate(json.loads(a.review.read_text('utf-8-sig'))),indent=2,ensure_ascii=False))
