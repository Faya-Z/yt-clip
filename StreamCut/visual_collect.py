"""Standalone Windows-friendly storyboard collector using the shared environment."""
from pathlib import Path
import argparse, json, subprocess, sys
import collect
import youtube_source as yt

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('url',nargs='?',default='https://www.youtube.com/live/MAkZ9PbEpWI')
    p.add_argument('--plan',type=Path)
    p.add_argument('--max-sheets',type=int,default=24)
    p.add_argument('--max-mib',type=int,default=24)
    p.add_argument('--refresh',action='store_true',help='Bypass cached storyboard sheets')
    p.add_argument('--output',type=Path,default=collect.ROOT/'Results')
    a=p.parse_args();vid=yt.video_id(a.url)
    plan=a.plan or collect.ROOT/f'Visual_Plan_{vid}.json'
    if not plan.is_file():p.error('No visual plan for this stream. Supply --plan PATH.')
    if json.loads(plan.read_text(encoding='utf-8'))['video_id']!=vid:p.error('Visual plan belongs to a different stream.')
    if not 1<=a.max_sheets<=200 or not 1<=a.max_mib<=128:p.error('Invalid budget.')
    try:py=collect.bootstrap(visual=True)
    except (OSError,subprocess.CalledProcessError):return 1
    return subprocess.call([str(py),str(collect.ROOT/'storyboard_research.py'),a.url,'--plan',str(plan.resolve()),'--output',str(a.output.resolve()/f'StreamCut_Visuals_{vid}.zip'),'--max-sheets',str(a.max_sheets),'--max-mib',str(a.max_mib),*(['--refresh'] if a.refresh else [])])
if __name__=='__main__':raise SystemExit(main())
