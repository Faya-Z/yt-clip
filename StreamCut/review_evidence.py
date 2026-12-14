"""Add supplementary subtitles and selected storyboard sheets to a frozen focus batch."""
import argparse
import json
import zipfile
from pathlib import Path

import auto_research as ar
import chatgpt_research as cr


def pack(source,folder,visuals=None,alternative=None):
    folder=Path(folder)
    saved=ar.load(source)
    with zipfile.ZipFile(folder/'Focus.zip') as z:
        batch=json.loads(z.read('batch.json'))
        focus=json.loads(z.read('focus.json'))
        prompt=z.read('PROMPT.txt').decode('utf-8')
    if batch['source_sha256']!=cr.digest(saved) or focus['package_id']!=batch['package_id']:
        raise ValueError('different frozen source')
    windows=batch['windows']
    def used(t0,t1):
        return any(t1>=w['start'] and t0<=w['end'] for w in windows)
    alt=cr.read(alternative) if alternative else saved.get('alternative')
    notes=[]
    sheets=[]
    if alt:
        if alt['id']!=saved['id'] or alt['duration']!=saved['duration']:
            raise ValueError('wrong subtitle source')
        lines=ar.lines_for(alt['words'])[0]
        notes=[[row['start'],row['end'],row['text']] for row in lines if used(row['start'],row['end'])]
    name=folder/'Evidence.zip'
    with zipfile.ZipFile(name.with_suffix('.part'),'w',zipfile.ZIP_DEFLATED) as z:
        if visuals:
            with zipfile.ZipFile(visuals) as images:
                r=json.loads(images.read('storyboards.json'))
                if r['video_id']!=saved['id'] or r['duration']!=saved['duration']:
                    raise ValueError('wrong visual source')
                for row in r['sheets']:
                    if any(used(t,t) for t in row['timestamps']):
                        path=f'stills/{len(sheets):03d}.jpg'
                        z.writestr(path,images.read(row['file']))
                        sheets.append(dict(file=path,timestamps=row['timestamps']))
        z.writestr('batch.json',cr.canonical(batch))
        z.writestr('focus.json',cr.canonical(focus))
        z.writestr('supplement.json',cr.canonical(dict(
            video_id=saved['id'],package_id=batch['package_id'],alternative_lines=notes,
            approximate_storyboards=sheets)))
        z.writestr('PROMPT.txt',prompt+
            '\nSupplementary English speech recognition and coarse stills are supporting evidence only. '
            'Alternative lines are [source start, source end, text]. They can omit speakers, mistranscribe '
            'words and disagree with translated subtitles. Mention disagreements in the reason. Use only '
            'the primary line IDs for the response. No invented quotes. Keep approval pending until audio '
            'and continuous footage can be checked. Restrict decisions to the supplied windows.')
    name.with_suffix('.part').replace(name)
    return dict(windows=len(windows),alternative_lines=len(notes),sheets=len(sheets),bytes=name.stat().st_size)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('folder')
    p.add_argument('--visuals')
    p.add_argument('--alternative')
    a=p.parse_args()
    print(pack(a.source,a.folder,a.visuals,a.alternative))
