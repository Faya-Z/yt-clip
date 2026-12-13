"""Heuristic ranking with independent dialogue, visual, audience and audio evidence."""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from statistics import median

from media import HZ

END = re.compile(r'[.!?。！？…]["”’)\]]*$')
SURPRISE = re.compile(
    r"\b(?:wait|no way|impossible|what|oh my god|seriously|actually|bro|whoa|wow|you did|how did|finally|we did it|let['’]?s go|never|hold on|are you kidding|that was|look at|wrong|did you|why|stop|really|guess what|again|i can['’]?t|i told you|got it|haha\w*)\b|[!?！？]",
    re.I,
)


def q(a, p):
    return sorted(a)[int(p * (len(a) - 1))] if len(a) else 0


def mean(a):
    return sum(a) / max(len(a), 1)


def cap(x):
    return max(0, min(1, x))


def join(words):
    return re.sub(r"\s+([,.:;!?…])", r"\1", " ".join(w[2].strip() for w in words)).strip()


def groups(words):
    group = []
    for w in words:
        if group and (
            w[0] - group[-1][1] > 0.62
            or END.search(group[-1][2])
            or len(group) >= 17
            or w[1] - group[0][0] > 6.5
        ):
            yield group
            group = []
        group.append(w)
    if group:
        yield group


def dialogue(words):
    lines = list(groups(words))
    for i, g in enumerate(lines):
        text = join(g)
        prior = join(lines[i - 1]) if i and g[0][0] - lines[i - 1][-1][1] < 3.5 else ""
        repeat = False
        if prior:
            tokens = re.findall(r"\w+", text.lower())
            repeat = any(len(t) > 3 and t in prior.lower().split() for t in tokens)
        qa = bool(prior and re.search("[?？]", prior))
        ex = bool(SURPRISE.search(text))
        if not (qa or repeat or ex):
            continue
        confidence = mean([w[3] if w[3] != None else 0.85 for w in g])
        strength = (0.68 * qa + 0.38 * repeat + 0.54 * ex + 0.1 * bool(prior)) * min(
            1, confidence * 1.4
        )
        yield (
            g[0][0],
            min(1, strength),
            ("Question and reply" if qa else "Repeated phrase" if repeat else "Reaction in speech"),
        )


def seeds(data, lo, words, chat, heat, markers):
    db, m = data["db"], data["m"]
    n = len(m)
    events = {}

    def add(t, k, value, label):
        if value <= 0:
            return
        i = max(0, min(n - 1, round((t - lo) * HZ)))
        d = events.setdefault(i, {})
        if value > d.get(k, (0, ""))[0]:
            d[k] = (value, label)

    # Compare each point with its neighbourhood. Isolated flashes and continuous
    # music are weak evidence. A short, quiet burst of motion remains eligible.
    for i in range(0, n, 2):
        left = max(0, i - 24 * HZ)
        right = min(n, i + 24 * HZ)
        base = m[left : max(i - 7, 0)] + m[i + 9 : right]
        if len(base) < 6:
            base = m[left:right]
        mv = m[i : i + 7]
        floor = median(base) if base else 0
        peak = q(mv, 0.72)
        dynamic = max(1.4, q(base, 0.90) - floor, floor * 0.42)
        change = cap((peak - floor) / dynamic / 2.25)
        support = sum(v > floor + max(0.6, dynamic * 0.45) for v in mv)
        if support >= 3 and change > 0.18:
            add(lo + (i + min(3, len(mv) - 1)) / HZ, "motion", change, "Sustained picture change")
        nearby = db[left : max(i - 6, 0)] + db[i + 9 : right]
        sound = db[i : i + 6]
        baseline = max(-58, median(nearby) if nearby else -58)
        loud = q(sound, 0.75)
        rise = loud - baseline
        if loud > -44 and rise > 5 and sum(x >= baseline + 4 for x in sound) >= 2:
            strength = cap((rise - 3) / 16) * cap((loud + 48) / 20)
            add(lo + (i + 2) / HZ, "audio", strength, f"Sound rose {round(rise)} dB")
    for k, (count, unique, reactions) in chat.items():
        near = [
            chat.get(j, (0,))[0]
            for j in range(max(0, k - 20), min(int(n / 12) + 1, k + 21))
            if abs(j - k) >= 2
        ] or [0]
        base = median(near)
        if count < max(3, base * 1.35) or unique == 1:
            continue
        value = cap((count - base) / max(5, 2 * base, 4 * math.sqrt(base))) * (
            0.8 if not unique else 1
        )
        text = f"{count} messages in 3s" + (f" · {unique} chatters" if unique else "")
        add(lo + k * 3 + 1.5, "chat", value, text)
        if reactions >= 3:
            add(
                lo + k * 3 + 1.5, "reaction", cap(reactions / max(4, count * 0.6)), "Chat reactions"
            )
    if heat:
        values = [v for _, v in heat]
        mid = median(values) if len(values) > 1 else 0
        top = max(values)
        for t, v in heat:
            if v > mid and (v - mid) >= 0.55 * (top - mid):
                add(t, "replay", (v - mid) / (top - mid), "Replay peak")
    for t, s, label in dialogue(words):
        add(t, "speech", s, label)
    for t in markers:
        add(t, "mark", 1, "Your timestamp")
    weights = dict(mark=4, chat=1.9, reaction=0.75, speech=1.3, audio=0.68, motion=1.1, replay=2.0)
    merged = []
    for i, original in events.items():
        all_signals = dict(original)
        for j in range(max(0, i - 14), min(n, i + 15)):
            for key, (value, label) in events.get(j, {}).items():
                v = value * (1 - 0.025 * abs(i - j))
                if v > all_signals.get(key, (0, ""))[0]:
                    all_signals[key] = (v, label)
        if set(all_signals) == {"audio"}:
            # Audio-only leads may be inspected for speech but cannot win on loudness.
            quality = 0.32 * all_signals["audio"][0]
        else:
            quality = sum(weights[k] * v for k, (v, _) in all_signals.items())
        bonus = sum(weights[k] * v for k, (v, _) in original.items()) * 0.16
        if quality + bonus > 0.19:
            merged.append((round(quality + bonus, 4), lo + i / HZ, all_signals))
    # Non-maximum suppression before any expensive work.
    chosen = []
    used = set()
    for score, t, signals in sorted(merged, key=lambda t: -t[0]):
        bin_id = int(t * 2)
        if bin_id in used:
            continue
        chosen.append((score, t, signals))
        used.update(range(bin_id - 14, bin_id + 15))
        if len(chosen) >= 1800:
            break
    return chosen


