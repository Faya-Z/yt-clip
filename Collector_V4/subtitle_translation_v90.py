"""Optional English translations of existing timed source-caption lines only.
No ASR, network request, retiming or invented missing lines. Validation binds
translations to exact evidence; it does not establish linguistic accuracy.
"""
import math,re,unicodedata

RULE = '''\nOPTIONAL ENGLISH SUBTITLES: only for proposed clips, after editorial decisions and headlines, inspect tracks.primary.lines and tracks.alternative.lines. Where a timed source line clearly contains spoken non-English language and is intelligible, translate it naturally into English. Preserve existing English words in mixed-language lines, names, slang, meaning, tone and profanity. Never translate an already-English line, guess missing/unclear speech, use imagery as dialogue evidence, or paraphrase English. Return optional subtitle_translations as an array of {"track":"primary","line_id":0,"source_text":"exact text of that line","language":"es","english":"faithful English translation"}. Use the actual line id, exact original text, and a non-English language code (for mixed lines, the non-English language). Each entry belongs to exactly one existing line on its own track; do not combine lines, alter timings or invent dialogue. Cover intelligible non-English lines overlapping the cut and nearby retained timing handles where possible. Omit uncertain lines; omit the field altogether if nothing clearly requires translation. No extra response, request or audio processing. This is optional and must not change selection, timing, captions or post description.'''

TRACKS=('primary','alternative')
MAX_ROWS=160

def validated(value,tracks,a,b):
    if not isinstance(value,list) or len(value)>MAX_ROWS or not isinstance(tracks,dict):return []
    known={}
    for track in TRACKS:
        data=tracks.get(track,{})
        if not isinstance(data,dict):continue
        rows=data.get('lines',[])
        if not isinstance(rows,list):continue
        for row in rows:
            if not isinstance(row,dict) or type(row.get('id')) is not int:continue
            key=(track,row['id']);known[key]=row if key not in known else None
    out={};ambiguous=set()
    for v in value:
        if not isinstance(v,dict) or v.get('track') not in TRACKS or type(v.get('line_id')) is not int:continue
        key=(v['track'],v['line_id']);row=known.get(key)
        if not row:continue
        src=row.get('text');lang=v.get('language');en=v.get('english');x=row.get('start');y=row.get('end')
        if not isinstance(src,str) or not src.strip() or len(src)>2000 or v.get('source_text')!=src:continue
        if not all(type(t) in (int,float) and math.isfinite(t) for t in (x,y)) or not x<y or y<=a or x>=b:continue
        if not isinstance(lang,str) or not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?',lang) or lang.split('-')[0] in ('en','eng','und','mul','zxx'):continue
        if not isinstance(en,str) or not en.strip() or len(en)>min(1000,max(100,len(src)*5)) or any(unicodedata.category(ch) in ('Cc','Cs','Cf') for ch in en):continue
        en=' '.join(en.split())
        if en.casefold()== ' '.join(src.split()).casefold() or not re.search(r'[A-Za-z]',en) or any(ch in en for ch in ('<','>','{','}','\\')):continue
        if re.fullmatch(r'\s*\[.*\]\s*',src) or re.fullmatch(r'\s*\[.*\]\s*',en):continue
        entry=dict(track=key[0],line_id=key[1],source_text=src,language=lang,english=en,start=x,end=y)
        if key in out and out[key]!=entry:ambiguous.add(key)
        out[key]=entry
    return [v for k,v in sorted(out.items()) if k not in ambiguous]
