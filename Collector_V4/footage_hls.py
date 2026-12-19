"""Optional bounded HLS transport for authorised VOD footage.
Uses only provider-advertised, unencrypted media playlists; refuses access errors,
unknown timeline layouts, unbounded responses, and unsupported encryption.
"""
from __future__ import annotations
import argparse, contextlib, math, os, re, subprocess, sys, tempfile, json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin
import collect, footage_collect as base, sections, preview, youtube_source as yt
from sections import SectionError, MIB

MAX_MANIFEST=24*MIB  # Long VODs can have many thousands of long segment URLs.
MAX_SEGMENT=8*MIB
MAX_REQUESTS=600

@dataclass(frozen=True)
class Segment:
    first:int
    start:float
    end:float
    url:str
    init:str|None=None


def get_bytes(ydl,url,headers,budget,cap,*,manifest_kind=None):
    from yt_dlp.networking import Request
    if not sections.approved(url):raise SectionError('unexpected_media_host')
    object_cap=cap
    cap=min(cap,budget.limit-budget.received)
    record=None
    if manifest_kind is not None:
        record={'kind':manifest_kind,'object_cap_bytes':object_cap,'effective_cap_bytes':cap,'received_bytes':0}
        budget.diagnostics.setdefault('playlists',[]).append(record)
        budget.diagnostics['stage']='hls_'+manifest_kind+'_playlist'
    if cap<=0 or budget.requests>=MAX_REQUESTS:raise SectionError('media_budget')
    cap_error='hls_playlist_too_large' if manifest_kind is not None and object_cap<=budget.limit-budget.received else 'media_budget'
    budget.requests+=1
    safe={k:v for k,v in headers.items() if k.lower() in ('user-agent','referer','origin','accept','accept-language')}
    safe['Accept-Encoding']='identity'
    try:
        with ydl.urlopen(Request(url,headers=safe)) as resp:
            if resp.status in (401,403,429):raise SectionError('http_'+str(resp.status))
            if resp.status!=200:raise SectionError('unexpected_http_status')
            if not sections.approved(resp.url):raise SectionError('unexpected_media_host')
            if resp.headers.get('Content-Encoding','identity').lower()!='identity':raise SectionError('unexpected_encoding')
            raw=resp.headers.get('Content-Length')
            length=int(raw) if raw is not None else None
            if record is not None:record['content_length']=length
            if length is not None and length<=0:raise SectionError('empty_hls_response')
            if length is not None and length>cap:raise SectionError(cap_error)
            out=bytearray()
            while len(out)<cap:
                buf=resp.read(min(65536,cap-len(out)))
                if not buf:break
                out.extend(buf);budget.count(len(buf))
                if record is not None:record['received_bytes']=len(out)
                if length is not None and len(out)>=length:break
            if not out or (length is not None and len(out)!=length):raise SectionError('short_read')
            if length is None and len(out)==cap:raise SectionError(cap_error)
            return bytes(out)
    except SectionError:raise
    except Exception as exc:
        status=getattr(exc,'status',None)
        raise SectionError('http_'+str(status) if type(status) is int else 'hls_request_failed') from None


