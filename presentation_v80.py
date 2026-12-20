"""V3 presentation: a stable full-scene stage, measured headline and contextual source subtitles.
No invented speech, speaker recognition or cloud requests. All layout dimensions are explicit.
"""
from __future__ import annotations
import hashlib,json,os,re,subprocess,tempfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from Collector_V4 import framing_v65 as framing
import edit_ranges_v80 as ranges
import editing_styles_v96 as looks
import export_progress_v81 as progress

VERSION='v3-20261215'

def geometry(w,h,sw,sh,crop=None):
    if min(w,h,sw,sh)<=0:raise ValueError('Invalid geometry')
    if crop:
        cw=min(sw,int(sh*w/h)//2*2);ch=min(sh,int(sw*h/w)//2*2)
        if min(cw,ch)>=2:
            cx=int((sw-cw)*crop["x"]/100)//2*2;cy=int((sh-ch)*crop["y"]/100)//2*2
            return dict(width=w,height=h,video_x=0,video_y=0,video_width=w,video_height=h,headline_bottom=round(h*.25),headline_above=False,subtitle_y=round(h*.70),subtitle_below=False,crop=dict(x=cx,y=cy,w=cw,h=ch),crop_percent=crop)
    ratio=min(w/sw,h/sh);fw=max(2,int(sw*ratio)//2*2);fh=max(2,int(sh*ratio)//2*2)
    x=(w-fw)//2;y=max(0,(h-fh)//2-(round(h*.018) if fh<h*.75 else 0));bottom=y+fh
    below=bottom+round(h*.075)<=round(h*.79)
    above=y>=round(h*.22)
    return dict(width=w,height=h,video_x=x,video_y=y,video_width=fw,video_height=fh,
                headline_bottom=y-round(h*.018) if above else round(h*.25),headline_above=above,
                subtitle_y=bottom+round(h*.048) if below else round(h*.70),subtitle_below=below)

def video_filter(g):
    prefix=("crop={w}:{h}:{x}:{y},".format(**g["crop"]) if g.get("crop") else "")
    return prefix+f"scale={g['video_width']}:{g['video_height']},pad={g['width']}:{g['height']}:{g['video_x']}:{g['video_y']}:color=0x141414,setsar=1"

def headline(path,text,size,g):
    if not text:return None
    w,h=g['width'],g['height'];requested=size
    for px in range(size,39,-4):
        try:meta=framing.overlay_image(path,text,'top',px,w,h,review_style=True,boxed=True,v3_bottom=g['headline_bottom'])
        except ValueError:continue
        bbox=meta['bounds']
        if not (w*.05<=bbox[0]<bbox[2]<=w*.95 and h*.07<=bbox[1]<bbox[3]<=h*.80):continue
        if g['headline_above'] and bbox[3]>=g['video_y']:continue
        meta['requested_size']=requested;meta['actual_size']=px
        if px<requested:meta['warnings'].append('Headline reduced to fit measured safe area.')
        return meta
    raise ValueError('Headline outside safe layout; shorten text or reduce size')

def colour(text):
    t=text.casefold()
    if re.search(r'\b(hurt|pain|ow|ouch|stop|angry|help|broken|f\*?uck|shit)\b',t):return 'FF6262'
    if re.search(r'\b(let.s go|i did it|i got it|we did it|yes|oh my god|won|winner)\b',t):return '79F04F'
    if re.search(r'\b(wait|what|huh|confused|how)\b',t):return '62C6FF'
    return 'FFDF00'

def subtitle_font():
    fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts';noto=Path('/usr/share/fonts/truetype/noto/NotoSansDisplay-CondensedBlack.ttf')
    for path,family in ((fonts/'NotoSansDisplay-CondensedBlack.ttf','Noto Sans Display Condensed Black'),(noto,'Noto Sans Display Condensed Black'),(fonts/'impact.ttf','Impact'),(fonts/'ariblk.ttf','Arial Black')):
        if path.is_file():return str(path),family
    return framing.font_path(),'Arial' if os.name=='nt' else 'DejaVu Sans'

def subtitle_groups(data, look=looks.CLASSIC):
    if not data:return data
    spec = None if look==looks.CLASSIC else looks.presentation(look)
    limit = spec['words'] if spec else 4
    minimum = spec['minimum'] if spec else 180
    out=[]
    for c in data['cues']:
        # YouTube speaker-change marks are formatting, not spoken words.
        text=re.sub(r'(^|\s)>>\s*',r'\1',c['text']).strip()
        if not text or re.fullmatch(r'\s*\[(?:music|applause|laughter|crowd noise|cheering|inaudible)\]\s*',text,re.I):continue
        words=text.split();duration=c['end_ms']-c['start_ms']
        if duration<180:continue
        # Balanced phrase groups; avoid a 1-word orphan where possible. If a
        # fast source cue is too short, merge groups instead of losing words.
        count=min(max(1,(len(words)+limit-1)//limit),max(1,duration//minimum));groups=[];pos=0
        for i in range(count):
            n=(len(words)-pos+count-i-1)//(count-i);groups.append(' '.join(words[pos:pos+n]));pos+=n
        if not groups:continue
        time=c['start_ms'];remaining=duration;total=sum(len(g) for g in groups);col=spec['rgb'] if spec else colour(text)
        for i,g in enumerate(groups):
            if i==len(groups)-1:part=remaining
            else:part=max(minimum,min(remaining-minimum*(len(groups)-i-1),round(remaining*len(g)/total)))
            out.append(dict(start_ms=time,end_ms=time+part,text=g,colour=col));time+=part;remaining-=part;total-=len(g)
    if spec:
        return dict(data,cues=out,look=look,render_font=spec['family'],
                    timing=data['timing']+'; phrase timing estimated from source cues')
    return dict(data,cues=out,timing=data['timing']+'; short phrase timing estimated, contextual colours heuristic')

def typeface(data):
    if data and data.get('look'):
        style=looks.presentation(data['look'])
        return style['path'],style['family'],style['upper']
    return (*subtitle_font(),True)


def ass(data,g,size):
    w,h=g['width'],g['height'];path,family,upper=typeface(data);px=max(15,round(size*w/1080));outline=max(2,round(px*.10));x=w//2;y=g['subtitle_y']
    # Explicit center coordinates, no source-driven formatting directives.
    out=f'''[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Dialogue,{family},{px},&H0000DFFF,&H0000DFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,{outline},0,5,0,0,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    def ts(ms):
        h,r=divmod(ms//10,360000);m,r=divmod(r,6000);s,cs=divmod(r,100);return f'{h}:{m:02}:{s:02}.{cs:02}'
    font=ImageFont.truetype(path,px)
    for c in data['cues']:
        text=(c['text'].upper() if upper else c['text']).replace('\\','＼').replace('{','｛').replace('}','｝').replace('\n',' ')
        rgb=c.get('colour','FFDF00');rgb=rgb if re.fullmatch('[A-F0-9]{6}',rgb) else 'FFDF00';bgr=rgb[4:6]+rgb[2:4]+rgb[:2]
        actual=max(1,font.getlength(text));fsize=max(10,min(px,int(px*(w*.78-outline*2)/actual)))
        out+=f'Dialogue: 0,{ts(c["start_ms"])},{ts(c["end_ms"])},Dialogue,,0,0,0,,{{\\an5\\pos({x},{y})\\fs{fsize}\\c&H{bgr}&}}{text}\n'
    return out

def variant(choice,sub):
    return 'v3-'+hashlib.sha256(json.dumps([VERSION,choice,sub],ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24]

def render(source,target,work,choice,sub,media,clock,res,*,callback=None,cancel=None):
    """Render actual concatenated audio/video. Subtitle times must already be remapped."""
    source,target,work=map(lambda p:Path(p).resolve(),(source,target,work));w,h=res,round(res*16/9);g=geometry(w,h,media['width'],media['height'],choice.get('crop_focus'));a,b=choice['start_ms'],choice['end_ms'];rows=choice.get('skips',[]);kept=ranges.segments(a,b,rows)
    duration=sum(y-x for x,y in kept)/1000;graph=[];inputs=[];audio=media['audio'];overlay=None
    n=progress.threads();cmd=['ffmpeg','-nostdin','-v','error','-xerror','-threads',str(n),'-i',str(source),'-filter_complex_threads',str(min(4,n))]
    if choice['overlay'] and choice['caption']:
        overlay=headline(work/'headline.png',choice['caption'],choice['size'],g)
        # Composite only the non-transparent title rectangle, aligned to the
        # 4:2:0 chroma grid; visual geometry and exact raster remain unchanged.
        with Image.open(work/'headline.png') as image:
            x0,y0,x1,y1=image.getchannel('A').getbbox();x0-=x0%2;y0-=y0%2;x1=min(w,x1+x1%2);y1=min(h,y1+y1%2)
            image.crop((x0,y0,x1,y1)).save(work/'headline-crop.png')
        cmd+=['-i',str(work/'headline-crop.png')]
    if choice.get('reaction_ms'):
        # Seek a second decoder directly to the reaction to bound frame buffering.
        from reaction_v91 import LENGTH
        idx=2 if overlay else 1
        at=(choice['reaction_ms']-clock)/1000
        cmd+=['-ss',f'{at:.3f}','-t',str(LENGTH/1000),'-threads',str(n),'-i',str(source)]
        graph.append(f'[{idx}:v]setpts=PTS-STARTPTS[opening]')
        inputs.append('[opening]')
        if audio:
            graph.append(f'[{idx}:a]asetpts=PTS-STARTPTS[opening_a]')
            inputs.append('[opening_a]')
        duration+=LENGTH/1000
    for i,(x,y) in enumerate(kept):
        start,end=(x-clock)/1000,(y-clock)/1000
        if start<-.001:raise ValueError('Edit precedes retained source')
        graph.append(f'[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{i}]');inputs.append(f'[v{i}]')
        if audio:graph.append(f'[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{i}]');inputs.append(f'[a{i}]')
    count=len(kept)+int(bool(choice.get('reaction_ms')))
    if count>1:
        graph.append(''.join(inputs)+f'concat=n={count}:v=1:a={int(audio)}[joined]'+('[sound]' if audio else ''))
    else:
        graph.append('[v0]null[joined]')
        if audio:graph.append('[a0]anull[sound]')
    vf=video_filter(g)
    if sub and sub['cues']:
        (work/'subtitles.ass').write_text(ass(sub,g,choice.get('subtitle_size',94)),encoding='utf-8');vf+=',ass=subtitles.ass'
    graph.append('[joined]'+vf+'[base]')
    if overlay:graph.append(f'[base][1:v]overlay={x0}:{y0}:eof_action=repeat[out]')
    cmd+=['-filter_complex',';'.join(graph),'-map','[out]' if overlay else '[base]']
    if audio:cmd+=['-map','[sound]','-c:a','aac','-b:a','192k' if res>360 else '128k']
    cmd+=['-c:v','libx264','-threads',str(n),'-preset','veryfast','-crf','18' if res>360 else '19','-pix_fmt','yuv420p','-t',f'{duration:.3f}','-movflags','+faststart','-map_metadata','-1',str(target)]
    progress.run_ffmpeg(cmd,cwd=work,duration=duration,callback=callback,cancel=cancel,timeout=900 if res>360 else 240)
    return dict(layout=g,overlay=overlay,subtitle_font=typeface(sub)[1],look=choice.get('look',looks.CLASSIC),duration=duration,skips=rows,encoding={'codec':'libx264','preset':'veryfast','crf':18 if res>360 else 19,'threads':n,'source_fps_preserved':True})

