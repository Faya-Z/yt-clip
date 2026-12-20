"""Local editorial review of immutable previews and retained footage.
No cloud requests, no network source retrieval and no modification of model decisions.
"""
from __future__ import annotations
import hashlib,json,math,os,re,shutil,subprocess,tempfile,zipfile
from pathlib import Path
import reviewed_batch as batch
import cloud_editor as cloud
from Collector_V4.framing_v65 import validate_overlay,overlay_image
from Collector_V4 import subtitles_v66 as subtitles
import caption_position
import edit_ranges_v80 as ranges80
import presentation_v80 as v3
import streamcut_styles as styles
import reaction_v91 as reaction
import editing_styles_v96 as looks

PAGE=re.compile(r'page_[0-9]{3,4}\Z'); CID=re.compile(r'c[0-9]{3,6}\Z'); SHA=re.compile(r'[a-f0-9]{64}\Z')


def read(path):
    if path.stat().st_size>2*1024**2:raise ValueError('Oversized review metadata')
    return json.loads(path.read_text('utf-8-sig'))


def inside(path,root):
    if not path.resolve().is_relative_to(root.resolve()):raise ValueError('Invalid local review path')
    return path


def lookup(job,page,cid,*,verify=False):
    job=Path(job).resolve()
    if not isinstance(page,str) or not PAGE.fullmatch(page) or not isinstance(cid,str) or not CID.fullmatch(cid):raise ValueError('Invalid clip identifier')
    folder=inside(job/page,job);manifest=read(inside(folder/'previews/manifest.json',folder))
    if manifest.get('schema')!=1 or manifest.get('video_id')!=job.name[:11]:raise ValueError('Invalid preview manifest')
    rows=[c for c in manifest['clips'] if c.get('clip_id')==cid and c.get('file')==cid+'.mp4']
    if len(rows)!=1:raise ValueError('Unknown preview')
    c=rows[0];preview=inside(folder/'previews'/c['file'],folder)
    if deleted(folder,c):raise ValueError('Clip has been deleted')
    if not SHA.fullmatch(c.get('sha256','')) or not preview.is_file() or not all(type(c.get(k)) in (int,float) and math.isfinite(c[k]) for k in ('start','end')) or not 0<=c['start']<c['end']<=86400:raise ValueError('Invalid preview identity')
    if verify and batch.sha(preview)!=c['sha256']:raise ValueError('Preview checksum changed')
    return folder,manifest,c


def identity(c):
    return dict(clip_id=c['clip_id'],preview_sha256=c['sha256'],source_sha256=c.get('source_sha256'),start_ms=round(c['start']*1000),end_ms=round(c['end']*1000))



def deleted_path(folder,c):
    if not CID.fullmatch(c.get('clip_id','')):raise ValueError('Invalid clip identifier')
    return inside(folder/'human_reviews'/(c['clip_id']+'.deleted.json'),folder)


def deleted(folder,c):
    try:
        p=deleted_path(folder,c)
        if p.is_symlink() or not p.is_file():return False
        d=read(p)
        return d.get('schema')==1 and d.get('status')=='deleted' and d.get('identity')==identity(c)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return False

def cache_paths(folder,c):
    section=c.get('source_section','');sha=c.get('source_sha256','')
    if not batch.SECTION.fullmatch(section) or not SHA.fullmatch(sha):raise ValueError('No retained context identity')
    root=inside(folder/'review_context',folder);name=section+'-'+sha[:20]
    return inside(root/(name+'.mp4'),folder),inside(root/(name+'.json'),folder)


def cached(folder,c,*,verify=False):
    file,record=cache_paths(folder,c)
    if not file.is_file() or not record.is_file():return None
    meta=read(record)
    a,b=meta.get('start_ms'),meta.get('end_ms')
    if meta.get('sha256')!=c['source_sha256'] or type(a) is not int or type(b) is not int or not 0<=a<=round(c['start']*1000)<round(c['end']*1000)<=b<=86400000 or not 0<b-a<=180000 or meta.get('bytes')!=file.stat().st_size:raise ValueError('Retained context identity mismatch')
    if verify and batch.sha(file)!=meta['sha256']:raise ValueError('Retained context checksum changed')
    return file,meta