def parse_playlist(raw,url,duration):
    try: lines=[line.strip() for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
    except UnicodeError:raise SectionError('bad_hls_playlist') from None
    if not lines or lines[0]!='#EXTM3U' or '#EXT-X-ENDLIST' not in lines:raise SectionError('not_complete_hls_vod')
    if any(l.startswith(('#EXT-X-STREAM-INF','#EXT-X-BYTERANGE','#EXT-X-DISCONTINUITY','#EXT-X-GAP','#EXT-X-PART:','#EXT-X-SKIP:','#EXT-X-I-FRAMES-ONLY')) for l in lines):
        raise SectionError('unsupported_hls_layout')
    def target(rel):
        result=urljoin(url,rel)
        if not sections.approved(result):raise SectionError('unexpected_media_host')
        return result
    t=0.;pending=None;init=None;refs=[]
    for line in lines[1:]:
        if line.startswith('#EXT-X-KEY:'):
            if line[11:]!='METHOD=NONE':raise SectionError('encrypted_hls_refused')
        elif line.startswith('#EXT-X-MAP:'):
            m=re.fullmatch(r'#EXT-X-MAP:URI="([^"]+)"',line)
            if not m:raise SectionError('unsupported_hls_map')
            new=target(m[1]);
            if init is not None and init!=new:raise SectionError('unsupported_hls_map')
            init=new
        elif line.startswith('#EXTINF:'):
            if pending is not None:raise SectionError('bad_hls_playlist')
            try:pending=float(line.split(':',1)[1].split(',',1)[0])
            except ValueError:raise SectionError('bad_hls_duration') from None
            if not math.isfinite(pending) or not 0<pending<=45:raise SectionError('bad_hls_duration')
        elif not line.startswith('#'):
            if pending is None:raise SectionError('bad_hls_playlist')
            refs.append(Segment(len(refs),t,t+pending,target(line),init));t+=pending;pending=None
    if pending is not None or not refs or len(refs)>50000 or abs(t-duration)>2.5:
        raise SectionError('hls_duration_mismatch')
    if len({r.init for r in refs})!=1:raise SectionError('unsupported_hls_map')
    return refs


def choose_hls(info,language,resolution=360):
    if resolution not in (360,720,1080):raise SectionError("invalid_resolution")
    fmts=[f for f in info.get('formats',[]) if f.get('protocol') in ('m3u8','m3u8_native') and not f.get('has_drm') and sections.approved(f.get('url'))]
    def res(f):
        w,h=f.get('width'),f.get('height')
        return min(w,h) if type(w) is int and type(h) is int else 0
    videos=[f for f in fmts if f.get('acodec')=='none' and (f.get('vcodec') or '').startswith('avc1') and ((144<=res(f)<=360 and max(f['width'],f['height'])<=640) if resolution==360 else (res(f)==resolution and max(f['width'],f['height'])<=round(resolution*16/9)))]
    audios=[f for f in fmts if f.get('vcodec')=='none' and f.get('acodec')!='none' and (not language or not f.get('language') or f['language'].split('-')[0]==language)]
    if not videos or not audios:raise SectionError('hls_tracks_unavailable')
    v=min(videos,key=lambda f:(abs(res(f)-resolution),-(f.get('fps') or 0) if resolution!=360 else 0,-(f.get('tbr') or 0) if resolution!=360 else f.get('tbr') or 0,str(f.get('format_id'))))
    # Prefer the lower bitrate offered audio when known; preserve original language.
    a=min(audios,key=lambda f:((f.get('language') or '').split('-')[0]!=language,-(f.get('abr') or f.get('tbr') or 100) if resolution!=360 else f.get('abr') or f.get('tbr') or 100,str(f.get('format_id'))))
    return v,a

class HlsTrack:
    def __init__(self,ydl,fmt,budget,duration,kind,*,validated_refs=None):
        self.ydl,self.headers,self.budget,self.kind=ydl,fmt.get('http_headers') or {},budget,kind
        self.format_id=str(fmt.get('format_id',''))
        self.failure={'code':None}
        if validated_refs is not None:
            # In-memory parsed VOD references from the same validated formats.
            # No playlist bytes, previous connection, or old budget are reused.
            self.refs = validated_refs
            return
        self.refs=parse_playlist(get_bytes(ydl,fmt['url'],self.headers,budget,MAX_MANIFEST,manifest_kind=kind),fmt['url'],duration)
        budget.diagnostics['playlists'][-1]['segments']=len(self.refs)
    def select(self,a,b):
        if not 0<=a<b or b-a>160:raise SectionError('invalid_interval')
        refs=[r for r in self.refs if r.end>max(0,a-.35) and r.start<b+.35]
        if not refs or refs[0].start>a+.15 or refs[-1].end<b-.35:raise SectionError('incomplete_hls_index')
        if len(refs)==len(self.refs):raise SectionError('whole_track_refused')
        return refs
    def materialize(self,a,b,path):
        if self.failure['code']:raise SectionError(self.failure['code'])
        try:return self._materialize(a,b,path)
        except Exception as exc:
            self.failure['code']=base.reason(exc)
            raise
    def _materialize(self,a,b,path):
        self.budget.diagnostics['stage']='hls_'+self.kind+'_segments'
        refs=self.select(a,b)
        with tempfile.TemporaryDirectory(dir=path.parent,prefix='hls-') as temp:
            root=Path(temp);duration=refs[-1].end-refs[0].start
            lines=['#EXTM3U','#EXT-X-VERSION:7','#EXT-X-TARGETDURATION:'+str(math.ceil(max(r.end-r.start for r in refs))),'#EXT-X-MEDIA-SEQUENCE:0','#EXT-X-PLAYLIST-TYPE:VOD']
            before=self.budget.received
            if refs[0].init:
                (root/'init.mp4').write_bytes(get_bytes(self.ydl,refs[0].init,self.headers,self.budget,MAX_SEGMENT));lines.append('#EXT-X-MAP:URI="init.mp4"')
            for i,r in enumerate(refs):
                blob=get_bytes(self.ydl,r.url,self.headers,self.budget,MAX_SEGMENT)
                # Standard MPEG-TS or fragmented MP4 only. No remote playlist nesting.
                if refs[0].init:ext='m4s'
                elif blob[:1]==b'\x47':ext='ts'
                elif self.kind=='audio' and (blob[:3]==b'ID3' or (len(blob)>1 and blob[0]==255 and blob[1]&0xF6==0xF0)):ext='aac'
                else:raise SectionError('unsupported_hls_segment')
                name=f'seg{i:04}.{ext}';(root/name).write_bytes(blob)
                lines.extend([f'#EXTINF:{r.end-r.start:.9f},',name])
            lines.append('#EXT-X-ENDLIST');manifest=root/'local.m3u8';manifest.write_text('\n'.join(lines)+'\n',encoding='ascii')
            # FFmpeg is strictly local; only fetched segments may be decoded.
            typ='v' if self.kind=='video' else 'a'
            args=['ffmpeg','-hide_banner','-nostdin','-loglevel','error','-y','-protocol_whitelist','file','-allowed_extensions','ALL','-i',str(manifest),'-map',f'0:{typ}:0','-c','copy','-output_ts_offset',f'{refs[0].start:.9f}','-avoid_negative_ts','disabled','-map_metadata','-1','-f','mp4',str(path)]
            proc=subprocess.run(args,capture_output=True,timeout=120)
            if proc.returncode:raise SectionError('hls_remux_failed')
            _,streams=preview.probe(path)
            track=streams.get(self.kind,{})
            try:actual=float(track['duration']);first=float(track['start_time'])
            except (KeyError,ValueError,TypeError):raise SectionError('hls_timeline_unverified') from None
            if not all(map(math.isfinite,(actual,first))) or abs(actual-duration)>.5 or abs(first-refs[0].start)>.25:raise SectionError('hls_timeline_unverified')
        return dict(index_start=round(refs[0].start,6),index_end=round(refs[-1].end,6),fragments=len(refs),bytes=self.budget.received-before,transport='hls',format_id=self.format_id)

@contextlib.contextmanager
def open_hls(plan,budget):
    from yt_dlp import YoutubeDL
    os.environ['PATH']=str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH','')
    logger=collect.Logger()
    opts=dict(compat_opts={'no-certifi'},quiet=True,noprogress=True,logger=logger,noplaylist=True,skip_download=True,socket_timeout=20,retries=0,extractor_retries=0,check_formats=False)
    with YoutubeDL(opts) as ydl:
        info=ydl.extract_info(yt.watch(plan['video_id']),download=False)
        yt.validate_info(info,plan['video_id'],plan['duration'])
        if any('access_restricted' in k or 'rate_limited' in k or 'http_forbidden' in k for k in logger.events):raise SectionError('provider_access_refused')
        v,a=choose_hls(info,plan.get('language') or yt.original_language(info))
        print('Advertised HLS formats:',v.get('format_id'),a.get('format_id'),flush=True)
        tracks={kind:HlsTrack(ydl,fmt,budget,plan['duration'],kind) for kind,fmt in [('video',v),('audio',a)]}
        failure={'code':None}
        for track in tracks.values():track.failure=failure
        yield tracks


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',type=Path,default=Path(__file__).with_name('Footage_Plan_iqaqNA77Vj0_V44.json'))
    p.add_argument('--output',type=Path,default=Path(__file__).parent/'Results_V44_HLS')
    p.add_argument('--max-mib',type=int,choices=range(1,129),default=64,metavar='1..128')
    p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
    a=p.parse_args()
    if not base.visual_collect.check_version() or collect.COLLECTOR_VERSION!=base.VERSION:return 2
    if not a.worker:
        py=Path(__file__).parent/'.collector-env'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        if not py.is_file():print('Existing collector environment not found; use your existing collector folder.');return 2
        return subprocess.call([str(py),str(Path(__file__).resolve()),'--worker',*sys.argv[1:]])
    try:
        plan=json.loads(a.plan.read_text('utf-8-sig'));base.jobs_for(plan);base.initial(plan)
    except (OSError,ValueError,TypeError,KeyError):p.error('Invalid or missing footage plan.')
    # Independent folder/cache keeps failed HTTPS diagnostics intact.
    report,_=base.collect_ranges(plan,a.output,max_mib=a.max_mib,provider=open_hls)
    return 0 if report['status']=='complete' else 1
if __name__=='__main__':raise SystemExit(main())
