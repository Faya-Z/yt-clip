"""Timing evidence only. Subtitle clocks and ASR are hints, never edit decisions."""
from collections import Counter
import re
from statistics import mean, median

import dense


def tokens(text):
    return re.findall(r"[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+", text.casefold())


def speech_check(words):
    """Reject a whole unreliable window, even if the decoder reports high confidence."""
    terms = [t for _, _, w, *_ in words for t in tokens(w)]
    conf = [p for *_, p in words if type(p) in (float, int) and 0 <= p <= 1]
    problems = []
    if not terms:
        problems.append('no_recognised_speech')
    if terms and (not conf or mean(conf) < .55):
        problems.append('low_confidence')
    # A short genuine double take should survive. Catch repetitions even across punctuation,
    # without assuming that the text is space-delimited or that confidence will fall.
    loop = False
    for size, repeats in [(1, 6), (2, 4), (3, 3), (4, 3), (5, 3), (6, 3)]:
        for i in range(len(terms) - size*repeats + 1):
            if terms[i:i+size] * repeats == terms[i:i+size*repeats]:
                loop = True
                break
        if loop:
            break
    triples = Counter(zip(terms, terms[1:], terms[2:]))
    repeated = sum(n-1 for n in triples.values())
    if loop or (len(terms) >= 18 and (repeated/(len(terms)-2) >= .32 or len(set(terms))/len(terms) < .24)):
        problems.append('repetition')
    return dict(usable=not problems, flags=problems, tokens=len(terms),
                mean_confidence=round(mean(conf), 3) if conf else None)


def verified_spans(words, subtitles, seconds=1.5, floor=.4):
    """Require agreement on consecutive tokens at similar times, keeping ASR coordinates."""
    def expand(source):
        return [(a, b, t, rest[0] if rest else None) for a,b,w,*rest in source for t in tokens(w)]
    w, ref = expand(words), expand(subtitles)
    matches = set()
    for i in range(len(w)-1):
        x, y = w[i:i+2]
        if any(v[3] is None or v[3]<floor for v in (x,y)) or x[2]==y[2] or y[0]-x[1] > .8:
            continue
        if max(len(x[2]),len(y[2]))<3 and x[2].isascii() and y[2].isascii():
            continue
        for j in range(len(ref)-1):
            a, b = ref[j:j+2]
            if (x[2],y[2]) == (a[2],b[2]) and max(abs(x[0]-a[0]),abs(y[0]-b[0])) <= seconds:
                matches.update(((x[0],x[1]),(y[0],y[1])))
                break
    return [list(pair) for pair in sorted(matches)]


def local_features(ev):
    """20 Hz relative loudness. Locate short dips and burst onsets even over audience noise."""
    if not ev.get('audio_available') or ev.get('no_audible_signal'):
        return [], []
    levels, hz, base = ev['rms_dbfs'], ev['audio_hz'], ev['source_start']
    assert hz == 20
    dips, attacks = [], []
    for i in range(8,len(levels)-8):
        t = round(base+i/hz,3)
        # Use a 100 ms core with shoulders from the preceding and following 300 ms.
        core = mean(levels[i-1:i+1])
        depth = min(median(levels[i-8:i-2]),median(levels[i+2:i+8]))-core
        if depth >= 5:
            dips.append([t, round(depth,1)])
        jump = median(levels[i:i+4])-median(levels[i-6:i])
        if jump >= 8 and levels[i] - levels[i-1] > 3:
            attacks.append([t,round(jump,1)])
    def sparse(entries, spacing):
        keep = []
        for t, strength in sorted(entries, key=lambda x: -x[1]):
            if all(abs(t-other) >= spacing for other,_ in keep):
                keep.append([t,strength])
        return sorted(keep)
    return sparse(dips,.35), sparse(attacks,.45)


def alternatives(item, ev, words=()):
    """Expose possible earlier endings for review without removing an unseen reaction."""
    a,b = item['start'], item['end']
    dips, attacks = local_features(ev)
    movement = ev.get('large_changes', [])
    def inside(t):
        return any(x+.01 < t < y-.01 for x,y,*_ in words)
    def busy(t):
        return any(abs(t-x)<.25 for x,_ in movement)
    first = [dict(time=t, rise_db=v, picture=busy(t)) for t,v in attacks if a-.6<=t<=a+2.8]
    # Find short breaks near a camera move and after a peak. Show pre-payoff
    # alternatives explicitly as challenges to the first proposal, never auto-apply.
    candidates = []
    for t, depth in dips:
        if not a+8 <= t <= min(b+1.2, ev['source_end']-.15):
            continue
        after = any(.18 <= x-t <= .95 for x,_ in movement)
        reaction = any(.28 <= t-x <= 1.6 for x,_ in ev.get('peaks', []))
        # A burst of motion followed by a calmer picture can be a return to
        # the speaker. It cannot identify a face or prove a reaction happened.
        recent = [x for x,_ in movement if t-10 < x <= t]
        settling = (len(recent)>=3 and .35 <= t-max(recent) <= 1.25
                    and not any(t < x < t+1.5 for x,_ in movement))
        if not (after or reaction or settling or abs(t-b)<.55):
            continue
        split = inside(t)
        merit = min(depth,20) + 6*after + 3*reaction + 8*settling - 6*split - 3*busy(t)
        candidates.append(dict(time=t, dip_db=depth, before_picture_change=after,
            after_peak=reaction, after_motion_cluster=settling, inside_subtitle_or_word=split,
            before_expected_payoff=t<item.get('payoff',b), merit=round(merit,1)))
    keep=[]
    for point in sorted(candidates,key=lambda p:-p['merit']):
        if len(keep)==4:
            break
        if all(abs(point['time']-k['time'])>=1.25 for k in keep):
            keep.append(point)
    return dict(bursts_near_start=first, endings_to_check=keep,
                near_start_dips=[p for p in dips if a-.9 <= p[0] <= a+.5])


def propose(item, ev, words=(), corroborated=()):
    check = speech_check(words)
    timings = [[a,b] for a,b,*_ in words] if check['usable'] else []
    source = 'Base' if timings else 'subtitle track' if item.get('speech') else 'none'
    if not timings:
        timings = list(item.get('speech', []))
    if corroborated:
        timings = sorted(timings + list(corroborated))
        source = 'subtitle track + matched short ASR' if item.get('speech') else 'matched short ASR'
    result = dense.suggest(item,ev,timings)
    if words and not check['usable']:
        result['flags'].append('discarded_unreliable_asr')
    result.update(word_source=source, speech_check=check, **alternatives(item,ev,timings))
    return result
