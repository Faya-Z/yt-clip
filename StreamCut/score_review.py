"""Keep ratings downstream of selection. Count conditional approvals separately."""
import argparse
import json
import math
from collections import Counter
import chatgpt_research as cr

CHOICES=('strong','acceptable','caption-dependent','reject','unreviewed')


def score(blank,result):
    for key in ('video_id','package_id','plan_sha256'):
        if blank[key]!=result.get(key):
            raise ValueError('wrong review')
    if blank.get('review_id') != result.get('review_id'):
        raise ValueError('different review version')
    if len(result['ratings'])!=len(blank['ratings']):
        raise ValueError('incomplete rating sheet')
    counts=Counter()
    corrections=0
    captions=Counter()
    for base,r in zip(blank['ratings'],result['ratings']):
        if any(base[k]!=r.get(k) for k in ('id','start','end','event','tiktok_captions')):
            raise ValueError('different clip or changed order')
        if 'review_id' in blank:
            if any(base[k]!=r.get(k) for k in ('available','original','clip_id')):
                raise ValueError('different footage bounds')
            if any(r.get(k) is not None and type(r[k])!=bool for k in ('hook_ok','payoff_ok')):
                raise ValueError('expected yes, no or unknown')
            if any(not isinstance(r.get(k,''),str) or len(r.get(k,''))>limit for k,limit in [('notes',1000),('custom_caption',250)]):
                raise ValueError('invalid review text')
        if r['rating'] not in CHOICES:
            raise ValueError('unknown rating')
        counts[r['rating']]+=1
        if r.get('preferred_caption') is not None:
            choice=r['preferred_caption']
            if type(choice)!=int or not 1<=choice<=5:
                raise ValueError('invalid caption number')
            captions[choice]+=1
        if r.get('corrected_start') is not None or r.get('corrected_end') is not None:
            a,b=(r['corrected_'+k] if r.get('corrected_'+k) is not None else r[k] for k in ('start','end'))
            lo,hi=base['available'] if 'review_id' in blank else (max(0,r['start']-15),r['end']+15)
            if (not all(type(x) in (int,float) and math.isfinite(x) for x in (a,b)) or
                not lo<=a<b<=hi or ('review_id' in blank and not 8<=round(b-a,6)<=90)):
                raise ValueError('timing outside requested footage')
            corrections+=1
    n=sum(counts.values())
    rated=n-counts['unreviewed']
    good=counts['strong']+counts['acceptable']
    return dict(total=n,rated=rated,counts={k:counts[k] for k in CHOICES},
                worth_considering=good,rate_among_rated=round(good/rated,4) if rated else None,
                fraction_including_conditional=round((good+counts['caption-dependent'])/rated,4) if rated else None,
                all_rated=bool(n and rated==n),timing_changes=corrections,preferred_caption_numbers=dict(captions),
                automatic_integration=False)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('template')
    p.add_argument('response')
    args=p.parse_args()
    print(json.dumps(score(cr.read(args.template),cr.read(args.response)),indent=2))
