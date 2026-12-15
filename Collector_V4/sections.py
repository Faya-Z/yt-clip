"""Small, bounded ISO-BMFF range reader for separate indexed YouTube tracks.

No fallback to an unbounded network reader. Each interval is half open. Only
the init segment, global sidx and complete overlapping fragments are needed.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
import struct
import threading
from urllib.parse import urlsplit

MIB = 1024**2


class SectionError(ValueError):
    """Only pass fixed, non-sensitive reason codes here."""


class Budget:
    def __init__(self, limit):
        if type(limit) is not int or not 0 < limit <= 512 * MIB:
            raise SectionError('invalid_budget')
        self.limit, self.reserved, self.received, self.requests = limit, 0, 0, 0
        self.lock = threading.Lock()
        self.diagnostics = {}  # Safe, non-URL transport metadata.
        self.on_count = None

    def reserve(self, size):
        with self.lock:
            if size <= 0 or self.reserved + size > self.limit:
                raise SectionError('media_budget')
            self.requests += 1
            self.reserved += size  # Keep failed reservations too.

    def count(self, size):
        with self.lock:
            self.received += size
            received = self.received
        if self.on_count is not None:self.on_count(received)


def approved(url):
    try:
        u = urlsplit(url)
        return (u.scheme == 'https' and u.username is None and u.password is None
                and u.port in (None, 443) and (u.hostname or '').endswith('.googlevideo.com'))
    except (TypeError, ValueError):
        return False


class RangeSource:
    """The opener is injected so the exact transport can also be fixture-tested."""
    def __init__(self, opener, budget, size=None):
        self.opener, self.budget, self.size = opener, budget, size

    def read(self, start, end):
        if not 0 <= start < end or end - start > 4*MIB or (self.size and end > self.size):
            raise SectionError('invalid_range')
        if start==0 and end==self.size:
            raise SectionError('whole_track_refused')
        self.budget.reserve(end - start)
        try:
            with self.opener(start, end - 1) as resp:
                if resp.status != 206:
                    raise SectionError('range_ignored')
                if not approved(resp.url):
                    raise SectionError('unexpected_media_host')
                m = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', resp.headers.get('Content-Range', ''))
                if not m or tuple(map(int, m.groups()[:2])) != (start, end - 1):
                    raise SectionError('wrong_content_range')
                total = int(m[3])
                if total < end or (self.size is not None and self.size != total):
                    raise SectionError('source_changed')
                if start==0 and total==end:
                    raise SectionError('whole_track_refused')
                if (resp.headers.get('Content-Encoding', 'identity').lower() != 'identity'
                        or int(resp.headers.get('Content-Length', end-start)) != end-start):
                    raise SectionError('wrong_content_length')
                self.size = total
                data = bytearray()
                while len(data) < end-start:
                    chunk = resp.read(min(65536, end-start-len(data)))
                    if not chunk:
                        raise SectionError('short_read')
                    self.budget.count(len(chunk))
                    data.extend(chunk)
                return bytes(data)
        except SectionError:
            raise
        except Exception as exc:
            status = getattr(exc, 'status', None)
            reason = 'http_' + str(status) if type(status) is int else 'media_request_failed'
            raise SectionError(reason) from None


def remote(ydl, fmt, budget):
    from yt_dlp.networking import Request
    if not approved(fmt.get('url')):
        raise SectionError('unexpected_media_host')
    def opener(a, b):
        headers = {k: v for k, v in (fmt.get('http_headers') or {}).items()
                   if k.lower() in ('user-agent', 'referer', 'origin', 'accept', 'accept-language')}
        headers.update({'Range': f'bytes={a}-{b}', 'Accept-Encoding': 'identity'})
        return ydl.urlopen(Request(fmt['url'], headers=headers))
    return RangeSource(opener, budget, fmt.get('filesize') or None)


def choose(info, language):
    candidates = [f for f in info.get('formats', []) if f.get('protocol') == 'https'
                  and not f.get('has_drm') and approved(f.get('url'))]
    def dimensions(f):
        h,w=f.get('height'),f.get('width')
        if type(h) is not int or h<=0: return (0,0)
        if type(w) is not int or w<=0: return (h,h)  # legacy metadata
        return min(w,h),max(w,h)
    video = [f for f in candidates if f.get('ext') == 'mp4' and f.get('acodec') == 'none'
             and 144 <= dimensions(f)[0] <= 480 and dimensions(f)[1]<=854
             and (f.get('vcodec') or '').startswith(('avc1','av01'))]
    audio = [f for f in candidates if f.get('ext') in ('m4a', 'mp4') and f.get('vcodec') == 'none'
             and (f.get('acodec') or '').startswith('mp4a')
             and (not language or not f.get('language') or f['language'].split('-')[0] == language)]
    if not video or not audio:
        raise SectionError('indexed_tracks_unavailable')
    v = min(video, key=lambda f: (abs(dimensions(f)[0]-360), not f['vcodec'].startswith('avc1'), f.get('tbr') or 0))
    a = max(audio, key=lambda f: ((f.get('language') or '').split('-')[0] == language,
                                  f.get('language_preference') or 0, 'drc' not in f['format_id'],
                                  -abs((f.get('abr') or 0)-128)))
    return v, a


@dataclass(frozen=True)
class Fragment:
    start: float
    end: float
    first: int
    stop: int


def parse_sidx(data, box_end, total):
    """Parse a flat version 0/1 segment index. Reject subindexes and bad sizes."""
    if len(data) < 24 or data[0] not in (0, 1):
        raise SectionError('bad_sidx')
    scale = int.from_bytes(data[8:12], 'big')
    width = 4 if data[0] == 0 else 8
    base = 12 + 2*width
    t = int.from_bytes(data[12:12+width], 'big')
    offset = box_end + int.from_bytes(data[12+width:base], 'big')
    count = int.from_bytes(data[base+2:base+4], 'big')
    if not scale or not count or len(data) != base+4+12*count:
        raise SectionError('bad_sidx')
    refs = []
    for size, duration, _sap in struct.iter_unpack('>III', data[base+4:]):
        if (size & 0x80000000 or not size or not duration or offset+size > total
                or duration > 45*scale):
            raise SectionError('unsupported_fragment')
        refs.append(Fragment(t/scale, (t+duration)/scale, offset, offset+size))
        t += duration
        offset += size
    return refs


class IndexedTrack:
    def __init__(self, source, duration):
        self.source = source
        self.head = b''
        self.refs = []
        def through(stop):
            if stop > MIB:
                raise SectionError('no_global_sidx')
            if len(self.head) < stop:
                target = min(source.size-1 if source.size else MIB, max(stop, 16*1024))
                if target < stop:
                    raise SectionError('short_index')
                self.head += source.read(len(self.head), target)
        pos = 0
        seen = set()
        for _ in range(32):
            through(pos+8)
            size, typ = struct.unpack_from('>I4s', self.head, pos)
            header = 8
            if size == 1:
                through(pos+16)
                size = struct.unpack_from('>Q', self.head, pos+8)[0]
                header = 16
            if size < header or typ in (b'moof', b'mdat'):
                raise SectionError('no_global_sidx')
            through(pos+size)
            if typ == b'sidx':
                if not {b'ftyp', b'moov'} <= seen:
                    raise SectionError('missing_init')
                self.init = self.head[:pos]
                self.refs = parse_sidx(self.head[pos+header:pos+size], pos+size, source.size)
                if (self.refs[0].start > 0.5 or not math.isfinite(duration)
                        or abs(self.refs[-1].end-duration) > 2.5):
                    raise SectionError('index_duration_mismatch')
                return
            seen.add(typ)
            pos += size
        raise SectionError('no_global_sidx')

    def select(self, a, b):
        if not 0 <= a < b or b-a > 160:
            raise SectionError('invalid_interval')
        # One extra decode interval of lead and tail makes codec priming safe.
        refs = [r for r in self.refs if r.end > max(0, a-.35) and r.start < b+.35]
        if not refs or refs[0].start > a+.15 or refs[-1].end < b-.35:
            raise SectionError('incomplete_index')
        if len(refs) == len(self.refs):
            raise SectionError('whole_track_refused')
        return refs

    def materialize(self, a, b, path):
        refs = self.select(a, b)
        start = refs[0].first
        end = refs[-1].stop
        if end-start > 48*MIB:
            raise SectionError('section_too_large')
        with path.open('wb') as dst:
            dst.write(self.init)
            if start < len(self.head):
                dst.write(self.head[start:end])
                start = min(end, len(self.head))
            while start < end:
                stop = min(end, start+4*MIB)
                dst.write(self.source.read(start, stop))
                start = stop
        return dict(index_start=round(refs[0].start, 6), index_end=round(refs[-1].end, 6),
                    fragments=len(refs), bytes=end-refs[0].first)
