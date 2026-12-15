"""Fetch selected YouTube storyboard sheets without video/audio or chat downloads.
Run using the existing collector virtual environment (yt-dlp, Deno) plus Pillow.
Only approximate storyboard timestamps are available; do not use for precise cuts.
"""
from __future__ import annotations
import argparse, bisect, hashlib, io, json, math, os, sys, zipfile
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image, ImageDraw
import youtube_source as yt

MAX_SHEET=4*1024*1024
MAX_PIXELS=12_000_000
CACHE_LIMIT=64*1024*1024

def layouts(info):
    for f in info.get('formats') or []:
        if f.get('protocol')!='mhtml' or f.get('format_note')!='storyboard': continue
        try:
            w,h,c,r=(int(f[k]) for k in ('width','height','columns','rows'));fps=float(f['fps']); fragments=f['fragments']
            if min(w,h,c,r)<=0 or w*h*c*r>MAX_PIXELS or not math.isfinite(fps) or fps<=0 or not fragments:continue
            if len(fragments)>10000:continue
            ends=[];t=0
            for frag in fragments:
                dur=float(frag['duration'])
                if not math.isfinite(dur) or dur<=0:raise ValueError('invalid sheet duration')
                t+=dur;ends.append(t)
            if abs(t-float(info['duration']))>max(2,float(info['duration'])*.001):continue
            yield dict(width=w,height=h,columns=c,rows=r,fps=fps,fragments=fragments,ends=ends,format_id=f['format_id'])
        except (KeyError,TypeError,ValueError,OverflowError):continue

def choose(info, ranges, max_sheets=24, max_bytes=24*1024*1024, *, spread=False):
    if not 1<=max_sheets<=200 or not 1<=max_bytes<=128*1024*1024: raise ValueError('invalid sheet budget')
    choices=list(layouts(info))
    if not choices:return None,[]
    # Prefer legible frames, then cadence; a storyboard is coarse by nature.
    # Prefer a useful cadence (<=10s) over an unnecessarily sparse HD grid.
    # If all layouts are sparse, choose the fastest legible one.
    layout=max(choices,key=lambda f:(f['width']>=80 and f['height']>=40, f['fps']>=.1, min(f['width'],320)*min(f['height'],180) if f['fps']>=.1 else f['fps'], f['fps']))
    ends=layout['ends']; picked=[]; seen=set(); groups=[]
    if spread and len(ranges)==1 and ranges[0][0]==0 and ranges[0][1]==info['duration']:
        # Endpoint-first progressive coverage; a byte-budget interruption
        # leaves a broadly distributed prefix instead of just early footage.
        midpoints=[(a+b)/2 for a,b in zip([0]+ends[:-1],ends)]
        order=[0]; remaining=set(range(1,len(ends)))
        distance=[abs(t-midpoints[0]) for t in midpoints]
        while remaining and len(order)<max_sheets:
            i=max(remaining,key=lambda j:(distance[j],-j)); remaining.remove(i);order.append(i)
            for j in remaining:distance[j]=min(distance[j],abs(midpoints[j]-midpoints[i]))
        return layout,order
    if len(ranges)==1 and ranges[0][0]==0 and ranges[0][1]==info['duration'] and len(ends)>max_sheets:
        # A scan without a candidate plan should cover the timeline, including the end.
        return layout, [round(i*(len(ends)-1)/max(1,max_sheets-1)) for i in range(max_sheets)]
    for a,b in ranges:
        a,b=float(a),float(b)
        if not 0<=a<b<=float(info['duration']):raise ValueError('invalid range')
        lo=bisect.bisect_right(ends,a); hi=bisect.bisect_left(ends,b)
        # One sheet per range per round prevents the first long range from
        # exhausting the entire budget before other clips receive evidence.
        group=list(range(lo,min(hi+1,len(ends))))
        groups.append(group)
    for pos in range(max(map(len,groups),default=0)):
        for group in groups:
            if pos<len(group) and group[pos] not in seen:
                i=group[pos]; picked.append(i);seen.add(i)
                if len(picked)>=max_sheets: return layout,picked
    return layout,picked

