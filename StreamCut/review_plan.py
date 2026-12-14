"""Run a provisional plan from a signal collector archive, optionally with LM Studio.
No footage is downloaded and no clips are approved by this command.
"""
import argparse
import json
import zipfile
from pathlib import Path
import candidate_plan
import clip_review


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('signals',type=Path)
    p.add_argument('--output',type=Path,default=Path('review_plan.json'))
    p.add_argument('--model',help='Model ID served by LM Studio (optional)')
    p.add_argument('--port',type=int,default=1234)
    p.add_argument('--budget',type=int,default=900)
    p.add_argument('--reject',type=float,action='append',default=[],help='Rejected timestamp in seconds; repeat for each')
    args=p.parse_args()
    if args.signals.suffix.lower()=='.zip':
        with zipfile.ZipFile(args.signals) as z:
            saved=json.loads(z.read('signals.json'))
    else:
        saved=json.loads(args.signals.read_text(encoding='utf-8'))
    reviewer=(lambda lines:clip_review.local_review(lines,args.model,args.port)) if args.model else None
    plan=candidate_plan.plan(saved,args.budget,rejected_peaks=args.reject,reviewer=reviewer)
    args.output.write_text(json.dumps(plan,indent=2,ensure_ascii=False),encoding='utf-8')
    print(f"{len(plan['selected'])} footage leads; {len(plan['approved_clips'])} approved clips; saved {args.output}")

if __name__=='__main__':
    main()
