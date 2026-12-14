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
        confidence = mean([w[3] if w[3] is not None else 0.85 for w in g])
        strength = (0.68 * qa + 0.38 * repeat + 0.54 * ex + 0.1 * bool(prior)) * min(
            1, confidence * 1.4
        )
        yield (
            g[0][0],
            min(1, strength),
            ("Question and reply" if qa else "Repeated phrase" if repeat else "Reaction in speech"),
        )


def replay_bands(heat):
    """A two-hour VOD can have one sample per 72 seconds, not per second."""
    bands = []
    for row in heat:
        if len(row) == 3:
            a, b, v = row
        else:
            t, v = row
            a, b = t - 2.5, t + 2.5
        if b > a and 0 <= v <= 1:
            bands.append((a, b, v))
    bands.sort()
    if not bands:
        return []
    vals = [v for _, _, v in bands]
    mid = median(vals) if len(vals) > 2 else 0
    top = max(vals)
    if top - mid < 0.085:
        return []
    mad = median([abs(v - mid) for v in vals]) if len(vals) > 2 else 0
    threshold = mid + max(0.085, 1.55 * mad, 0.52 * (top - mid))
    output = []
    for i, (a, b, value) in enumerate(bands):
        if value < threshold or (len(vals) < 3 and value < 0.65):
            continue
        near = vals[max(0, i - 4) : i] + vals[i + 1 : i + 5]
        if len(near) >= 3 and value - median(near) < 0.055:
            continue
        # A broad band is supporting evidence, never a timestamped event.
        quality = cap((value - mid) / (top - mid))
        if b - a > 32:
            quality *= max(0.68, 1 - (b - a - 32) / 700)
        output.append((a, b, quality))
    return output


def audience(chat, n):
    """Use activity or a sustained reaction burst. Both count as one chat source."""
    if not chat:
        return
    limit = int(n / (3 * HZ)) + 1
    for k, (count, unique, reactions) in chat.items():
        if count < 6 or unique < 4 or unique / count < 0.28:
            continue
        near = [
            chat.get(j, (0, 0, 0))
            for j in range(max(0, k - 20), min(limit, k + 21))
            if abs(j - k) >= 3
        ] or [(0, 0, 0)]
        base = median([row[0] for row in near])
        spread = median([abs(row[0] - base) for row in near])
        burst = count - base >= max(5, 0.55 * base, 3.0 * spread, 2.2 * math.sqrt(base))
        size = cap((count - base) / max(9, base, 3.5 * math.sqrt(base))) if burst else 0
        # High-volume rooms can stay at their message limit. Compare the share
        # of reaction language over 9s with the surrounding four minutes.
        reaction = 0
        if reactions >= 3 and unique >= 5:
            adjacent = [chat.get(j, (0, 0, 0)) for j in range(k - 1, k + 2)]
            past = [
                chat[j]
                for j in range(max(0, k - 40), min(limit, k + 41))
                if abs(j - k) > 6 and j in chat
            ]
            total = sum(row[0] for row in adjacent)
            resp = sum(row[2] for row in adjacent)
            before = sum(row[0] for row in past)
            expected = (sum(row[2] for row in past) + 3) / (before + 30)
            share = resp / max(total, 1)
            delta = share - expected
            confidence = delta / math.sqrt(
                max(0.05, expected * (1 - expected)) * (1 / max(1, total) + 1 / (before + 30))
            )
            sustained = sum(
                row[1] >= 4 and row[2] >= 3 and row[2] / row[0] >= expected + 0.08
                for row in adjacent
            )
            if (
                before >= 40
                and sustained >= 2
                and resp >= 10
                and confidence >= 3.4
                and delta >= 0.11
                and share >= expected * 1.65
                and count >= base * 0.75
            ):
                reaction = cap(0.42 + confidence * 0.07 + delta * 0.6)
        if not burst and not reaction:
            continue
        text = f"{count} messages · {unique} chatters in 3s"
        if reactions >= 3:
            text += f" · {reactions} reactions"
        if reaction:
            text += f" ({round(100 * share)}% over 9s vs {round(100 * expected)}% nearby)"
        yield k, max(0.8 * size + 0.2 * cap(reactions / max(4, count * 0.45)), reaction), text


