"""Source-caption subtitles, never generated or corrected by guessing speech.
Read checksum-bound edit evidence; choose one clock; clip and shift to preview time.
Long source lines are split with estimated sub-times, not word-level alignment.
"""
from __future__ import annotations
import hashlib,json,math,re,textwrap,unicodedata
from pathlib import Path

TRACKS=('primary','alternative')
MAX_JSON=2*1024**2

def read(path,root):
    path=Path(path);root=Path(root).resolve()
    if not path.resolve().is_relative_to(root) or not path.is_file() or path.stat().st_size>MAX_JSON:raise ValueError('Missing or invalid subtitle evidence')
    return json.loads(path.read_text('utf-8-sig'))

def finite(v):return type(v) in (float,int) and math.isfinite(v)
def options(track,offset_ms=0,size=54):
    if track not in ('off',*TRACKS) or type(offset_ms) is not int or not -2000<=offset_ms<=2000 or type(size) is not int or not 36<=size<=72:raise ValueError('Invalid subtitle settings')
    return track,offset_ms,size

def load(manifest,clip,track,offset_ms=0,*,interval=None):
    options(track,offset_ms)
    if track=='off':return None
    manifest=Path(manifest).resolve();root=manifest.parent.parent
    if not re.fullmatch(r'c[0-9]{3,6}',clip):raise ValueError('Invalid clip')
    m=read(manifest,root);cs=[c for c in m['clips'] if c.get('clip_id')==clip and c.get('file')==clip+'.mp4']
    if len(cs)!=1:raise ValueError('Unknown clip')
    a,b=cs[0]['start'],cs[0]['end']
    if interval is not None:
        if not isinstance(interval,(tuple,list)) or len(interval)!=2 or not all(finite(v) for v in interval):raise ValueError('Invalid subtitle interval')
        a,b=interval
        if max(a,cs[0]['start'])>=min(b,cs[0]['end']):raise ValueError('Subtitle interval must overlap proposal')
    duration=b-a
    if not finite(a) or not finite(b) or not 0<=a<b<=m.get('source_duration',86400) or not 1<=duration<=100:raise ValueError('Invalid cut')
    e_root=root/'editing';em=read(e_root/'manifest.json',root)
    if em.get('schema')!=1 or em.get('video_id')!=m['video_id']:raise ValueError('Subtitle source mismatch')
    matches=[s for s in em['sections'] if clip in s['items']]
    if len(matches)!=1:raise ValueError('Missing or ambiguous subtitle section')
    s=matches[0]
    if not re.fullmatch(r'section_[0-9]{2,6}',s['name']):raise ValueError('Invalid evidence section')
    f=e_root/s['name']/'evidence.json';e=read(f,root)
    if hashlib.sha256(f.read_bytes()).hexdigest()!=s['evidence'] or e['name']!=s['name'] or not e['source_start']<=a<b<=e['source_end'] or clip not in [i['clip_id'] for i in e['items']]:raise ValueError('Subtitle evidence changed')
    t=e.get('tracks',{}).get(track)
    if not t:raise ValueError('Subtitle track unavailable')
    rows=t.get('lines',[])
    if not isinstance(rows,list) or len(rows)>5000:raise ValueError('Invalid subtitle lines')
    # Optional translation is bound to exact source lines and original clocks.
    # The same loader serves previews, SRT/VTT and both render paths.
    translated={}
    if cs[0].get('subtitle_translations'):
        try:
            if __package__:from .subtitle_translation_v90 import validated
            else:from subtitle_translation_v90 import validated
            translated={r['line_id']:r for r in validated(cs[0]['subtitle_translations'],e.get('tracks',{}),e['source_start'],e['source_end']) if r['track']==track}
        except (ImportError,ValueError,TypeError,KeyError):pass
    cues=[];delta=offset_ms/1000;translated_count=0
    for row in rows:
        x,y,txt=row['start'],row['end'],row['text']
        if not finite(x) or not finite(y) or not x<=y or not isinstance(txt,str) or len(txt)>2000:raise ValueError('Invalid subtitle line')
        candidate=translated.get(row.get('id'))
        if candidate and candidate['source_text']==txt and candidate['start']==x and candidate['end']==y and y+delta>a and x+delta<b:
            txt=candidate['english'];translated_count+=1
        # Keep only source or evidence-bound translated text; prevent markup injection.
        txt=' '.join(''.join(c if unicodedata.category(c) not in ('Cc','Cs') else ' ' for c in txt).split())
        if not txt or y<=x or y+delta<=a or x+delta>=b:continue
        lines=textwrap.wrap(txt,width=40,break_long_words=True,break_on_hyphens=False)
        groups=['\n'.join(lines[i:i+2]) for i in range(0,len(lines),2)]
        total=sum(len(g) for g in groups);pos=x
        for g in groups:
            end=pos+(y-x)*len(g)/total
            st=max(0,pos+delta-a);en=min(duration,end+delta-a);pos=end
            if en-st>=.18:cues.append(dict(start_ms=round(st*1000),end_ms=min(round(duration*1000),round(en*1000)),text=g))
    # Overlapping source lines can occur. Trim overlap, never invent words or combine tracks.
    clean=[]
    for c in sorted(cues,key=lambda v:(v['start_ms'],v['end_ms'])):
        if clean and c['start_ms']<clean[-1]['end_ms']:clean[-1]['end_ms']=c['start_ms']
        if clean and clean[-1]['end_ms']-clean[-1]['start_ms']<180:clean.pop()
        if c['end_ms']-c['start_ms']>=180:clean.append(c)
    if not clean:raise ValueError('No timed subtitles in this cut')
    return dict(track=track,source_label=str(t.get('caption',''))[:200],offset_ms=offset_ms,cues=clean,source_sha256=s['evidence'],timing='Source caption timings; split lines estimated; transcription not independently verified.' + (' English translations from existing source text; not independently verified.' if translated_count else ''),**({'translated_lines':translated_count} if translated_count else {}))

