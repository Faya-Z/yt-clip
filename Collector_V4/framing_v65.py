"""Local bounded subject following and safe rasterized title overlay.
Tracking is seeded by the user, not face identification. No remote inference.
"""
from __future__ import annotations
import math, os, subprocess, unicodedata
from pathlib import Path

TRACK_RATE=5

def crop_geometry(w,h):
    return int(min(w,h*9/16)//2*2),int(min(h,w*16/9)//2*2)

def tracking_commands(source,w,h,x,y,output):
    # Deliberately fail to fit, never guess a replacement identity after a cut.
    try:
        import cv2
        import numpy as np
    except ImportError:
        return {'status':'fit_fallback','reason':'OpenCV not installed; enable tracking locally.'}
    cv2.setNumThreads(2)
    W,H=480,270; size=W*H
    raw=subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file','-threads','2','-i',str(Path(source).resolve()),'-an','-vf',f'fps={TRACK_RATE},scale={W}:{H},format=gray','-filter_threads','2','-frames:v','451','-f','rawvideo','-'],capture_output=True,check=True,timeout=180).stdout
    if len(raw)%size or not size<=len(raw)<=451*size:raise ValueError('Invalid tracking frames')
    frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,H,W)
    # A chosen subject should be visually textured; blank seeds are not safe.
    half=19; cx=int(np.clip(round(x/100*(W-1)),half,W-half));cy=int(np.clip(round(y/100*(H-1)),half,H-half))
    initial=frames[0,cy-half:cy+half,cx-half:cx+half].copy()
    if float(initial.std())<12:return {'status':'fit_fallback','reason':'Selected target lacks distinctive detail.'}
    template=initial.copy();points=[(float(cx),float(cy))];confidence=[]
    for frame in frames[1:]:
        # Search locally to avoid jumping to another similar-looking person.
        radius=60; left=max(0,cx-half-radius);top=max(0,cy-half-radius);right=min(W,cx+half+radius);bottom=min(H,cy+half+radius)
        search=frame[top:bottom,left:right]
        scores=cv2.matchTemplate(search,template,cv2.TM_CCOEFF_NORMED)
        _,score,_,(mx,my)=cv2.minMaxLoc(scores)
        other=scores.copy();other[max(0,my-12):my+13,max(0,mx-12):mx+13]=-1
        second=float(other.max())
        nx,ny=left+mx+half,top+my+half
        patch=frame[ny-half:ny+half,nx-half:nx+half]
        anchor=float(cv2.matchTemplate(patch,initial,cv2.TM_CCOEFF_NORMED)[0,0])
        if not math.isfinite(score) or score<.63 or score-second<.035 or anchor<.42 or float(patch.std())<10:
            return {'status':'fit_fallback','reason':'Target lost or ambiguous; full scene preserved.','tracked_samples':len(points),'total_samples':len(frames)}
        confidence.append(float(score));cx,cy=nx,ny;points.append((float(cx),float(cy)))
        if score>.85 and anchor>.65:template=cv2.addWeighted(template,.88,patch,.12,0)
    cw,ch=crop_geometry(w,h)
    # Use a small symmetric smoothing window, then interpolate at 20 Hz.
    smooth=[]
    for i,(px,py) in enumerate(points):
        adjacent=points[max(0,i-1):min(len(points),i+2)];sx=sum(q[0] for q in adjacent)/len(adjacent);sy=sum(q[1] for q in adjacent)/len(adjacent)
        # Avoid smoothing a large displacement outside the crop.
        sx=max(px-cw/w*W*.25,min(px+cw/w*W*.25,sx));sy=max(py-ch/h*H*.25,min(py+ch/h*H*.25,sy))
        smooth.append((max(0,min(w-cw,sx/W*w-cw/2)),max(0,min(h-ch,sy/H*h-ch/2))))
    rows=[]
    for i in range(max(1,(len(smooth)-1)*4+1)):
        j=min(i//4,len(smooth)-1);k=min(j+1,len(smooth)-1);f=(i%4)/4
        ox=int(round((smooth[j][0]*(1-f)+smooth[k][0]*f)/2)*2);oy=int(round((smooth[j][1]*(1-f)+smooth[k][1]*f)/2)*2)
        rows.append(f'{i/20:.3f} crop@focus x {ox}, crop@focus y {oy};')
    Path(output).write_text('\n'.join(rows)+'\n',encoding='ascii')
    return {'status':'tracked','tracked_samples':len(points),'total_samples':len(frames),'min_match':round(min(confidence,default=1),3),'initial_x':round(smooth[0][0]),'initial_y':round(smooth[0][1]),'crop_width':cw,'crop_height':ch}

def validate_overlay(text,placement,size):
    if not isinstance(text,str) or len(text)>240 or any(unicodedata.category(c) in ('Cc','Cs') and c!='\n' for c in text) or placement not in ('top','middle','bottom') or type(size) is not int or not 40<=size<=90:raise ValueError('Invalid overlay settings')
    return text.strip()

def font_path():
    fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for p in [fonts/'arialbd.ttf',fonts/'segoeuib.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),Path('/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf')]:
        if p.is_file():return str(p)
    raise ValueError('No supported system font found')

def _emoji(c):
    n=ord(c)
    return 0x1F000<=n<=0x1FAFF or 0x2600<=n<=0x27BF or n in (0x00A9,0x00AE,0x2122,0x203C,0x2049)

def _segments(text):
    # Keep joiners, selectors and skin modifiers with their preceding emoji.
    i=0;plain=''
    while i<len(text):
        ch=text[i]
        if not _emoji(ch):plain+=ch;i+=1;continue
        if plain:yield plain,False;plain=''
        end=i+1
        while end<len(text):
            n=ord(text[end])
            if n in (0xFE0E,0xFE0F,0x20E3) or 0x1F3FB<=n<=0x1F3FF:end+=1
            elif n==0x200D and end+1<len(text) and _emoji(text[end+1]):end+=2
            elif 0x1F1E6<=ord(ch)<=0x1F1FF and end==i+1 and 0x1F1E6<=n<=0x1F1FF:end+=1
            else:break
        yield text[i:end],True;i=end
    if plain:yield plain,False

def overlay_image(path,text,placement,size,w,h,*,review_style=False,boxed=False,v3_bottom=None):
    from PIL import Image,ImageDraw,ImageFont
    text=validate_overlay(text,placement,size)
    if type(boxed) is not bool or boxed and not review_style:raise ValueError('Invalid overlay style')
    if not text:return None
    scale=min(w,h)/1080;px=max(14 if v3_bottom is not None else 18,round(size*scale));font=ImageFont.truetype(font_path(),px)
    im=Image.new('RGBA',(w,h));draw=ImageDraw.Draw(im);margin=round(w*.085);maxwidth=round(w*(.70 if review_style else .78));stroke=max(1,round(px*.065));lines=[]
    fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts';emoji_font=None;emoji_name=None
    for p in [fonts/'seguiemj.ttf',Path('/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf')]:
        if not p.is_file():continue
        for emsize in (px,109,128):
            try:emoji_font=ImageFont.truetype(str(p),emsize);emoji_name=p.name;break
            except OSError:continue
        if emoji_font:break
    cache={};warnings=set()
    def sprite(segment):
        if segment in cache:return cache[segment]
        if emoji_font:
            try:
                box=emoji_font.getbbox(segment);ww=max(1,box[2]-box[0]);hh=max(1,box[3]-box[1]);icon=Image.new('RGBA',(ww,hh));ImageDraw.Draw(icon).text((-box[0],-box[1]),segment,font=emoji_font,embedded_color=True,fill='white')
                bb=icon.getbbox()
                if bb:
                    icon=icon.crop(bb);neww=max(1,round(icon.width*px/icon.height));icon=icon.resize((neww,px),Image.Resampling.LANCZOS);cache[segment]=icon;return icon
            except (ValueError,OSError):pass
        warnings.add('Emoji glyph fallback; verify output visually.');cache[segment]=None;return None
    def measure(line):
        return sum((ic.width+max(2,px//12)) if (emoji and (ic:=sprite(seg)) is not None) else draw.textlength(seg,font=font) for seg,emoji in _segments(line))
    for paragraph in text.split('\n'):
        line=''
        for word in paragraph.split():
            candidate=(line+' '+word).strip()
            if measure(candidate)<=maxwidth:line=candidate;continue
            if line:lines.append(line);line=''
            # Split exceptionally long words, but do not break emoji sequences.
            units=[unit for seg,is_emoji in _segments(word) for unit in ([seg] if is_emoji else list(seg))]
            for ch in units:
                if line and measure(line+ch)>maxwidth:lines.append(line);line=''
                line+=ch
        if line:lines.append(line)
    if not lines:raise ValueError('Empty text overlay')
    line_height=round(px*1.28);height=len(lines)*line_height
    if height>h*.46:raise ValueError('Text too long for selected size; shorten text or reduce size')
    if review_style and len(lines)>3:
        if size>40:return overlay_image(path,text,placement,max(40,size-8),w,h,review_style=True,boxed=boxed,v3_bottom=v3_bottom)
        raise ValueError('Caption too long for three readable lines; shorten it or disable overlay')
    y={'top':round(h*(.12 if review_style else .10)),'middle':round((h-height)/2),'bottom':round(h*(.69 if review_style else .77)-height)}[placement]
    for line in lines:
        line_width=measure(line);x=(w-line_width)/2 if v3_bottom is not None else margin+(maxwidth-line_width)/2
        if boxed and v3_bottom is None:
            pad=max(2,round(px*.17));draw.rounded_rectangle((round(x-pad),y-pad,round(x+line_width+pad),y+px+pad),radius=max(2,round(px*.13)),fill='white')
        for seg,emoji in _segments(line):
            ic=sprite(seg) if emoji else None
            if ic is not None:im.alpha_composite(ic,(round(x),y));x+=ic.width+max(2,px//12)
            else:draw.text((x,y),seg,font=font,fill='black' if boxed else 'white',stroke_width=0 if boxed else stroke,stroke_fill='black',anchor='lt');x+=draw.textlength(seg,font=font)
        y+=line_height
    if v3_bottom is not None:
        # The actual raster bounds include emoji, ascenders and descenders.
        bbox=im.getbbox()
        if not bbox:raise ValueError('Empty headline raster')
        content=im.crop(bbox);pad_x=max(4,round(px*.57));pad_y=max(4,round(px*.39));bw=content.width+2*pad_x;bh=content.height+2*pad_y
        left=(w-bw)//2;top=v3_bottom-bh
        if left<0 or top<0 or v3_bottom>h:raise ValueError('Headline does not fit safe area')
        im=Image.new('RGBA',(w,h));draw=ImageDraw.Draw(im);draw.rounded_rectangle((left,top,left+bw-1,top+bh-1),radius=max(3,round(px*.36)),fill='white');im.alpha_composite(content,(left+pad_x,top+pad_y))
        im.save(path);return dict(emoji_font=emoji_name,warnings=sorted(warnings),lines=len(lines),style='v3',font_px=px,bounds=[left,top,left+bw,v3_bottom],padding=[pad_x,pad_y])
    im.save(path);return dict(emoji_font=emoji_name,warnings=sorted(warnings),lines=len(lines),**(dict(style="boxed" if boxed else "outline",font_px=px) if review_style else {}))