def seeds(data, lo, words, chat, heat, markers):
    db, m = data["db"], data["m"]
    n = len(m)
    if not n:
        return []
    events = {}

    def add(t, k, value, label):
        if value <= 0 or t < lo or t > lo + n / HZ:
            return
        i = max(0, min(n - 1, round((t - lo) * HZ)))
        d = events.setdefault(i, {})
        if value > d.get(k, (0, ""))[0]:
            d[k] = (value, label)

    for i in range(0, n, 2):
        left = max(0, i - 24 * HZ)
        right = min(n, i + 24 * HZ)
        base = m[left : max(i - 7, 0)] + m[i + 9 : right]
        if len(base) < 6:
            base = m[left:right]
        mv = m[i : i + 7]
        floor = median(base) if base else 0
        peak = q(mv, 0.72)
        dynamic = max(1.9, q(base, 0.90) - floor, floor * 0.45)
        change = cap((peak - floor) / dynamic / 2.25)
        support = sum(v > floor + max(1.35, dynamic * 0.50) for v in mv)
        if support >= 4 and change > 0.32:
            add(
                lo + (i + min(3, len(mv) - 1)) / HZ,
                "motion",
                change,
                "Sustained motion above the local baseline",
            )
        nearby = db[left : max(i - 6, 0)] + db[i + 9 : right]
        sound = db[i : i + 6]
        baseline = max(-58, median(nearby) if nearby else -58)
        loud = q(sound, 0.75)
        rise = loud - baseline
        if loud > -43 and rise >= 7 and sum(x >= baseline + 5 for x in sound) >= 3:
            strength = cap((rise - 3) / 16) * cap((loud + 48) / 20)
            add(lo + (i + 2) / HZ, "audio", strength, f"Sound rose {round(rise)} dB")

    for k, value, label in audience(chat, n):
        add(lo + k * 3 + 1.5, "chat", value, label)
    for t, s, label in dialogue(words):
        if s >= 0.38:
            add(t, "speech", s, label)
    for t in markers:
        add(t, "mark", 1, "Your timestamp")

    weights = dict(mark=0.36, chat=1.6, speech=1.25, audio=0.77, motion=1.0, replay=1.45)
    bands = replay_bands(heat)
    # Also inspect a coarse replay region for quiet speech in a fast scan.
    for a, b, value in bands:
        for i in range(max(0, round((a - lo - 1) * HZ)), min(n, round((b - lo + 1) * HZ))):
            if i in events:
                add(
                    lo + i / HZ,
                    "replay",
                    value,
                    f"High replay activity · {round(b - a, 1):g}s section",
                )
        centre = (a + b) / 2
        if not any(
            i in events for i in range(max(0, round((a - lo) * HZ)), min(n, round((b - lo) * HZ)))
        ):
            add(centre, "replay", value, "Replay region")
    merged = []
    for i, original in events.items():
        signals = dict(original)
        for j in range(max(0, i - 14), min(n, i + 15)):
            for key, (value, label) in events.get(j, {}).items():
                if key == "replay" and abs(j - i) > 4:
                    continue
                v = value * (1 - 0.024 * abs(i - j))
                if v > signals.get(key, (0, ""))[0]:
                    signals[key] = (v, label)
        quality = sum(weights[k] * v for k, (v, _) in signals.items())
        # Anchor edits on the content, not the delayed message spike.
        bonus = 0.15 * sum(
            v for k, (v, _) in original.items() if k in ("speech", "motion", "audio")
        )
        if quality + bonus > 0.21:
            merged.append((round(quality + bonus, 4), lo + i / HZ, signals))
    chosen = []
    used = set()
    for score, t, signals in sorted(merged, key=lambda t: -t[0]):
        slot = round(t * HZ)
        if slot in used:
            continue
        chosen.append((score, t, signals))
        used.update(range(slot - 6 * HZ, slot + 6 * HZ + 1))
    return chosen


