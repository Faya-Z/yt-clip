"""Build an offline comparison page, a chaptered proxy reel and a clean ratings sheet."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

import footage_collect as fc
import inspect_footage
import preview


HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent/'StreamCut'/'research_v41'


def read(path):
    return json.loads(Path(path).read_text('utf-8'))


def sheet_for(edits, report, rows):
    if any(edits[k]!=report[k] for k in ('video_id','plan_sha256')):
        raise ValueError('Wrong edit list for footage')
    sources = {item['clip_id']:(row,item) for row in rows for item in row['items']}
    sheet = {k:edits[k] for k in ('video_id','plan_sha256','package_id')}
    sheet.update(instructions='Rate only after watching. Trims are absolute stream seconds. Keep this file out of discovery inputs.',
                 ratings=[])
    entries=[]
    used=set()
    for cut in edits['cuts']:
        key = cut['clip_id']
        if key in used or key not in sources:
            raise ValueError('Duplicate clip or missing footage')
        used.add(key)
        row,item = sources[key]
        a,b = cut['start'],cut['end']
        caps = cut['captions']
        if (not all(map(fc.number,[a,b])) or not row['start']<=a<b<=row['end'] or not 8 <= b-a <= 90
            or not (a < item['end'] and b > item['start'])):
            raise ValueError('Edit outside captured interval')
        if (len(caps)!=5 or not all(isinstance(s,str) and 0<len(s.strip())<=250 for s in caps)
            or len({s.strip().casefold() for s in caps})!=5):
            raise ValueError('Expected five distinct captions')
        if not row['evidence']['audio_available']:
            raise ValueError('This sound review needs a complete soundtrack')
        orig=[item['start'],item['end']]
        sheet['ratings'].append(dict(id=int(key[1:]),clip_id=key,start=a,end=b,event=cut['event'],
            tiktok_captions=caps,original=orig,available=[row['start'],row['end']],
            rating='unreviewed',hook_ok=None,payoff_ok=None,corrected_start=None,corrected_end=None,
            preferred_caption=None,custom_caption='',notes=''))
        entries.append(dict(section=row['name'],why=cut['why'],edit=cut['edit'],warning=cut.get('warning','')))
    payload=json.dumps([sheet,[(r['name'],r['sha256']) for r in report['sections']]],sort_keys=True,ensure_ascii=False)
    sheet['review_id']=hashlib.sha256(payload.encode()).hexdigest()
    return sheet,entries


def make_page(edits, sheet, entries, rows, target):
    media = {}
    for row in rows:
        if any(e['section']==row['name'] for e in entries):
            media[row['name']] = base64.b64encode(row['path'].read_bytes()).decode('ascii')
    data = dict(stream=edits['stream'],sheet=sheet,entries=entries,media=media)
    js = json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    template = (HERE/'review_v41.html.in').read_text('utf-8')
    if template.count('/*DATA*/')!=1:
        raise ValueError('Missing template placeholder')
    target.write_text(template.replace('/*DATA*/',js),encoding='utf-8')


def reel(sheet, entries, rows, target, tmp):
    files = {r['name']:r for r in rows}
    cmd = ['ffmpeg','-nostdin','-hide_banner','-y','-loglevel','error','-xerror','-filter_complex_threads','2']
    meta = [';FFMETADATA1','title=StreamCut | Review 4.1']
    sources, filters = [], []
    frames = 0
    # Use the same frame clock for audio and video. No text, padding, music or
    # synthetic clips in the reel. A 6 ms edge fade prevents splice clicks.
    for i,(r,e) in enumerate(zip(sheet['ratings'],entries,strict=True)):
        row = files[e['section']]
        cmd += ['-protocol_whitelist','file','-threads','2','-i',str(row['path'])]
        a,b = [round((r[k]-row['start'])*24) for k in ('start','end')]
        seconds=(b-a)/24
        filters.extend([
            f'[{i}:v]fps=24,trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,'
            'scale=640:360:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            f'pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1[v{i}]',
            f'[{i}:a]atrim=start={a/24:.8f}:end={b/24:.8f},asetpts=PTS-STARTPTS,'
            f'aresample=48000,afade=t=in:d=0.006,afade=t=out:st={seconds-.006:.8f}:d=0.006[a{i}]'])
        sources.append(f'[v{i}][a{i}]')
        title=' '.join(r['event'].splitlines())
        for ch in ('\\',';','#','='):
            title=title.replace(ch,'\\'+ch)
        meta.extend(['[CHAPTER]','TIMEBASE=1/24',f'START={frames}',f'END={frames+b-a}',f'title={title}'])
        frames+=b-a
    metadata = tmp/'chapters.txt'
    metadata.write_text('\n'.join(meta)+'\n',encoding='utf-8')
    filters.append(''.join(sources)+f'concat=n={len(sources)}:v=1:a=1[cat][a];[cat]settb=1/24,setpts=N[v]')
    out = tmp/'review.mp4'
    cmd += ['-f','ffmetadata','-i',str(metadata),'-filter_complex',';'.join(filters),'-map','[v]','-map','[a]',
            '-map_metadata',str(len(sources)),'-map_chapters',str(len(sources)),
            '-r','24','-c:v','libx264','-preset','fast','-threads','3','-crf','17','-pix_fmt','yuv420p',
            '-c:a','aac','-ac','2','-b:a','128k','-movflags','+faststart',str(out)]
    subprocess.run(cmd,check=True,timeout=480)
    _,tracks = preview.probe(out)
    if any(abs(float(tracks[k]['duration'])-frames/24)>.06 for k in ('audio','video')):
        raise ValueError('Unexpected encoded length')
    out.replace(target)
    return frames


def build(plan_path, bundle, decisions, out, make_reel=True):
    plan, edits = read(plan_path),read(decisions)
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out) as work, zipfile.ZipFile(bundle) as z:
        tmp=Path(work)
        report,rows=inspect_footage.validate_bundle(z,plan,tmp)
        sheet,entries=sheet_for(edits,report,rows)
        if entries:
            make_page(edits,sheet,entries,rows,tmp/'StreamCut_Review_V41.html')
            if make_reel:
                frames=reel(sheet,entries,rows,out/'StreamCut_Picks_V41.mp4',tmp)
                print(f'{frames} frames, {frames/24:.3f} seconds')
            (tmp/'StreamCut_Review_V41.html').replace(out/'StreamCut_Review_V41.html')
        (tmp/'Ratings.json').write_text(json.dumps(sheet,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        (tmp/'Ratings.json').replace(out/'Ratings.json')
        print(len(entries),'proposals, review',sheet['review_id'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,default=fc.DEFAULT)
    parser.add_argument('--footage',type=Path,default=RESEARCH/'sources'/'StreamCut_Footage_lKowgSsx8PY.zip')
    parser.add_argument('--edits',type=Path,default=RESEARCH/'decisions.json')
    parser.add_argument('--out',type=Path,default=Path('review_v41'))
    parser.add_argument('--skip-reel',action='store_true')
    args=parser.parse_args()
    build(args.plan,args.footage,args.edits,args.out.resolve(),not args.skip_reel)