def available(manifest,clip):
    out=[]
    for track in TRACKS:
        try:d=load(manifest,clip,track)
        except (ValueError,OSError,KeyError,TypeError):continue
        out.append(dict(track=track,label=d['source_label'],cues=len(d['cues'])))
    return out

def stamp(ms,sep='.'):
    h,r=divmod(ms,3600000);m,r=divmod(r,60000);s,r=divmod(r,1000);return f'{h:02}:{m:02}:{s:02}{sep}{r:03}'

def sidecar(data,kind):
    if kind not in ('srt','vtt'):raise ValueError('Invalid subtitle format')
    from html import escape
    rows=[]
    for i,c in enumerate(data['cues'],1):
        text=escape(c['text'],quote=False) if kind=='vtt' else c['text'].replace('<','＜').replace('>','＞')
        sep='.' if kind=='vtt' else ','
        rows.append(f'{i}\n{stamp(c["start_ms"],sep)} --> {stamp(c["end_ms"],sep)}\n{text}\n')
    return ('WEBVTT\n\n' if kind=='vtt' else '')+'\n'.join(rows)

def ass(data,w,h,size):
    options(data['track'],data['offset_ms'],size)
    px=max(18,round(size*min(w,h)/1080));margin=round(h*.19);lr=round(w*.08)
    head=f'''[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Dialogue,Arial,{px},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,{lr},{lr},{margin},1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    def ts(ms):return stamp(ms)[1:-1]  # ASS centisecond timestamps; cuts are < 90 seconds.
    # ASS control escapes are intentionally disabled for source text.
    for c in data['cues']:
        text=c['text'].replace('\\','＼').replace('{','｛').replace('}','｝').replace('\n',r'\N')
        head+=f'Dialogue: 0,{ts(c["start_ms"])},{ts(c["end_ms"])},Dialogue,,0,0,0,,{text}\n'
    return head

def key(data,size):
    return hashlib.sha256(json.dumps([data,size],sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()[:20]