def speech_ranges(leads, lo, hi):
    if hi - lo <= 300:
        return [(lo, hi)]
    # This is a cost limit on an optional faster transcription pass only.
    # No corresponding quota exists for the number of returned clips.
    wanted = [t for weight, t, s in leads if weight >= 1.1 or "mark" in s]
    wanted += [t for w, t, s in leads if w < 1.1][: max(8, math.ceil((hi - lo) / 120))]
    probes = min(12, max(3, int((hi - lo) / 720)))
    wanted += [lo + (hi - lo) * (i + 0.5) / probes for i in range(probes)]
    return [(max(lo, t - 42), min(hi, t + 42)) for t in sorted(set(wanted))]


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


QUESTION = re.compile(r'[?？][”"\')\]]*$')
UNFINISHED = re.compile(
    r"(?:[,;:…\-–—]|\b(?:and|or|but|because|then|while|if|that|the|so|until|when|unless|to))$", re.I
)
INTRO = re.compile(
    r"\b(?:thank(?:s| you) for (?:subscribing|the (?:sub|donation|bits))|like and subscribe|sponsored by|use (?:my )?code|welcome to the stream|be right back|stream starting soon)\b",
    re.I,
)


def value(signals, k):
    return signals.get(k, (0, ""))[0]


def qualifies(s):
    """Only count distinct corroborating sources, never two measurements of chat."""
    visual, audio, speech, chat, heat = [
        value(s, k) for k in ["motion", "audio", "speech", "chat", "replay"]
    ]
    crowd = chat >= 0.56 or heat >= 0.58
    # Neither a bookmark nor an isolated audience spike is sufficient.
    if crowd and (visual >= 0.57 or speech >= 0.60):
        return True
    if chat >= 0.60 and heat >= 0.55 and audio >= 0.72:
        return True
    # Require unusually strong content evidence without audience corroboration.
    return (
        (visual >= 0.83 and audio >= 0.78)
        or (speech >= 0.85 and (audio >= 0.65 or visual >= 0.72))
        or (speech >= 0.59 and audio >= 0.55 and visual >= 0.6)
    )