def allowed(url):
    try:
        u=urlsplit(url);host=u.hostname or '';port=u.port
    except (ValueError,TypeError):return False
    return u.scheme=='https' and not u.username and not u.password and port in (None,443) and (host=='i.ytimg.com' or host.endswith('.ytimg.com'))

class SheetGeometryError(ValueError):
    def __init__(self, geometry):
        self.geometry=geometry
        super().__init__('unexpected storyboard dimensions')


def contact(raw,layout,index,ranges,duration):
    w,h,c,r=(layout[k] for k in ('width','height','columns','rows')); start=layout['ends'][index-1] if index else 0
    with Image.open(io.BytesIO(raw)) as img:
        # YouTube can crop BOTH axes on a final single-row sheet. Tiles keep their size.
        last = index == len(layout['ends'])-1
        # Some advertised thumbnail widths are rounded down by one pixel
        # (e.g. 159 or 79), whereas the CDN sheet contains exact 160/80-pixel
        # cells. Recover the full-width grid only if it divides exactly into
        # the advertised column count and differs by exactly one pixel.
        # Keep all row, frame-count and image-size checks below unchanged.
        if img.width % w and img.width % c == 0 and img.width // c == w + 1:
            w += 1
        columns, actual_rows = img.width//w, img.height//h
        # The advertised FPS can be a replay-wide average, not an exact
        # per-sheet cadence. E.g. 25 tiles at 250 s and fps=1746/17441
        # would otherwise ceil to 26. Allow only a small fractional mismatch
        # at the capacity boundary; do not accept missing rows/columns.
        count=(layout['ends'][index]-start)*layout['fps']
        capacity=columns*actual_rows
        expected=math.ceil(count-1e-6)
        if capacity < expected and 0 < count-capacity <= min(0.5,capacity*0.02):
            expected=capacity
        if (img.width%w or img.height%h or not 1<=actual_rows<=r or not 1<=columns<=c
                or (not last and (columns!=c or actual_rows!=r))
                or (columns!=c and actual_rows!=1) or capacity < expected
                or img.width*img.height>MAX_PIXELS):
            # Numeric geometry only: never include signed URLs or provider text.
            raise SheetGeometryError(dict(width=img.width,height=img.height,tile_width=w,tile_height=h,
                columns=c,rows=r,expected_frames=expected,estimated_frames=round(count,4),actual_capacity=capacity))
        c=columns
        img=img.convert('RGB'); frames=[]
        for j in range(c*actual_rows):
            # yt-dlp derives FPS from count / duration; timestamps approximate.
            t=start+j/layout['fps']
            if t>=duration or t>=layout['ends'][index]:break
            if not any(a<=t<=b for a,b in ranges):continue
            x=(j%c)*w;y=(j//c)*h; frame=img.crop((x,y,x+w,y+h));frames.append((t,frame))
    if not frames:return None,[]
    cw,ch= min(w,320),max(1,round(h*min(w,320)/w)); cols=min(4,len(frames)); rows=math.ceil(len(frames)/cols)
    sheet=Image.new('RGB',(cols*cw,rows*(ch+20)),(24,24,24)); draw=ImageDraw.Draw(sheet); times=[]
    for k,(t,im) in enumerate(frames):
        x=k%cols*cw;y=k//cols*(ch+20);sheet.paste(im.resize((cw,ch),Image.Resampling.LANCZOS),(x,y));draw.text((x+3,y+ch+3),f'~{int(t)//3600}:{int(t)//60%60:02}:{int(t)%60:02}',fill='white');times.append(round(t,3))
    buf=io.BytesIO();sheet.save(buf,format='JPEG',quality=86);return buf.getvalue(),times

def cache_key(info,layout,index):
    # No signed image URLs or credentials are stored. Layout changes invalidate cache.
    key=[info['id'],info['duration'],*[layout[k] for k in ('format_id','width','height','columns','rows','fps','ends')],index]
    return hashlib.sha256(json.dumps(key,separators=(',',':')).encode()).hexdigest()+'.sheet'


def cache_put(folder,name,raw):
    if folder is None:return
    try:
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/name;tmp=target.with_suffix('.part');tmp.write_bytes(raw);tmp.replace(target)
        files=sorted(((p.stat().st_mtime,p.stat().st_size,p) for p in folder.glob('*.sheet') if p.is_file()),key=lambda x:x[0]);total=sum(x[1] for x in files)
        for _,size,p in files:
            if total<=CACHE_LIMIT:break
            p.unlink(missing_ok=True);total-=size
    except OSError:pass # Collection must still work without a cache.


class StopVisuals(Exception):
    """A terminal budget/access error; never try another storyboard URL."""
    def __init__(self, code, received=0):
        self.code,self.received=code,received
        super().__init__(code)

def collect(info,ranges,fetch,output,max_sheets=24,max_bytes=24*1024*1024,*,cache_dir=None,notify=None,spread=False,prior_attempt=None):
    ranges=[(float(a),float(b)) for a,b in ranges]
    if not ranges or any(not 0<=a<b<=float(info['duration']) for a,b in ranges):raise ValueError('invalid range')
    layout,picks=choose(info,ranges,max_sheets,max_bytes,spread=spread); output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    cache_dir=Path(cache_dir) if cache_dir is not None else None
    report=dict(schema=2,video_id=info['id'],duration=info['duration'],ranges=ranges,approximate_timestamps=True,status='unavailable',sheets=[],errors=[],bytes_downloaded=0,bytes_reused=0)
    temp=output.with_suffix('.zip.part')
    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
        if layout:
            all_indices={i for a,b in ranges for i in range(bisect.bisect_right(layout['ends'],a),min(bisect.bisect_left(layout['ends'],b)+1,len(layout['ends'])))}
            report.update(format_id=layout['format_id'],frame_interval=1/layout['fps'],requested_sheets=len(picks),matching_sheets=len(all_indices),omitted_by_sheet_budget=len(all_indices)-len(picks))
            for pos,i in enumerate(picks,1):
                url=layout['fragments'][i]['url']; remaining=max_bytes-report['bytes_downloaded'];name=cache_key(info,layout,i);hit=False
                try:
                    if cache_dir is not None:
                        cached=cache_dir/name
                        try:
                            if cached.stat().st_size>MAX_SHEET:raise ValueError('oversized cache')
                            raw=cached.read_bytes();jpg,times=contact(raw,layout,i,ranges,info['duration']);report['bytes_reused']+=len(raw);hit=True
                            try:os.utime(cached,None)
                            except OSError:pass
                        except (OSError,ValueError,Image.DecompressionBombError):
                            try:cached.unlink(missing_ok=True)
                            except OSError:pass
                    if not hit:
                        if remaining<=0:report['errors'].append({'sheet':i,'error':'byte_budget'});continue
                        if not allowed(url):raise ValueError('non-storyboard URL')
                        raw=fetch(url,min(MAX_SHEET,remaining));report['bytes_downloaded']+=len(raw)
                        if len(raw)>min(MAX_SHEET,remaining):raise ValueError('size limit')
                        jpg,times=contact(raw,layout,i,ranges,info['duration']);cache_put(cache_dir,name,raw)
                    if jpg:
                        file=f'sheet_{i:05}.jpg';z.writestr(file,jpg);report['sheets'].append(dict(file=file,timestamps=times))
                except StopVisuals as exc:
                    report['bytes_downloaded']+=exc.received
                    report['errors'].append({'sheet':i,'error':exc.code})
                    report['stopped_early']=True
                    break
                except SheetGeometryError as exc:report['errors'].append({'sheet':i,'error':'geometry_mismatch','geometry':exc.geometry})
                except Exception as exc:report['errors'].append({'sheet':i,'error':type(exc).__name__})
                finally:
                    if notify:notify(pos,len(picks),hit)
            report['sheets'].sort(key=lambda row:row['timestamps'][0])
            report['status']='partial' if report['errors'] or report['omitted_by_sheet_budget'] else 'complete'
            if not report['sheets']:report['status']='no_frames'
            report['coverage']=[{'start':a,'end':b,'frames':sum(a<=t<=b for sheet in report['sheets'] for t in sheet['timestamps'])} for a,b in ranges]
            if report['status']=='complete' and any(not x['frames'] for x in report['coverage']):report['status']='partial'
        if prior_attempt is not None:
            report['prior_layout_attempt']=prior_attempt
            report['bytes_downloaded']+=prior_attempt['bytes_downloaded']
            report['bytes_reused']+=prior_attempt['bytes_reused']
        report['valid_sheets']=len(report['sheets'])
        report['usable_frames']=sum(len(s['timestamps']) for s in report['sheets'])
        z.writestr('storyboards.json',json.dumps(report,indent=2))
    temp.replace(output);return report


def publish_result(staged,output,status):
    """Do not replace a successful prior collection with an incomplete attempt."""
    staged,output=Path(staged),Path(output)
    if status!='complete' and output.exists():
        try:
            with zipfile.ZipFile(output) as z: previous=json.loads(z.read('storyboards.json'))
            if previous.get('status')=='complete':output=output.with_name(output.stem+'_partial.zip')
        except (OSError,ValueError,KeyError,zipfile.BadZipFile):pass
    staged.replace(output);return output


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('url');p.add_argument('--plan');p.add_argument('--output',required=True);p.add_argument('--max-sheets',type=int,default=24);p.add_argument('--max-mib',type=int,default=24);p.add_argument('--refresh',action='store_true');a=p.parse_args()
    from yt_dlp import YoutubeDL
    vid=yt.video_id(a.url);plan=json.loads(Path(a.plan).read_text(encoding='utf-8')) if a.plan else None
    if plan and plan['video_id']!=vid: raise ValueError('Wrong video plan')
    Path(a.output).parent.mkdir(parents=True,exist_ok=True)
    ranges=[(x['context_start'],x['context_end']) for x in plan['items']] if plan else None
    os.environ['PATH']=str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH','')
    class Log:
        def debug(self,msg):pass
        def warning(self,msg):pass
        def error(self,msg):pass
    try:
        with YoutubeDL(dict(compat_opts={'no-certifi'}, quiet=True,logger=Log(),noplaylist=True,skip_download=True,ignore_no_formats_error=True,socket_timeout=20,retries=1,extractor_retries=1,)) as ydl:
            info=ydl.extract_info(yt.watch(vid),download=False);yt.validate_info(info,vid)
            if ranges is None:
                ranges=[(0,float(info['duration']))]
            def fetch(url,limit):
                with ydl.urlopen(url) as response:
                    if not allowed(response.url):raise ValueError('unexpected redirect')
                    return response.read(limit+1)
            staged=Path(a.output).with_suffix('.staged.zip')
            result=collect(info,ranges,fetch,staged,a.max_sheets,a.max_mib*1024*1024,cache_dir=None if a.refresh else Path(a.output).parent.parent/'.visual-cache',notify=lambda n,total,hit:print(f'Storyboards {n}/{total}'+(' (cached)' if hit else ''),flush=True))
        dest=publish_result(staged,a.output,result['status'])
        print(f"{result['status']}: {len(result['sheets'])} contact sheets. Upload {dest}")
    except Exception as exc:
        # Do not expose signed CDN URLs in diagnostics.
        failure=Path(a.output).with_name(Path(a.output).stem+'_diagnostic.zip')
        with zipfile.ZipFile(failure,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('storyboards.json',json.dumps(dict(video_id=vid,status='metadata_failed',error=type(exc).__name__)))
        print(f'Collection failed ({type(exc).__name__}); upload {failure}')
        return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
