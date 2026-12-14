"""Provisional, media-free candidate planning from reduced YouTube signals.

A candidate is a request for footage, never a verified highlight. A budget
limits the current analysis pass, not the eventual number of clips.
"""
from bisect import bisect_left, bisect_right
import math
import moments
import media
import youtube_source as youtube


def plan(saved, budget_seconds=900, lag=3, *, rejected_peaks=(), reviewer=None):
    duration = float(saved['duration'])
    if not math.isfinite(duration) or duration <= 0 or budget_seconds < 0:
        raise ValueError('Invalid duration or analysis budget')
    chat, heat, words = youtube.local_signals(saved, 0, duration, lag)
    speech = sorted(moments.dialogue(words))
    times = [s[0] for s in speech]
    bands = moments.replay_bands(heat)
    leads = []
    def add(t, score, signals):
        if not 0 <= t < duration:
            return
        leads.append(dict(peak=round(t, 2), score=round(score, 4), signals=signals,
                          chapter=next((name for sec,name in reversed(saved.get('chapters', [])) if sec <= t), '')))
    for k, strength, label in moments.audience(chat, duration*media.HZ):
        t = k*3+1.5
        if strength < .57:
            continue
        nearby = speech[bisect_left(times,t-9):bisect_right(times,t+5)]
        # The replay band is coarse support only, not the event timestamp.
        replay = max((v for a,b,v in bands if a<=t<=b), default=0)
        spoken = max((s for _,s,_ in nearby),default=0)
        if spoken < .55 and not replay and strength < .9:
            continue
        signals = {'chat':round(strength,3)}
        if spoken>=.55: signals['speech']=round(spoken,3)
        if replay: signals['replay']=round(replay,3)
        add(t, 1.6*strength + .8*spoken + .75*replay, signals)
    # Replay + speech can find quieter moments with no chat surge. Prefer
    # stronger language events, and do not mark a whole replay band as a clip.
    for a,b,v in bands:
        for t,s,label in speech[bisect_left(times,a):bisect_right(times,b)]:
            if s>=.95:
                add(t, .8*s+.75*v, {'speech':round(s,3),'replay':round(v,3)})
    chosen=[]
    rejected=[]
    reviewed=[]
    for row in sorted(leads,key=lambda r:(-r['score'],r['peak'])):
        if any(abs(row['peak']-t)<40 for t in rejected_peaks):
            rejected.append(row)
            continue
        if any(abs(row['peak']-p['peak'])<40 for p in chosen):
            continue
        row['start']=max(0,math.floor(row['peak']-45))
        row['end']=min(duration,math.ceil(row['peak']+45))
        row['verified']=False
        row['review_status']='unreviewed_discovery_lead'
        chosen.append(row)
    if reviewer is not None:
        import clip_review
        for row in chosen:
            assessment=reviewer(clip_review.packet(words,row['start'],row['end']))
            row['assessment']=assessment
            row['review_status']=assessment['status']
            if assessment.get('transcript_promising'):
                row['score']+=3
            if assessment['status']=='transcript_rejected':
                reviewed.append(row)
        chosen=[row for row in chosen if row['review_status']!='transcript_rejected']
        chosen.sort(key=lambda r:(-r['score'],r['peak']))
    selected=[]; deferred=[]; ranges=[]
    def merged(rows):
        out=[]
        for a,b in sorted(rows):
            if out and a<=out[-1][1]: out[-1][1]=max(b,out[-1][1])
            else: out.append([a,b])
        return out
    for row in chosen:
        proposed=merged(ranges+[[row['start'],row['end']]])
        if sum(b-a for a,b in proposed)<=budget_seconds:
            selected.append(row); ranges=proposed
        else: deferred.append(row)
    return dict(video_id=saved['id'], duration=duration, budget_seconds=budget_seconds,
                selected=selected, deferred=deferred, rejected_by_feedback=rejected,
                rejected_by_transcript=reviewed, approved_clips=[], download_ranges=ranges,
                download_seconds=sum(b-a for a,b in ranges))