def prepare(job,page,cid):
    folder,m,c=lookup(job,page,cid,verify=True)
    existing=cached(folder,c,verify=True)
    if existing:return existing[1]
    target,record=cache_paths(folder,c);vid=m['video_id']
    archive=inside(folder/'collection'/vid/f'StreamCut_Footage_{vid}.zip',folder)
    if not archive.is_file():raise ValueError('Retained footage archive unavailable')
    binding=read(inside(folder/'preview_identity.json',folder))
    if archive.stat().st_size>batch.MAX_ARCHIVE or batch.sha(archive)!=binding.get('footage_sha256'):raise ValueError('Retained footage archive changed')
    with zipfile.ZipFile(archive) as z:
        report,chosen=batch.inspect(z,dict(schema=1,video_id=vid,plan_sha256=m['plan_sha256'],cuts=[c]))
        if report.get('status')!='complete' or len(chosen)!=1:raise ValueError('Incomplete retained footage')
        _,s=chosen[0]
        if s['name']!=c['source_section'] or s['sha256']!=c['source_sha256'] or not 0<s['duration']<=180:raise ValueError('Wrong retained section')
        if abs((c['start']-s['source_start'])-c['local_start'])>.005:raise ValueError('Wrong section clock')
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent,prefix='.context-') as tmp:
            part=Path(tmp)/'context.mp4'
            with z.open(s['name']+'.mp4') as src,part.open('wb') as dest:shutil.copyfileobj(src,dest)
            if batch.sha(part)!=s['sha256']:raise ValueError('Retained section checksum changed')
            media=batch.probe(part)
            if abs(media['duration']-s['duration'])>.25 or media['audio']!=s['audio'] or (media['width'],media['height'])!=(s['width'],s['height']):raise ValueError('Retained media mismatch')
            meta=dict(start_ms=round(s['source_start']*1000),end_ms=round(s['source_end']*1000),sha256=s['sha256'],bytes=part.stat().st_size,media=media)
            os.replace(part,target);cloud.atomic_json(record,meta)
    return meta


def review_path(folder,c):return inside(folder/'human_reviews'/(c['clip_id']+'.json'),folder)


