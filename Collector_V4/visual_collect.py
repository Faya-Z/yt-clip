"""Standalone Windows-friendly storyboard collector using the shared environment."""
from pathlib import Path
import argparse, json, subprocess, sys
import collect

EXPECTED_VERSION = "4.9"

def check_version():
    if (getattr(collect, "COLLECTOR_VERSION", None) != EXPECTED_VERSION
            or Path(collect.__file__).resolve().parent != Path(__file__).resolve().parent):
        print("Mixed collector versions detected. Extract the complete V4 ZIP into its own folder. No downloads attempted.", flush=True)
        print(f"Loaded collect.py: {collect.__file__}", flush=True)
        return False
    return True

def main():
    if not check_version(): return 2
    import youtube_source as yt
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('url',nargs='?',default='https://www.youtube.com/live/MAkZ9PbEpWI')
    p.add_argument('--plan',type=Path)
    p.add_argument('--max-sheets',type=int,default=24)
    p.add_argument('--max-mib',type=int,default=24)
    p.add_argument('--refresh',action='store_true',help='Bypass cached storyboard sheets')
    p.add_argument('--output',type=Path,default=collect.ROOT/'Results')
    a=p.parse_args();vid=yt.video_id(a.url)
    plan=a.plan or collect.ROOT/f'Visual_Plan_{vid}.json'
    if a.plan and not plan.is_file():p.error('Missing requested visual plan.')
    if plan.is_file() and json.loads(plan.read_text(encoding='utf-8'))['video_id']!=vid:p.error('Visual plan belongs to a different stream.')
    if not 1<=a.max_sheets<=200 or not 1<=a.max_mib<=128:p.error('Invalid budget.')
    try:py=collect.bootstrap(visual=True)
    except (OSError,subprocess.CalledProcessError) as exc:
        print(f"Visual dependency setup failed ({type(exc).__name__}). Send the setup error above; collection has not started.", flush=True)
        return 1
    return subprocess.call([str(py),str(collect.ROOT/'storyboard_research.py'),a.url,*(['--plan',str(plan.resolve())] if plan.is_file() else []),'--output',str(a.output.resolve()/f'StreamCut_Visuals_{vid}.zip'),'--max-sheets',str(a.max_sheets),'--max-mib',str(a.max_mib),*(['--refresh'] if a.refresh else [])])
if __name__=='__main__':raise SystemExit(main())