def bounds(data, lo, hi, peak, words, signals):
    """Find an actual release in the action, then keep the complete answer and breath."""
    if hi - lo < 8 or peak < lo + 1.25 or peak > hi - 1.3:
        return None

    def sample(k, a, b):
        return data[k][max(0, round((a - lo) * HZ)) : max(0, round((b - lo) * HZ))]

    def level(k, a, b, p=0.5):
        return q(sample(k, a, b), p)

    scene = (max(lo, peak - 24), min(hi, peak + 26))
    floor = level("m", *scene, 0.42)
    db_floor = max(-58, level("db", *scene, 0.35))
    vhigh = level("m", peak - 2, peak + 2, 0.85)
    ahigh = level("db", peak - 2, peak + 2, 0.85)
    motion = value(signals, "motion") >= 0.51
    sound = value(signals, "audio") >= 0.52

    def settled(t):
        still = not motion or level("m", t - 0.25, t + 0.65, 0.75) <= max(
            floor * 1.25 + 1.1, vhigh * 0.52
        )
        quiet = not sound or level("db", t - 0.25, t + 0.65, 0.72) <= max(db_floor + 4, ahigh - 7.5)
        return still and quiet

    # End after the visible change settles. Reject a sustained jump into a new
    # noisy scene with no clear release. Speech can finish later than the action.
    release = next(
        (
            peak + j / 4
            for j in range(5, 100)
            if peak + j / 4 <= hi - 0.25 and settled(peak + j / 4)
        ),
        None,
    )
    if release is None:
        return None
    active_words = any(peak - 4 <= w[1] and w[0] <= release + 1.1 for w in words)
    if value(signals, "speech") >= 0.58 and not active_words:
        return None

    def left_ok(i):
        if not i:
            return True
        return words[i][0] - words[i - 1][1] >= 0.54 or bool(END.search(words[i - 1][2]))

    def padded_start(i):
        gap = words[i][0] - words[i - 1][1] if i else 2
        return max(lo, words[i][0] - min(0.38, max(0, gap * 0.6)))

    def padded_end(i):
        gap = words[i + 1][0] - words[i][1] if i + 1 < len(words) else hi - words[i][1]
        return min(hi, words[i][1] + min(0.8, max(0, gap * 0.7)))

    if active_words:
        # A question followed by its reply is a better entry than the last shout.
        starts = []
        for i, w in enumerate(words):
            if not (peak - 33 <= w[0] <= peak - 1.5 and w[0] >= lo and left_ok(i)):
                continue
            gap = w[0] - words[i - 1][1] if i else 2.8
            following = [r for r in words[i : i + 18] if r[0] < min(peak + 0.6, w[0] + 7)]
            setup = any(QUESTION.search(r[2]) for r in following)
            score = min(3, gap) * 0.70 + 1.6 * setup - 0.10 * abs(peak - w[0] - 12)
            if i and QUESTION.search(words[i - 1][2]) and gap < 3:
                score -= 3
            starts.append((score, padded_start(i)))
        if not starts:
            # An action can precede its first spoken reaction.
            if not motion or any(w[0] < peak - 1.5 and w[1] > peak - 10 for w in words):
                return None
            starts = [(0, max(lo, peak - 8))]
        ends = []
        pending = False
        for i, w in enumerate(words):
            if w[1] < peak - 1.5:
                continue
            if w[1] > peak + 40:
                break
            if QUESTION.search(w[2]):
                pending = True
                continue
            if pending and END.search(w[2]):
                pending = False
            gap = (words[i + 1][0] if i + 1 < len(words) else hi) - w[1]
            sentence = bool(END.search(w[2]))
            if gap < 0.085 or UNFINISHED.search(w[2]) or (not sentence and gap < 0.85):
                continue
            if pending and not sentence and gap < 1.25:
                continue
            # Wait through a partly spoken thought, and don't cut right before the reply.
            t = padded_end(i)
            if t < release or t < peak + 1.45:
                if w[1] < release and w[1] + gap >= release + 1.05:
                    t = min(release + 0.75, w[1] + gap - 0.13, hi)
                if t < release or t < peak + 1.45:
                    continue
            if i + 1 < len(words) and words[i + 1][0] < t - 0.001:
                continue
            if not settled(t):
                continue
            if gap < 0.3 and not sentence:
                continue
            after = join(words[i + 1 : i + 6])
            if gap < 1.15 and re.match(
                r"^(?:but|and then|because|actually|so then|no,|wait)\b", after, re.I
            ):
                continue
            reward = min(gap, 1.65) * 1.15 + sentence * 1.15 - 0.11 * abs(t - release - 3.5)
            if gap >= 1.7 and t > peak + 2:
                reward += 1
            ends.append(
                (reward, t, "Complete sentence and pause" if sentence else "Pause after the reply")
            )
            if gap >= 2.35 and t > peak + 2:
                break
        if not ends:
            return None
        pairs = [
            (sa + sb - 0.035 * abs((b - a) - 23), a, b, label)
            for sa, a in starts
            for sb, b, label in ends
            if 8 <= b - a <= 65 and b - peak >= 1.45 and peak - a >= 2
        ]
        if not pairs:
            return None
        _, start, end, label = max(pairs)
    else:
        # Purely visual event. Include the last quiet setup before movement.
        start = max(lo, peak - 8)
        for j in range(8, 73):
            t = peak - j / 4
            if t < lo:
                break
            if settled(t):
                start = max(lo, t - 3.25)
                break
        end = min(hi, release + 1.1)
        start = max(lo, min(start, end - 9.5))
        if any(w[0] < start < w[1] or w[0] < end < w[1] for w in words):
            return None
        if any(end < w[0] < end + 0.5 for w in words):
            return None
        label = "Action settled before the cut"
    if end - start < 8 or end - start > 65 or end < peak + 1.4:
        return None
    if any(w[0] + 0.001 < t < w[1] - 0.001 for t in (start, end) for w in words):
        return None
    return round(start, 3), round(end, 3), label