def valid_choice(c,data,context=None):
    if not isinstance(data,dict):raise ValueError('Invalid review')
    a,b=data.get('start_ms'),data.get('end_ms');base=identity(c)
    low,high=(context['start_ms'],context['end_ms']) if context else (base['start_ms'],base['end_ms'])
    if type(a) is not int or type(b) is not int or not low<=a<b<=high or not 1000<=b-a<=100000 or not max(a,base['start_ms'])<min(b,base['end_ms']):raise ValueError('Choose 1–100 seconds within available footage, overlapping the proposed clip')
    status=data.get('status');caption=data.get('caption');overlay=data.get('overlay');placement=data.get('placement','top');size=data.get('size',65)
    if status not in ('pending','approved','rejected') or type(overlay) is not bool:raise ValueError('Invalid review status')
    caption=validate_overlay(caption,'top' if placement=='auto' else placement,size)
    style=data.get('style','outline')
    if style not in ('outline','boxed','v3'):raise ValueError('Invalid caption style')
    if status=='approved' and not caption:raise ValueError('Choose or write a TikTok caption before approving')
    track,offset,subsize=data.get('subtitles','off'),data.get('subtitle_offset',0),data.get('subtitle_size',94 if style=='v3' else 54)
    if style=='v3':
        subtitles.options(track,offset)
        if type(subsize) is not int or not 60<=subsize<=110 or placement not in ('auto','top'):raise ValueError('V3 uses automatic/top headline and subtitle size 60–110')
    else:subtitles.options(track,offset,subsize)
    if track!='off' and overlay and placement=='bottom':raise ValueError('Use auto, top or middle caption placement with subtitles')
    choice=dict(start_ms=a,end_ms=b,status=status,caption=caption,overlay=overlay,placement=placement,size=size,**({'style':style} if 'style' in data else {}))
    if style=='v3':
        frame_mode=data.get('frame_mode','auto')
        if frame_mode not in ('auto','fit'):raise ValueError('Invalid framing mode')
        choice['frame_mode']=frame_mode
        hint=c.get('framing',{})
        if frame_mode=='auto' and a>=base['start_ms'] and b<=base['end_ms'] and hint.get('advisory') is True and hint.get('mode')=='crop' and all(type(hint.get(k)) is int and 0<=hint[k]<=100 for k in ('x','y')):
            choice['crop_focus']={k:hint[k] for k in ('x','y')}
    if style=='v3' or 'skips' in data:
        if style!='v3' and data.get('skips'):raise ValueError('Internal cuts require V3 presentation')
        choice['skips']=ranges80.valid_ms(data.get('skips',[]),a,b,minimum=20000 if c.get('editorial_version') in ('v80','v84','v86','v90') and status=='approved' else 1000)
    if c.get('editorial_version') in ('v80','v84','v86','v90') and status=='approved' and b-a-sum(r['end_ms']-r['start_ms'] for r in choice.get('skips',[]))<20000:raise ValueError('Approved V8 cut must be at least 20 seconds')
    if any(k in data for k in ('subtitles','subtitle_offset','subtitle_size')):choice.update(subtitles=track,subtitle_offset=offset,subtitle_size=subsize)
    if style=='v3' and (data.get('subtitle_correction')=='v84' or c.get('editorial_version') in ('v84','v86','v90')):
        choice['subtitle_correction']='v84'
    if placement=='auto' and 'resolved_placement' in data:
        if data['resolved_placement'] not in ('top','bottom') or track!='off' and data['resolved_placement']!='top':raise ValueError('Invalid resolved caption position')
        choice['resolved_placement']=data['resolved_placement']
    look=looks.validate(data.get('look',looks.CLASSIC))
    if look!=looks.CLASSIC:
        if style!='v3' or track=='off':
            raise ValueError('Choose a source subtitle track for this editing style.')
        # Freeze the actual presentation. A later preference change must never
        # silently restyle a saved edit, queued export or approval.
        choice['look']=look
    if style=='v3' and track!='off' and look==looks.CLASSIC:
        if 'subtitle_palette' in data:
            palette=data['subtitle_palette']
            if not isinstance(palette,str) or palette not in styles.PALETTES:raise ValueError('Invalid subtitle palette')
            choice['subtitle_palette']=palette
        elif 'subtitle_key' not in data:
            palette=styles.select(c)[1]
            if palette!='context':choice['subtitle_palette']=palette
    if data.get('reaction_ms') is not None and status!='rejected':
        reaction.validate(c,choice,data['reaction_ms'])
    if 'subtitle_key' in data:
        if track=='off' or not isinstance(data['subtitle_key'],str) or not re.fullmatch('[a-f0-9]{20}',data['subtitle_key']):raise ValueError('Invalid subtitle identity')
        choice['subtitle_key']=data['subtitle_key']
    return choice

def subtitle_data(folder,c,choice):
    try:
        data=subtitles.load(folder/'previews/manifest.json',c['clip_id'],choice.get('subtitles','off'),choice.get('subtitle_offset',0),interval=(choice['start_ms']/1000,choice['end_ms']/1000))
    except (OSError,KeyError,TypeError) as exc:raise ValueError('No verified timed subtitle evidence for this cut; select another track or turn subtitles off') from exc
    if choice.get('style')=='v3':
        if data and choice.get('subtitle_correction')=='v84':
            from release_safety_v84 import correction
            try:other=subtitles.load(folder/'previews/manifest.json',c['clip_id'],'alternative' if data['track']=='primary' else 'primary',choice.get('subtitle_offset',0),interval=(choice['start_ms']/1000,choice['end_ms']/1000))
            except (ValueError,OSError,KeyError,TypeError):other=None
            data=correction(data,other)
        data=ranges80.remap(styles.apply_palette(v3.subtitle_groups(data,choice.get('look',looks.CLASSIC)),choice.get('subtitle_palette')),choice['start_ms'],choice['end_ms'],choice.get('skips',[]))
        data=reaction.captions(data,choice)
    if choice.get('subtitle_key') and (not data or subtitles.key(data,choice.get('subtitle_size',54))!=choice['subtitle_key']):raise ValueError('Subtitle evidence changed; save the review again')
    return data