def speech_ranges(leads, lo, hi, count):
    if hi - lo <= 300:
        return [(lo, hi)]
    limit = min(50, max(9, count * 3))
    wanted = [t for _, t, _ in leads[:limit]]
    # Give quiet exchanges a chance even if there is no chat or audience data.
    quiet = [t for _, t, s in leads if "motion" in s and "audio" not in s]
    wanted += quiet[: min(count, 6)]
    probes = min(8, max(3, int((hi - lo) / 900)))
    wanted += [lo + (hi - lo) * (i + 0.5) / probes for i in range(probes)]
    ranges = []
    for t in sorted(wanted):
        a, b = max(lo, t - 38), min(t + 22, hi)
        if ranges and a <= ranges[-1][1] + 1 and b - ranges[-1][0] <= 600:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], b))
        else:
            ranges.append((a, b))
    return ranges


def unreliable(words):
    # Keep uncertain words editable, but never silently promote them into a hook.
    if not words or all(w[3] is None for w in words):
        return False
    confidence = [w[3] for w in words if w[3] is not None]
    tokens = [w[2].casefold().strip(".,!?") for w in words]
    repeated = Counter(tokens).most_common(1)[0][1]
    return (
        mean(confidence) < 0.49
        or (repeated >= 4 and repeated / len(words) >= 0.37)
        or any(re.search(r"(.{1,10})\1{5,}", t) for t in tokens)
    )


def quotes(words, peak):
    if unreliable(words):
        return []
    eligible = []
    for g in groups(words):
        text = join(g)
        if not 4 <= len(text) <= 103 or len(g) < 2:
            continue
        if unreliable(g) or any(w[3] is not None and w[3] < 0.55 for w in g):
            continue
        merit = (
            2 * bool(SURPRISE.search(text))
            + 0.5 * bool(END.search(text))
            - 0.045 * abs(g[0][0] - peak)
        )
        eligible.append((merit, text))
    return list(dict.fromkeys(t for _, t in sorted(eligible, reverse=True)))[:2]