def rank(data, lo, hi, words, chat, heat, markers, framing=True, *, report=None):
    leads = seeds(data, lo, words, chat, heat, markers)
    times = [w[0] for w in words]
    candidates = []
    filtered = Counter()
    for weight, t, s in leads:
        if not qualifies(s):
            filtered["weak"] += 1
            continue
        nearby = words[bisect_left(times, t - 55) : bisect_right(times, t + 55)]
        limits = bounds(data, lo, hi, t, nearby, s)
        if not limits:
            filtered["boundary"] += 1
            continue
        a, b, ending = limits
        inside = [w for w in nearby if a <= w[0] < b]
        text = join(inside)
        if unreliable(inside) or INTRO.search(text):
            filtered["unclear"] += 1
            continue
        visual, audio, speech, chat_score, heat_score = [
            value(s, k) for k in ["motion", "audio", "speech", "chat", "replay"]
        ]
        if inside and speech >= 0.58 and len(inside) < 5 and visual < 0.72:
            filtered["unclear"] += 1
            continue
        if inside and QUESTION.search(inside[-1][2]):
            filtered["boundary"] += 1
            continue
        if not framing and max(chat_score, heat_score) < 0.6:
            filtered["weak"] += 1
            continue
        cues = quotes(inside, t)
        opening = 2 if t - a >= 4 and (not inside or inside[0][0] - a < 2 or visual > 0.7) else 1
        setup = 2 if t - a >= 4 and b - t >= 2 else 1
        payoff = 2 if max(heat_score, chat_score) > 0.53 or visual > 0.7 or speech > 0.8 else 1
        clarity = (
            2
            if visual > 0.58
            or (
                len(inside) >= 5
                and mean([w[3] if w[3] is not None else 0.9 for w in inside]) >= 0.68
            )
            else 1
        )
        scores = [opening, setup, payoff, clarity, 2 if framing else 1]
        score = sum(scores)
        if score < 8:
            filtered["weak"] += 1
            continue
        reasons = [label for v, label in sorted(s.values(), key=lambda x: -x[0]) if v >= 0.4]
        title = (
            cues[0]
            if cues
            else "Chat reaction"
            if chat_score > 0.55
            else "Replay peak"
            if heat_score > 0.55
            else "Visual reaction"
            if visual > 0.55
            else "Spoken reaction"
        )
        # Context and strength are independent. An arbitrary duration never earns a bonus.
        merit = weight + 0.17 * score
        signature = re.findall(r"\w+", text.casefold())
        grams = set(zip(signature, signature[1:], signature[2:])) if len(signature) >= 9 else set()
        candidates.append(
            (
                merit,
                grams,
                dict(
                    start=a,
                    end=b,
                    peak=round(t, 3),
                    score=score,
                    detail=scores,
                    signals=reasons,
                    quotes=cues,
                    title=title,
                    ending=ending,
                    evidence={k: round(v, 3) for k, (v, _) in s.items() if v >= 0.4},
                    uncertain=False,
                    review=any(w[3] is not None and w[3] < 0.55 for w in inside),
                    speech=len(inside),
                ),
            )
        )
    selected = []
    signatures = []
    # Do not fill a quota. Preserve strong events and discard the weaker tail
    # when a stream has many high-evidence moments.
    floor = max(0, q([w for w, _, _ in candidates], 0.85) * 0.70) if len(candidates) >= 6 else 0
    for merit, grams, c in sorted(candidates, key=lambda x: -x[0]):
        if merit < floor:
            filtered["weak"] += 1
            continue
        overlaps = any(
            c["start"] < p["end"] + 1.5 and c["end"] > p["start"] - 1.5 for p in selected
        )
        repeated = grams and any(
            len(grams & g) / max(1, min(len(grams), len(g))) > 0.72 for g in signatures
        )
        if overlaps or repeated:
            filtered["duplicate"] += 1
            continue
        selected.append(c)
        if grams:
            signatures.append(grams)
    if report is not None:
        report.update(leads=len(leads), kept=len(selected), rejections=dict(filtered))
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