def resolve_position(folder,c,choice,ctx):
    if choice.get('style')=='v3':return 'top'
    if choice['placement']!='auto':return choice['placement']
    if not choice['overlay'] or not choice['caption']:return 'top'
    source,clock=(ctx[0],ctx[1]['start_ms']) if ctx else (folder/'previews'/c['file'],round(c['start']*1000))
    return caption_position.choose(source,(choice['start_ms']-clock)/1000,(choice['end_ms']-choice['start_ms'])/1000,choice['caption'],choice['size'],choice.get('style')=='boxed',subtitles=choice.get('subtitles','off')!='off')

def render_position(choice):
    if choice['placement']!='auto':return choice['placement']
    if choice.get('resolved_placement') not in ('top','bottom'):raise ValueError('Save automatic caption position first')
    return choice['resolved_placement']


def build_review(job,page,cid,data):
    folder,_,c=lookup(job,page,cid,verify=True)
    try:context=cached(folder,c,verify=True)
    except ValueError:raise
    choice=valid_choice(c,data,context[1] if context else None)
    choice.pop('subtitle_key',None)  # Re-bind to the current verified cue data; never trust client identity.
    if choice['status']!='rejected':
        if choice.get('style')=='v3' and choice['overlay'] and choice['caption']:
            media=context[1]['media'] if context else c['media']
            with tempfile.TemporaryDirectory() as d:v3.headline(Path(d)/'headline.png',choice['caption'],choice['size'],v3.geometry(360,640,media['width'],media['height'],choice.get('crop_focus')))
        sub=subtitle_data(folder,c,choice)
        if sub:choice['subtitle_key']=subtitles.key(sub,choice.get('subtitle_size',54))
    if choice['placement']=='auto':
        choice['resolved_placement']=resolve_position(folder,c,choice,context) if choice['status']!='rejected' else 'top'
    value=dict(schema=1,identity=identity(c),**choice)
    return review_path(folder,c),value


def save(job,page,cid,data):
    path,value=build_review(job,page,cid,data)
    cloud.atomic_json(path,value)
    return value


def state(folder,c):
    # Lightweight metadata on library polls. Recheck the media at explicit actions.
    try:ctx=cached(folder,c)
    except (OSError,ValueError,KeyError,TypeError):ctx=None
    try:
        f=review_path(folder,c);saved=read(f) if f.is_file() else None
        if saved is not None:
            if saved.get('schema')!=1 or saved.get('identity')!=identity(c):raise ValueError('Stale review')
            valid_choice(c,saved,ctx[1] if ctx else None)
    except (OSError,ValueError,KeyError,TypeError):saved=None
    try:cache_paths(folder,c);available=(folder/'collection').is_dir()
    except (ValueError,TypeError):available=False
    exported=None
    if saved and saved['status']=='approved':
        try:
            root,key=rendered_path(folder,c,saved);record=read(inside(root/'export.json',folder));file=inside(root/'video.mp4',folder)
            if record.get('review')==saved and record.get('key')==key and record.get('bytes')==file.stat().st_size:exported=record
        except (OSError,ValueError,KeyError,TypeError):pass
    return dict(review=saved,context=ctx[1] if ctx else None,context_available=available,local_export=exported)


