"""Bounded, explicitly approved per-clip HD HLS retrieval and local export.
No inference, no full replay download, no publishing, no automatic retry/fallback.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import framing_v65 as framing
import subtitles_v66 as subtitles
import collect, footage_collect as base, media_collect_v46 as media, preview, sections, youtube_source as yt
from sections import SectionError, MIB

VERSION=1
MAX_FILE=256*MIB

def trim_range(start_ms,end_ms,duration):
    if start_ms is None and end_ms is None:return None
    if type(start_ms) is not int or type(end_ms) is not int or not 0<=start_ms<end_ms<=round(duration*1000) or end_ms-start_ms<1000:raise ValueError('Invalid export trim (minimum 1 second within the preview)')
    return None if start_ms==0 and end_ms==round(duration*1000) else (start_ms,end_ms)

def variant(mode,x,y,text="",placement="top",size=65,subtitle_data=None,subtitle_size=54,trim=None):
    if mode not in ('fit','crop','original','track') or any(type(n) is not int or not 0<=n<=100 for n in (x,y)):raise ValueError('Invalid framing')
    text=framing.validate_overlay(text,placement,size)
    name=f'{mode}-{x}-{y}' if mode in ('crop','track') else mode
    if text:name+='-text-'+hashlib.sha256(json.dumps([text,placement,size],ensure_ascii=False).encode()).hexdigest()[:20]
    if subtitle_data: name+='-sub-'+subtitles.key(subtitle_data,subtitle_size)
    if trim:name+='-cut-'+hashlib.sha256(json.dumps(list(trim)).encode()).hexdigest()[:20]
    return name

def request(manifest,clip,resolution,mode,x=50,y=50,max_mib=192,*,verify=True):
    manifest=Path(manifest)
    if manifest.stat().st_size>2*MIB:raise ValueError('Oversized manifest')
    data=json.loads(manifest.read_text('utf-8-sig'))
    if data.get('schema')!=1 or not re.fullmatch(r'c[0-9]{3,6}',clip) or type(resolution) is not int or resolution not in (720,1080) or type(max_mib) is not int or not 32<=max_mib<=256:raise ValueError('Invalid export settings')
    vid=data['video_id'];yt.watch(vid);duration=data['source_duration']
    candidates=[c for c in data['clips'] if c.get('clip_id')==clip and c.get('file')==clip+'.mp4']
    if len(candidates)!=1:raise ValueError('Clip not listed')
    c=candidates[0];a,b=c['start'],c['end']
    if not all(map(base.number,(a,b,duration))) or not 0<=a<b<=duration<=86400 or not 1<=b-a<=100 or b-a>=duration*.89:raise ValueError('Invalid or whole-replay interval')
    if not re.fullmatch('[a-f0-9]{64}',c.get('sha256','')):raise ValueError('Missing preview identity')
    f=manifest.parent/c['file']
    if f.resolve().parent!=manifest.parent.resolve() or not f.is_file() or (verify and base.sha(f)!=c['sha256']):raise ValueError('Preview identity mismatch')
    v=variant(mode,x,y)
    identity=dict(schema=VERSION,video_id=vid,duration=duration,clip_id=clip,start=a,end=b,resolution=resolution,preview_sha256=c['sha256'],manifest_sha256=base.sha(manifest))
    return identity,v

def video_filter(mode,resolution,x=50,y=50):
    variant(mode,x,y)
    if resolution not in (720,1080):raise ValueError('Invalid resolution')
    w,h=resolution,round(resolution*16/9)
    if mode=='original':return 'setsar=1'
    if mode=='fit':return f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1'
    # Crop in source coordinates first; preserve a user-selected normalized focus.
    return (f"crop=w='trunc(min(iw,ih*9/16)/2)*2':h='trunc(min(ih,iw*16/9)/2)*2':"
            f"x='(iw-ow)*{x/100:.4f}':y='(ih-oh)*{y/100:.4f}',scale={w}:{h},setsar=1")

def validate_source(path,identity):
    info=preview.validate_proxy(path,identity['end']-identity['start'],identity['resolution'])
    if min(info['width'],info['height'])!=identity['resolution'] or not info['audio']:raise SectionError('requested_hd_or_audio_missing')
    return info

def source_cache(root,identity,max_mib,*,local=None,provider=media.open_media,progress=None):
    root.mkdir(parents=True,exist_ok=True);target=root/'source.mp4';record=root/'source.json';marker=root/'attempt.json'
    if record.exists():
        saved=json.loads(record.read_text('utf-8'))
        if saved['identity']!=identity or not target.is_file() or base.sha(target)!=saved['sha256']:raise ValueError('HD cache identity mismatch')
        validate_source(target,identity);print('Reusing validated HD source; no media requests.',flush=True);return target,saved
    # Persist even on failure; no hidden retry. Do not expose signed URLs in diagnostics.
    if marker.exists():raise SectionError('previous_hd_attempt_incomplete')
    if shutil.disk_usage(root).free<3*MAX_FILE:raise SectionError('insufficient_disk_space')
    started=time.monotonic();budget=sections.Budget(max_mib*MIB)
    if progress is not None:budget.on_count=lambda n:progress(dict(phase='downloading',received_bytes=n,limit_bytes=max_mib*MIB))
    with marker.open('x',encoding='utf-8') as f:json.dump({'status':'submitted','identity':identity},f)
    try:
        with tempfile.TemporaryDirectory(dir=root,prefix='.source-') as tmp:
            work=Path(tmp);file=work/'source.mp4';a,b=identity['start'],identity['end'];plan=dict(video_id=identity['video_id'],duration=identity['duration'],language='')
            def preparation(row):
                if progress is not None:progress(dict(row,received_bytes=budget.received,limit_bytes=max_mib*MIB))
            if local is not None:
                preview.render(file,a,b,local=local,duration=identity['duration'],resolution=identity['resolution'],progress=preparation)
            else:
                with provider(plan,budget,'hls',identity['resolution']) as tracks:
                    parts={}
                    for kind,track in tracks.items():
                        path=work/(kind+'.mp4');parts[kind]=(path,track.materialize(a,b,path))
                    if progress is not None:progress(dict(phase='preparing_source',received_bytes=budget.received,limit_bytes=max_mib*MIB))
                    preview.render(file,a,b,tracks=parts,resolution=identity['resolution'],progress=preparation)
            info=validate_source(file,identity)
            result=dict(identity=identity,sha256=base.sha(file),media=info,network_bytes=budget.received,network_requests=budget.requests,transport='local' if local else 'hls',playlists_reused=bool(budget.diagnostics.get('playlists_reused')),source_seconds=round(time.monotonic()-started,2))
            os.replace(file,target);base.save(record,result)
        base.save(marker,dict(status='complete',network_bytes=budget.received,network_requests=budget.requests,diagnostics=budget.diagnostics));return target,result
    except BaseException as exc:
        base.save(marker,dict(status='stopped',error=base.reason(exc),network_bytes=budget.received,network_requests=budget.requests,diagnostics=budget.diagnostics));raise

def export(root,identity,source,source_meta,mode,x,y,text="",placement="top",size=65,subtitle_data=None,subtitle_size=54,trim=None,*,review_style=False,boxed=False):
    text=framing.validate_overlay(text,placement,size)
    trim=trim_range(*(trim or (None,None)),identity['end']-identity['start'])
    name=variant(mode,x,y,text,placement,size,subtitle_data,subtitle_size,trim)+(('-review-v74-boxed' if boxed else '-review-v74') if review_style and text else '');dest=root/name
    if dest.exists():
        m=json.loads((dest/'export.json').read_text('utf8'))
        if m['identity']!=identity or m['source_sha256']!=source_meta['sha256'] or m['sha256']!=base.sha(dest/'video.mp4'):raise ValueError('Export identity mismatch')
        return m
    with tempfile.TemporaryDirectory(dir=root,prefix='.export-') as tmp:
        stage=Path(tmp)/'output';stage.mkdir();file=stage/'video.mp4'
        requested_mode=mode;tracking=None;overlay_meta=None;work=Path(tmp);res=identity['resolution']
        w,h=source_meta['media']['width'],source_meta['media']['height']
        if mode=='track':
            tracking=framing.tracking_commands(source,w,h,x,y,work/'track.cmd')
            if tracking['status']=='tracked':
                vf=(f"sendcmd=f=track.cmd,crop@focus={tracking['crop_width']}:{tracking['crop_height']}:"
                    f"{tracking['initial_x']}:{tracking['initial_y']},scale={res}:{round(res*16/9)},setsar=1")
            else:
                mode='fit';print('Tracking fallback: '+tracking['reason'],flush=True)
        if mode!='track':vf=video_filter(mode,res,x,y)
        ow,oh=(w,h) if mode=='original' else (res,round(res*16/9))
        if subtitle_data:
            if text and placement=='bottom':raise ValueError('Use top or middle title with bottom subtitles')
            (work/'subtitles.ass').write_text(subtitles.ass(subtitle_data,ow,oh,subtitle_size),encoding='utf-8')
            vf+=',ass=subtitles.ass'
        cmd=['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file','-threads','2','-i',str(source.resolve())]
        if text:
            overlay_meta=framing.overlay_image(work/'title.png',text,placement,size,ow,oh,review_style=review_style,boxed=boxed)
            cmd+=['-protocol_whitelist','file','-i','title.png','-filter_complex_threads','2','-filter_complex',f'[0:v]{vf}[base];[base][1:v]overlay=0:0:eof_action=repeat[v]','-map','[v]']
        else:
            cmd+=['-map','0:v:0']
            if mode!='original' or subtitle_data:cmd+=['-vf',vf,'-filter_threads','2']
        cmd+=['-map','0:a:0','-map_metadata','-1','-map_chapters','-1']
        if trim:cmd+=['-ss',f'{trim[0]/1000:.3f}','-t',f'{(trim[1]-trim[0])/1000:.3f}']
        if mode=='original' and not text and not subtitle_data and not trim:cmd+=['-c','copy']
        else:
            cmd+=['-c:v','libx264','-threads','2','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac' if trim else 'copy']
            if trim:cmd+=['-b:a','192k']
        cmd+=['-movflags','+faststart','-fs',str(MAX_FILE-65536),str(file.resolve())]
        subprocess.run(cmd,check=True,timeout=900,cwd=work)
        fmt,tracks=preview.probe(file);video=tracks['video'];seconds=(trim[1]-trim[0])/1000 if trim else identity['end']-identity['start'];w,h=video['width'],video['height']
        if not 100<file.stat().st_size<=MAX_FILE or 'audio' not in tracks or not all(abs(float(tracks[t]['duration'])-seconds)<=.25 and abs(float(tracks[t]['start_time']))<=.15 for t in ('audio','video')):raise SectionError('export_duration_mismatch')
        if mode!='original' and (w,h)!=(identity['resolution'],round(identity['resolution']*16/9)):raise SectionError('export_dimensions_mismatch')
        # Decode the complete output before exposing it as a finished export.
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file','-threads','2','-i',str(file),'-f','null','-'],check=True,timeout=600)
        result=dict(identity=identity,variant=name,source_sha256=source_meta['sha256'],sha256=base.sha(file),bytes=file.stat().st_size,media=dict(width=w,height=h,duration=float(fmt['duration']),audio=True),framing=mode,requested_framing=requested_mode,tracking=tracking,overlay=dict(text=text,placement=placement,size=size,**(overlay_meta or {})) if text else None,trim_ms=list(trim) if trim else None,subtitles=dict(track=subtitle_data['track'],offset_ms=subtitle_data['offset_ms'],size=subtitle_size,cues=len(subtitle_data['cues']),timing=subtitle_data['timing']) if subtitle_data else None,network_bytes=source_meta['network_bytes'],file='video.mp4')
        base.save(stage/'export.json',result);os.rename(stage,dest)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--clip',required=True);p.add_argument('--resolution',type=int,choices=(720,1080),default=1080);p.add_argument('--mode',choices=('fit','crop','original','track'),default='fit');p.add_argument('--x',type=int,default=50);p.add_argument('--y',type=int,default=50);p.add_argument('--max-mib',type=int,default=192);p.add_argument('--worker',action='store_true');p.add_argument('--text',default='');p.add_argument('--placement',choices=('top','middle','bottom'),default='top');p.add_argument('--font-size',type=int,default=65);p.add_argument('--subtitles',choices=('off','primary','alternative'),default='off');p.add_argument('--subtitle-offset',type=int,default=0);p.add_argument('--subtitle-size',type=int,default=54);p.add_argument('--trim-start',type=int);p.add_argument('--trim-end',type=int);a=p.parse_args()
    try:
        identity,_=request(a.manifest,a.clip,a.resolution,a.mode,a.x,a.y,a.max_mib)
        subtitles.options(a.subtitles,a.subtitle_offset,a.subtitle_size)
        sub=None if a.worker or a.subtitles=='off' else subtitles.load(a.manifest,a.clip,a.subtitles,a.subtitle_offset)
        if sub and a.text and a.placement=='bottom':raise ValueError('Bottom title conflicts with subtitles')
        trim=trim_range(a.trim_start,a.trim_end,identity['end']-identity['start'])
        variant(a.mode,a.x,a.y,a.text,a.placement,a.font_size,sub,a.subtitle_size,trim)
        root=a.manifest.parent.parent/'production'/a.clip/str(a.resolution)
        if not root.resolve().is_relative_to(a.manifest.parent.parent.resolve()):raise ValueError('Invalid export path')
        if a.worker:
            print('Preparing HD source for '+a.clip+'; only selected source interval.',flush=True)
            source_cache(root,identity,a.max_mib);return 0
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
        from job_runner import locked
        with locked(a.manifest.resolve().parent.parent.parent):
            name=variant(a.mode,a.x,a.y,a.text,a.placement,a.font_size,sub,a.subtitle_size,trim);existing=root/name
            if existing.is_dir():
                saved=json.loads((existing/'export.json').read_text('utf-8'));file=existing/'video.mp4'
                if saved['identity']!=identity or saved.get('variant')!=name or saved.get('sha256')!=base.sha(file):raise ValueError('Export identity mismatch')
                print('Existing export verified; no new download or render.',flush=True);return 0
            if sub:
                filters=subprocess.run(['ffmpeg','-hide_banner','-filters'],capture_output=True,text=True,check=True,timeout=15).stdout
                if not re.search(r'\bass\s+V->V',filters):raise SectionError('FFmpeg ASS subtitle filter unavailable; use an FFmpeg build with libass or disable burned subtitles')
            if not (root/'source.json').exists():
                py=collect.bootstrap();code=subprocess.call([str(py),str(Path(__file__).resolve()),'--manifest',str(a.manifest),'--clip',a.clip,'--resolution',str(a.resolution),'--max-mib',str(a.max_mib),'--worker'])
                if code:return code
            # Render in the app environment; collector environment needs no CV packages.
            source,meta=source_cache(root,identity,a.max_mib)
            print('Rendering '+a.mode+' export...',flush=True);m=export(root,identity,source,meta,a.mode,a.x,a.y,a.text,a.placement,a.font_size,sub,a.subtitle_size,trim)
            print('Export complete: '+str(m['media']['width'])+' x '+str(m['media']['height']),flush=True);return 0
    except Exception as exc:
        print('HD export stopped: '+(str(exc) if isinstance(exc,SectionError) else type(exc).__name__),flush=True);return 1
if __name__=='__main__':raise SystemExit(main())
