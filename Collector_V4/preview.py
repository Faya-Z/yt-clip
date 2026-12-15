"""Render bounded review proxies or explicit HD sources from validated fragments."""
from __future__ import annotations
import json
import math
import re
import subprocess
import os
import sys
from pathlib import Path

from sections import SectionError, MIB


def probe(path):
    command = ['ffprobe', '-v', 'error', '-protocol_whitelist', 'file',
               '-show_entries', 'stream=codec_type,start_time,duration,width,height:format=start_time,duration',
               '-of', 'json', str(Path(path).resolve())]
    data = json.loads(subprocess.run(command, capture_output=True, timeout=45, check=True).stdout)
    streams = {}
    for track in data['streams']:
        if track['codec_type'] not in streams:
            streams[track['codec_type']] = track
    return data['format'], streams


def validate_proxy(path, seconds, resolution=360):
    if not path.is_file() or not 100 < path.stat().st_size <= (24 if resolution==360 else 256)*MIB:
        raise SectionError('invalid_output_size')
    meta, tracks = probe(path)
    if 'video' not in tracks:
        raise SectionError('missing_video')
    for typ in ('audio', 'video'):
        if typ not in tracks:
            continue
        d = float(tracks[typ].get('duration', 0))
        t = float(tracks[typ].get('start_time', -1))
        if not abs(d-seconds) <= .25 or not abs(t) <= .15:
            raise SectionError('short_or_shifted_proxy')
    w,h=tracks['video']['width'],tracks['video']['height']
    if not all(type(v) is int and v>0 for v in (w,h)) or min(w,h)>resolution or max(w,h)>round(resolution*16/9):
        raise SectionError('unexpected_proxy')
    return dict(duration=round(float(meta['duration']), 5), audio='audio' in tracks,width=w,height=h)


def render(target, a, b, *, local=None, tracks=None, duration=None, resolution=360, progress=None):
    if resolution not in (360,720,1080):raise SectionError("invalid_resolution")
    long_side=round(resolution*16/9)
    scale=f"scale=w='min(if(gte(iw,ih),{long_side},{resolution}),iw)':h='min(if(gte(iw,ih),{resolution},{long_side}),ih)':force_original_aspect_ratio=decrease:"
    if not 0 <= a < b or b-a > 160:
        raise SectionError('invalid_interval')
    n=2 if resolution==360 else max(2,min(8,(os.cpu_count() or 4)-1))
    args = ['ffmpeg', '-hide_banner', '-nostdin', '-nostats', '-y', '-xerror',
            '-copyts', '-filter_complex_threads', str(min(n,4))]
    shifts = {}
    if local is not None:
        meta, streams = probe(local)
        length = float(meta['duration'])
        if not math.isfinite(length) or abs(length-duration) > 2.5 or 'video' not in streams:
            raise SectionError('recording_mismatch')
        args += ['-start_at_zero','-ss',str(max(0,a-2)), '-protocol_whitelist','file',
                 '-threads',str(n),'-i',str(Path(local).resolve())]
        shifts['video'] = (0, 0.0)
        if 'audio' in streams:
            shifts['audio'] = (0, 0.0)
    else:
        for i, (typ, (path, part)) in enumerate(tracks.items()):
            _, streams = probe(path)
            if typ not in streams:
                raise SectionError('wrong_track')
            first_pts = float(streams[typ]['start_time'])
            offset = first_pts - part['index_start']
            if not abs(offset) <= .25:
                # An ambiguous origin cannot support source-time editing.
                raise SectionError('index_pts_mismatch')
            part.update(first_pts=first_pts, pts_offset=round(offset,6))
            shifts[typ] = (i, offset)
            args += ['-protocol_whitelist','file','-threads',str(n),'-i',str(path.resolve())]
    filters = []
    for typ, (idx, delta) in shifts.items():
        t = a+delta
        trim = f'start={t:.6f}:end={b+delta:.6f}'
        if typ == 'video':
            filters.append(f'[{idx}:v:0]trim={trim},setpts=PTS-({t:.6f})/TB,'
                           +scale+'force_divisible_by=2,setsar=1,showinfo'+(',fps=24:start_time=0' if resolution==360 else '')+'[v]')
        else:
            filters.append(f'[{idx}:a:0]atrim={trim},asetpts=PTS-({t:.6f})/TB,'
                           'ashowinfo,aresample=44100:async=1:first_pts=0[a]')
    args += ['-filter_complex',';'.join(filters),'-map','[v]','-c:v','libx264','-preset','veryfast' if resolution==360 else 'superfast',
             '-threads',str(n),'-crf','23' if resolution==360 else '16','-maxrate','850k' if resolution==360 else '16M','-bufsize','1250k' if resolution==360 else '24M','-pix_fmt','yuv420p']
    if 'audio' in shifts:
        args += ['-map','[a]','-c:a','aac','-b:a','80k' if resolution==360 else '192k','-ac','2']
    args += ['-t',f'{b-a:.6f}','-map_metadata','-1','-map_chapters','-1','-movflags','+faststart',
             '-fs',str((24 if resolution==360 else 256)*MIB-65536),'-f','mp4',str(target)]
    if resolution==360:
        proc = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=240)
        if proc.returncode:raise SectionError('decode_failed')
        logs = proc.stderr.decode('utf-8', 'replace')
    else:
        # Use actual output timestamps, while retaining original first-sample evidence.
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
        import export_progress_v81 as ep
        first=[]
        def inspect(stream):
            for raw in stream:
                if b'pts_time:' in raw and re.search(rb'\bn:\s*0\s+pts:',raw):first.append(raw.decode('utf-8','replace'))
        try:ep.run_ffmpeg(args,duration=b-a,phase='preparing_source',callback=progress,timeout=600,inspect_stderr=inspect)
        except ValueError as exc:raise SectionError('decode_failed') from exc
        logs=''.join(first)
    starts = {}
    for typ in shifts:
        f = 'showinfo' if typ == 'video' else 'ashowinfo'
        match = re.search(r'Parsed_'+f+r'_[^\n]+?\bn:\s*0\s+pts:\s*-?\d+\s+pts_time:\s*([\d.eE+-]+)', logs)
        if not match or not abs(float(match[1])) <= .15:
            raise SectionError('first_sample_outside_tolerance')
        starts[typ] = round(a + float(match[1]), 5)
    meta = validate_proxy(target, b-a,resolution)
    if meta['audio'] != ('audio' in shifts):
        raise SectionError('missing_audio')
    return meta | dict(first_source_pts=starts, source_start=a, source_end=b)