def audit(folder,c):
    """Advisory signals only, never change a cut based on imperfect timestamps."""
    a,b=c['start'],c['end'];out=dict(flags=[],alternatives={},rationale=c.get('boundary_review'))
    h,p=c.get('hook'),c.get('payoff')
    if type(h) in (int,float) and h-a>3:out['flags'].append('Hook is after the first 3 seconds; check whether the setup earns its time.')
    if b-a>60:out['flags'].append('Long cut; check for unnecessary continuation or repeated buildup.')
    if not out['rationale']:out['flags'].append('Legacy or missing boundary rationale; verify the opening and ending by playback.')
    elif out['rationale'].get('uncertainty')!='none':out['flags'].append('Model flagged uncertain '+out['rationale']['uncertainty']+' boundary.')
    try:
        section=c['source_section'];root=folder/'editing';m=read(inside(root/'manifest.json',folder));rows=[s for s in m['sections'] if s['name']==section]
        if len(rows)!=1 or not batch.SECTION.fullmatch(section):return out
        f=inside(root/section/'evidence.json',folder)
        if batch.sha(f)!=rows[0]['evidence']:return out
        e=read(f)
        if c['clip_id'] not in [i['clip_id'] for i in e['items']]:return out
        for name,t in (('opening',a),('ending',b)):
            crossing=[]
            for track in ('primary','alternative'):
                lines=e.get('tracks',{}).get(track,{}).get('lines',[])
                if any(l['start']+.12<t<l['end']-.12 for l in lines):crossing.append(track)
            if crossing:out['flags'].append(f'{name.capitalize()} crosses a timed caption ({", ".join(crossing)}); check by ear.')
            candidates=[]
            for pause in e.get('audio',{}).get('pauses',[]):
                if len(pause)!=2:continue
                x,y=pause;v=(x+y)/2
                if not (e['source_start']<=v<=e['source_end'] and .15<abs(v-t)<=2):continue
                if name=='opening' and (v>=b-1 or type(h) in (float,int) and v>h):continue
                if name=='ending' and (v<=a+1 or type(p) in (float,int) and v<p):continue
                candidates.append(v)
            if candidates:out['alternatives'][name]=round(min(candidates,key=lambda v:abs(v-t))*1000)
    except (OSError,ValueError,KeyError,TypeError):pass
    return out


