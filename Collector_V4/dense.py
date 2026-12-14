"""Measure evidence on short proxies. Levels and picture changes do not identify jokes."""
from array import array
import math
from pathlib import Path
import statistics
import subprocess
import sys

from sections import SectionError

FPS = 8
HZ = 20
PIXELS = 64 * 36
BLOCK = 16000 // HZ

def decode(path, seconds, *options):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '2',
           '-protocol_whitelist', 'file', '-i', str(Path(path).resolve()),
           '-filter_threads', '1', '-t', str(seconds), *options, 'pipe:1']
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=120).stdout


def bursts(levels, t0, rate, cutoff, spacing, limit=12):
    found = []
    for i in sorted(range(len(levels)), key=levels.__getitem__, reverse=True):
        if levels[i] < cutoff or len(found) >= limit:
            break
        t = round(t0+i/rate, 3)
        if all(abs(t-x[0]) >= spacing for x in found):
            found.append([t, levels[i]])
    return sorted(found)


def measure(path, meta, *, pcm_path=None):
    t0, t1 = meta['source_start'], meta['source_end']
    seconds = t1-t0
    if not 0 < seconds <= 160:
        raise SectionError('analysis_interval')
    data = decode(path, seconds, '-an', '-vf', 'fps=8,scale=64:36:flags=area,format=gray', '-f', 'rawvideo')
    n = len(data)//PIXELS
    if n < 2 or abs(n/FPS-seconds) > .35:
        raise SectionError('frame_count_mismatch')
    changes = [0.0]
    prev = data[:PIXELS]
    for i in range(1, n):
        frame = data[i*PIXELS:(i+1)*PIXELS]
        changes.append(round(sum(abs(a-b) for a,b in zip(frame,prev))/PIXELS, 2))
        prev = frame
    mid = statistics.median(changes)
    mad = statistics.median(abs(v-mid) for v in changes)
    threshold = round(max(12, mid+4*mad), 2)
    result = dict(source_start=t0, source_end=t1, fps=FPS, frame_change=changes,
                  large_changes=bursts(changes, t0, FPS, threshold, .625),
                  audio_available=meta['audio'])
    if not meta['audio']:
        return result
    pcm = decode(path, seconds, '-vn','-ar','16000','-ac','1','-f','s16le')
    if pcm_path is not None:
        pcm_path.write_bytes(pcm)
    samples = array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    levels = []
    for i in range(0, len(samples)-BLOCK+1, BLOCK):
        x = samples[i:i+BLOCK]
        energy = math.sumprod(x,x) if hasattr(math,'sumprod') else sum(v*v for v in x)
        power = energy / (BLOCK*32768**2)
        levels.append(round(10*math.log10(max(1e-10,power)),1))
    if not levels or abs(len(levels)/HZ-seconds) > .35:
        raise SectionError('audio_length_mismatch')
    median = statistics.median(levels)
    floor = max(-65, min(-32, median-10))
    quiet = []
    start = None
    for i, val in enumerate(levels+[1.0]):
        if val <= floor:
            if start is None:
                start = i
        elif start is not None:
            if i-start >= 5:
                quiet.append([round(t0+start/HZ,3), round(t0+i/HZ,3)])
            start = None
    result.update(audio_hz=HZ, rms_dbfs=levels, quiet_below_dbfs=floor, pauses=quiet,
                  peaks=bursts(levels,t0,HZ,max(-35,median+6),.7),
                  no_audible_signal=max(levels) < -65)
    return result


def suggest(item, evidence, words=()):
    """Leave room for the last reaction. Silence inside a word is never a cut."""
    a,b = item['start'], item['end']
    s,e = a,b
    notes = []
    def within_word(t):
        return any(x+.005 < t < y-.005 for x,y,*_ in words)
    def quiet_points(t,opening):
        pts = []
        for lo,hi in evidence['pauses']:
            # Enter the setup just before speech. Let the tail breathe.
            p = min(hi-.08, max(lo+.08, hi-.18 if opening else lo+.24))
            if not opening and lo+.08 <= t <= hi-.08:
                p=t
                if t-lo>1.2 and hi-lo>1.6:
                    # Do not let a near-silent reaction or a new shot vanish.
                    anchor=max([lo,item.get('payoff',b)]+
                               [y for x,y,*_ in words if lo<=y<=t]+
                               [u for u,_ in evidence['large_changes'] if lo<=u<=t])
                    candidate=max(anchor+.48,a+8,b-4)
                    if candidate<t-.5 and not within_word(candidate):
                        p=candidate
                        notes.append('check_quiet_visual_tail')
                    else:
                        notes.append('long_quiet_tail')
            if opening and lo+.08 <= t <= hi-.08 and t >= hi-.65:
                p=t
            low,high = ((max(a-1.4,item.get('hook',a)-2.8),min(a+.5,item.get('hook',a)))
                        if opening else (max(b-(4 if 'check_quiet_visual_tail' in notes else .25),item.get('payoff',b)),b+3))
            if low <= p <= high and not within_word(p):
                pts.append(p)
        return min(pts,key=lambda p: (abs(p-t),p)) if pts else None
    if not evidence.get('audio_available') or evidence.get('no_audible_signal'):
        notes.append('audio_missing' if not evidence.get('audio_available') else 'audio_inaudible')
    else:
        left,right = quiet_points(a,True),quiet_points(b,False)
        if left is None:
            notes.append('check_opening_by_ear')
        else:
            s=left
        if right is None:
            notes.append('check_final_reaction_by_ear')
        else:
            e=right
        if any(b-.6 <= t < b+1 for t,_ in evidence['peaks']):
            notes.append('audio_burst_near_end')
    if any(b-.5 <= t <= b+.75 for t,_ in evidence['large_changes']):
        notes.append('picture_change_near_end')
    if not (evidence['source_start'] <= s < e <= evidence['source_end'] and 8 <= e-s <= 90):
        s,e=a,b
        notes.append('retained_original_length')
    if within_word(s) or within_word(e):
        notes.append('possible_split_word')
    if not words:
        notes.append('no_word_timings')
    return dict(clip_id=item['clip_id'], start=round(s,3), end=round(e,3), flags=notes, verified=False)