def bounds(data, lo, hi, peak, words, aim):
    """Find the preceding sentence / pause and the reply after the peak."""
    if hi - lo <= aim + 6 or hi - lo <= 42:
        return lo, hi
    dur = min(aim, hi - lo)
    target_a = max(lo, min(hi - dur, peak - dur * 0.64))
    target_b = target_a + dur

    def cost(t, target):
        idx = max(0, round((t - lo) * HZ))
        db = data["db"][max(0, idx - 1) : idx + 2]
        motion = data["m"][max(0, idx - 1) : idx + 2]
        return (
            abs(target - t) * 0.29 + cap((mean(db) + 48) / 28) * 1.4 + cap(mean(motion) / 18) * 0.36
        )

    def edge(target, low, high, is_start):
        low = max(lo, low)
        high = min(hi, high)
        choices = []
        for j in range(math.ceil(low * HZ), math.floor(high * HZ) + 1):
            t = j / HZ
            choices.append((cost(t, target), t))
        for j, w in enumerate(words):
            if not low - 1 < w[0] < high + 1:
                continue
            prev = words[j - 1] if j else None
            gap = w[0] - prev[1] if prev else 1
            punctuation = bool(prev and END.search(prev[2]))
            if gap < 0.23 and not punctuation:
                continue
            t = (
                w[0] - min(0.28, max(0, gap * 0.45))
                if is_start or not prev
                else prev[1] + min(0.35, max(0, gap * 0.45))
            )
            if low <= t <= high:
                choices.append((cost(t, target) - 2.3 - 1.0 * punctuation - min(gap, 0.85), t))
        if low == lo:
            choices.append((cost(lo, target) - 0.7, lo))
        if high == hi:
            choices.append((cost(hi, target) - 0.7, hi))
        for _, t in sorted(choices):
            if not any(w[0] + 0.005 < t < w[1] - 0.005 for w in words):
                return round(t, 3)
        return None

    start = edge(target_a, target_a - 6, min(peak - 2, target_a + 5), True) if peak > lo + 3 else lo
    if start is None:
        return None
    end = (
        edge(
            target_b, max(peak + 2, start + 15, target_b - 5), min(target_b + 9, start + 60), False
        )
        if peak < hi - 3
        else hi
    )
    if end is None or end - start < 14.99 or end <= peak:
        return None
    spoken = [w for w in words if start <= w[0] and w[1] <= end]

    # Remove long inactive handles only when we have both silence and stillness.
    def inactive(x, y):
        a, b = round((x - lo) * HZ), round((y - lo) * HZ)
        return b > a and max(data["db"][a:b] or [-60]) < -43 and q(data["m"][a:b], 0.9) < 2

    if spoken and spoken[0][0] < peak - 1 and spoken[-1][1] > peak:
        new_start = max(start, round(spoken[0][0] - 0.45, 3))
        new_end = min(end, round(spoken[-1][1] + 0.9, 3))
        if new_start - start > 1.8 and inactive(start, new_start):
            start = min(new_start, end - 15)
        if end - new_end > 2 and inactive(new_end, end):
            end = max(new_end, start + 15)
    return start, end


def rank(data, lo, hi, words, chat, heat, markers, count=3, aim=28, framing=True):
    leads = seeds(data, lo, words, chat, heat, markers)
    if hi - lo <= 45 and count > 0:
        leads = leads[:1] or [(0, lo + (hi - lo) * 0.55, {})]
    times = [w[0] for w in words]
    candidates = []
    for weight, t, s in leads[: max(150, count * 20)]:
        if hi - lo > 45 and set(s) == {"audio"}:
            continue
        nearby = words[bisect_left(times, t - 70) : bisect_right(times, t + 70)]
        limits = (lo, hi) if hi - lo <= 45 else bounds(data, lo, hi, t, nearby, aim)
        if not limits:
            continue
        a, b = limits
        inside = [w for w in nearby if a <= w[0] < b]
        cues = quotes(inside, t)
        named = set(s)
        visual = s.get("motion", (0,))[0]
        strong = bool(named & {"mark", "chat", "replay", "reaction"})
        speech = s.get("speech", (0,))[0]
        payoff = (
            2
            if strong or speech > 0.55 or visual > 0.72 and "audio" in s
            else int(visual > 0.38 or speech > 0.29)
        )
        speech_ok = (
            len(inside) >= 5 and mean([w[3] if w[3] != None else 0.9 for w in inside]) > 0.60
        )
        opening = (
            2
            if t - a >= 3 and (any(w[0] < a + 3 for w in inside) or visual > 0.38 or strong)
            else 1
        )
        setup = 2 if t - a >= 5 and b - t >= 2.4 else 1
        clarity = 2 if speech_ok or visual > 0.55 else 1
        scores = [opening, setup, payoff, clarity, 2 if framing else 1]
        score = sum(scores)
        if hi - lo > 45 and (score < 7 or not payoff):
            continue
        reasons = [label for v, label in sorted(s.values(), key=lambda x: -x[0]) if v > 0.1]
        if hi - lo <= 45:
            reasons.insert(0, "Kept this short recording intact")
        title = (
            cues[0]
            if cues
            else "Audience spike"
            if "chat" in s
            else "Replay peak"
            if "replay" in s
            else "Marked moment"
            if "mark" in s
            else "Visual change"
            if "motion" in s
            else "Full selection"
            if hi - lo <= 45
            else "Spoken reaction"
        )
        candidates.append(
            (
                weight + 0.37 * score,
                dict(
                    start=round(a, 3),
                    end=round(b, 3),
                    peak=round(t, 3),
                    score=score,
                    detail=scores,
                    signals=reasons,
                    quotes=cues,
                    title=title,
                    uncertain=unreliable(inside),
                    review=unreliable(inside)
                    or any(w[3] is not None and w[3] < 0.55 for w in inside),
                    speech=len(inside),
                ),
            )
        )
    selected = []
    for _, c in sorted(candidates, key=lambda x: -x[0]):
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in selected):
            selected.append(c)
        if len(selected) >= count:
            break
    return selected


def waveform(data, width=600):
    width = min(len(data["m"]), width)
    out = []
    for key in ["db", "m"]:
        a = data[key]
        floor, top = (-58, max(-20, q(a, 0.96))) if key == "db" else (0, max(4, q(a, 0.96)))
        out.append(
            [
                round(
                    100
                    * cap(
                        (max(a[int(len(a) * j / width) : int(len(a) * (j + 1) / width)]) - floor)
                        / (top - floor)
                    )
                )
                for j in range(width)
            ]
        )
    return out