def rendered_path(folder,c,review):
    key=hashlib.sha256(json.dumps(review,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
    return inside(folder/'human_exports'/c['clip_id']/key,folder),key


def render_local(job,page,cid,*,callback=None,cancel=None):
    folder,_,c=lookup(job,page,cid,verify=True);review=read(review_path(folder,c))
    if review.get('schema')!=1 or review.get('identity')!=identity(c) or review.get('status')!='approved':raise ValueError('Approve the cut and caption before exporting')
    meta=prepare(job,page,cid);source,_=cached(folder,c,verify=True);choice=valid_choice(c,review,meta)
    sub=subtitle_data(folder,c,choice);placement=render_position(choice)
    root,key=rendered_path(folder,c,review);file=root/'video.mp4'
    if root.exists():
        result=read(inside(root/'export.json',folder))
        if result.get('review')!=review or result.get('sha256')!=batch.sha(inside(file,folder)):raise ValueError('Reviewed export changed')
        return result
    root.parent.mkdir(parents=True,exist_ok=True)
    a=(choice['start_ms']-meta['start_ms'])/1000;duration=(choice['end_ms']-choice['start_ms'])/1000
    with tempfile.TemporaryDirectory(dir=root.parent,prefix='.render-') as tmp:
        work=Path(tmp);stage=work/'result';stage.mkdir();target=stage/'video.mp4';overlay=None
        if choice.get('style')=='v3':
            design=v3.render(source,target,work,choice,sub,meta['media'],meta['start_ms'],360,callback=callback,cancel=cancel)
            duration=design['duration'];overlay=design['overlay']
        else:
            # Deliberately label as a low-resolution review export; never pretend it is HD.
            vf='scale=360:640:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=360:640:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1'
            if sub:
                (work/'subtitles.ass').write_text(subtitles.ass(sub,360,640,choice.get('subtitle_size',54)),encoding='utf-8');vf+=',ass=subtitles.ass'
            cmd=['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-ss',f'{a:.3f}','-i',str(source.resolve())]
            if choice['overlay']:
                overlay=overlay_image(work/'caption.png',choice['caption'],placement,choice['size'],360,640,review_style=True,boxed=choice.get('style')=='boxed')
                cmd+=['-i',str(work/'caption.png'),'-filter_complex_threads','2','-filter_complex',f'[0:v]{vf}[v0];[v0][1:v]overlay=0:0:eof_action=repeat[v]','-map','[v]']
            else:cmd+=['-vf',vf,'-filter_threads','2','-map','0:v:0']
            cmd+=['-map','0:a:0?','-t',f'{duration:.3f}','-c:v','libx264','-threads','2','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart','-map_metadata','-1',str(target)]
            subprocess.run(cmd,check=True,timeout=180,cwd=work)
        media=batch.probe(target)
        if abs(media['duration']-duration)>.25 or media['audio']!=meta['media']['audio'] or (media['width'],media['height'])!=(360,640):raise ValueError('Reviewed export media mismatch')
        if choice.get('style')=='v3':v3.progress.verify(target,duration,callback=callback,cancel=cancel)
        else:subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-i',str(target),'-f','null','-'],check=True,timeout=120)
        result=dict(schema=1,key=key,review=review,media=media,sha256=batch.sha(target),bytes=target.stat().st_size,overlay=overlay,subtitles=dict(track=sub['track'],cues=len(sub['cues'])) if sub else None,quality='local_review_360p')
        if choice.get('style')=='v3':result['presentation']=design
        cloud.atomic_json(stage/'export.json',result);os.rename(stage,root)
    return result


def sample_at(choice, subtitles_data, position_ms):
    """Map one output time back through intro and removed spans to the source."""
    intervals=ranges80.segments(choice['start_ms'],choice['end_ms'],choice.get('skips',[]))
    if choice.get('reaction_ms'):
        start=choice['reaction_ms']
        intervals.insert(0,(start,start+reaction.LENGTH))
    length=sum(b-a for a,b in intervals)
    if type(position_ms) is not int or not 0<=position_ms<=100000:
        raise ValueError('Invalid style comparison time')
    target=min(position_ms,length-1)
    selected=None
    cues=(subtitles_data or {}).get('cues',[])
    if cues:
        # During a gap compare the closest line, so the font is visible.
        selected=min(cues,key=lambda c:max(c['start_ms']-target,0,target-c['end_ms']+1))
        if not selected['start_ms']<=target<selected['end_ms']:
            target=(selected['start_ms']+selected['end_ms'])//2
    remaining=target
    for a,b in intervals:
        if remaining<b-a:
            return a+remaining,target,selected
        remaining-=b-a
    raise ValueError('Subtitle outside edited clip')


def style_frame(source,clock,media,choice,sub,position_ms):
    """On-demand frame with the HD layout and ASS renderer, from retained footage."""
    import base64
    from PIL import Image
    stamp,elapsed,cue=sample_at(choice,sub,position_ms)
    if stamp<clock:
        raise ValueError('Requested frame precedes retained footage')
    g=v3.geometry(1080,1920,media['width'],media['height'],choice.get('crop_focus'))
    with tempfile.TemporaryDirectory(prefix='streamcut-look-') as d:
        root=Path(d)
        video=v3.video_filter(g)
        if cue:
            sample=dict(sub,cues=[dict(cue,start_ms=0,end_ms=2000)])
            (root/'frame.ass').write_text(v3.ass(sample,g,choice.get('subtitle_size',94)),encoding='utf-8')
            video+=',ass=frame.ass'
        # The last playable frame can start before the requested timestamp.
        # Decode a short lead-in and hold that frame through the end of the
        # interval. This affects the inspection image only, never the MP4.
        relative=stamp-clock
        lead=min(300,relative)
        if lead:
            video=(f'tpad=stop_mode=clone:stop_duration=0.5,trim=start={lead/1000:.3f},'
                   'setpts=PTS-STARTPTS,'+video)
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2',
                        '-ss',f'{(relative-lead)/1000:.3f}','-i',str(Path(source).resolve()),
                        '-frames:v','1','-vf',video,'-filter_threads','2','-threads','1','frame.png'],
                       cwd=root,check=True,timeout=30)
        if not (root/'frame.png').is_file():
            raise ValueError('No frame at this position. Try an earlier point in the cut.')
        with Image.open(root/'frame.png') as raw:
            frame=raw.convert('RGBA')
        if choice['overlay'] and choice['caption']:
            v3.headline(root/'title.png',choice['caption'],choice['size'],g)
            with Image.open(root/'title.png') as title:
                frame.alpha_composite(title)
        frame.convert('RGB').save(root/'check.jpg',quality=93,subsampling=0)
        return dict(image='data:image/jpeg;base64,'+base64.b64encode((root/'check.jpg').read_bytes()).decode(),
                    elapsed_ms=elapsed,source_ms=stamp,has_cue=bool(cue),font=v3.typeface(sub)[1])


