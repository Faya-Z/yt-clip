"""Build a local research page using original storyboard stills and pending ratings."""
import base64
import io
import json
from pathlib import Path
import zipfile

from PIL import Image
import chatgpt_research as cr
from footage_plan import verify

ROOT=Path(__file__).resolve().parent

def image(z,r,second):
    _,name,i,n,t=min((abs(t-second),s['file'],i,len(s['timestamps']),t)
                     for s in r['sheets'] for i,t in enumerate(s['timestamps']))
    if abs(t-second)>15:
        raise ValueError('still too far from requested moment')
    with Image.open(io.BytesIO(z.read(name))) as frame:
        cols=min(n,4)
        w,h=frame.width//cols,frame.height//((n+cols-1)//cols)-20
        x,y=(i%cols)*w,(i//cols)*(h+20)
        out=io.BytesIO()
        frame.crop((x,y,x+w,y+h)).save(out,format='JPEG',quality=92)
    return dict(time=t,src='data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode('ascii'))

def build(folder,visuals,dest):
    m,v=verify(folder)
    info=cr.read(folder/'display.json')
    sheet=cr.read(folder/'Ratings.json')
    plan=cr.read(ROOT.parent/'Collector_V4'/('Footage_Plan_'+m['video_id']+'.json'))
    if sheet['plan_sha256']!=cr.digest(plan) or sheet['package_id']!=v['package_id']:
        raise ValueError('wrong footage plan')
    with zipfile.ZipFile(visuals) as z:
        record=json.loads(z.read('storyboards.json'))
        if record['video_id']!=m['video_id']:
            raise ValueError('wrong replay')
        for display,c,r,p in zip(info['clips'],v['clips'],sheet['ratings'],plan['items'],strict=True):
            if c['tiktok_captions']!=r['tiktok_captions'] or p['start']!=r['start'] or p['end']!=r['end']:
                raise ValueError('review sheet mismatch')
            display.update(image(z,record,display['frame']),key=p['clip_id'])
    data=dict(sheet=sheet,info=info,duration=m['duration'],windows=v['reviewed'])
    text=(ROOT/'shortlist.html.in').read_text('utf-8')
    dest.write_text(text.replace('/*DATA*/',json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<',r'\u003c')),encoding='utf-8')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('output',type=Path)
    a=p.parse_args()
    build(ROOT/'research_v4'/'blind',ROOT/'research_v4'/'sources'/'StreamCut_Visuals_lKowgSsx8PY.zip',a.output)