def preview_caption(job,page,cid,data):
    """Render a single exact-layout review frame, without altering approvals."""
    import base64
    from PIL import Image
    folder,_,c=lookup(job,page,cid,verify=True);ctx=cached(folder,c,verify=True)
    choice=valid_choice(c,data,ctx[1] if ctx else None)
    source,clock=(ctx[0],ctx[1]['start_ms']) if ctx else (folder/'previews'/c['file'],round(c['start']*1000))
    sub=subtitle_data(folder,c,choice)
    if data.get('styled_frame') is True and choice.get('style')=='v3':
        media=ctx[1]['media'] if ctx else c['media']
        return style_frame(source,clock,media,choice,sub,data.get('position_ms',0))
    # Reuse the saved automatic position for identical selected settings.
    saved=state(folder,c)['review']
    if saved and saved.get('resolved_placement') and all(saved.get(k)==choice.get(k) for k in ('start_ms','end_ms','caption','overlay','placement','size','style','subtitles','subtitle_offset','subtitle_size')):
        placement=render_position(saved)
    else:placement=resolve_position(folder,c,choice,ctx)
    seconds=(choice['start_ms']-clock)/1000
    g=None
    if choice.get('style')=='v3':
        media=ctx[1]['media'] if ctx else c['media'];g=v3.geometry(360,640,media['width'],media['height'],choice.get('crop_focus'))
    with tempfile.TemporaryDirectory(prefix='streamcut-caption-frame-') as d:
        root=Path(d);frame=root/'frame.png'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-ss',f'{seconds:.3f}','-i',str(source),'-frames:v','1','-vf',v3.video_filter(g) if g else 'scale=360:640:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=360:640:(ow-iw)/2:(oh-ih)/2:black,setsar=1','-filter_threads','2','-threads','1',str(frame)],check=True,timeout=30)
        overlay=None
        if choice['overlay'] and choice['caption']:
            overlay=v3.headline(root/'caption.png',choice['caption'],choice['size'],g) if g else overlay_image(root/'caption.png',choice['caption'],placement,choice['size'],360,640,review_style=True,boxed=choice.get('style')=='boxed')
            with Image.open(frame) as im, Image.open(root/'caption.png') as caption:
                out=Image.alpha_composite(im.convert('RGBA'),caption.convert('RGBA'))
                out.save(root/'result.png')
            frame=root/'result.png'
        return dict(image='data:image/png;base64,'+base64.b64encode(frame.read_bytes()).decode('ascii'),overlay=overlay,resolved_placement=placement)


def presentation_preview(job,page,cid,data):
    import base64
    folder,_,c=lookup(job,page,cid,verify=True);ctx=cached(folder,c,verify=True)
    choice=valid_choice(c,data,ctx[1] if ctx else None)
    if choice.get('style')!='v3':raise ValueError('Select V3 presentation')
    media=ctx[1]['media'] if ctx else c['media'];g=v3.geometry(360,640,media['width'],media['height'],choice.get('crop_focus'));sub=subtitle_data(folder,c,choice)
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'headline.png';overlay=None;image=None
        if choice['overlay'] and choice['caption']:
            overlay=v3.headline(path,choice['caption'],choice['size'],g);image='data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode('ascii')
    _,font,upper=v3.typeface(sub)
    return dict(image=image,layout=g,overlay=overlay,cues=sub['cues'] if sub else [],
                font=font,upper=upper,subtitle_size=choice.get('subtitle_size',94),
                look=choice.get('look',looks.CLASSIC),timing=sub['timing'] if sub else None)
