"""Two-request comparison of known Shanghai examples. No new video downloads.
The model sees only the original edit evidence. Prior user verdicts are evaluated locally.
"""
from pathlib import Path
import argparse,json,shutil,sys
import job_runner as j
import cloud_editor as c
import pipeline as p
import edit_job as e
ROOT=Path(__file__).resolve().parent
FIXTURE=ROOT/'Benchmark_Sh'
EXPECTED={'c001':'propose','c004':'reject'} # user's positive Ronaldo / weak fencing feedback

def verify_fixture(path):
    files=j.read(path/'checksums.json')
    for name,digest in files.items():
        if p.digest(p.safe_file(path,name))!=digest:raise ValueError('Benchmark input changed')
    m,rows=e.scope(path)
    if {i['clip_id'] for _,ev in rows for i in ev['items']}!=set(EXPECTED):raise ValueError('Benchmark sample mismatch')
    return m,rows

def report(path):
    m,rows=verify_fixture(path);results=[]
    for r,ev in rows:
        f=path/'cloud_responses'/(r['name']+'.json')
        if not f.exists():continue
        w=j.read(f)
        if w['fingerprint']!=e.evidence_fingerprint(path,ev):raise ValueError('Changed reviewed evidence')
        cuts,rejects=e.validate(m,ev,w['response']);cuts={x['clip_id']:x for x in cuts}
        for d in w['response']['decisions']:
            cid=d['clip_id'];row=dict(clip_id=cid,expected=EXPECTED[cid],actual=d['outcome'],match=EXPECTED[cid]==d['outcome'],reason=d['reason'],model=w['model'])
            if cid in cuts:row.update(start=cuts[cid]['start'],end=cuts[cid]['end'],captions=cuts[cid]['captions'])
            results.append(row)
    return dict(schema=1,sample='two previously rated Shanghai moments; limited second-pass comparison',results=results,reviewed=len(results),total=2,matches=sum(x['match'] for x in results),quality_proven=False,note='Two examples do not establish full-stream selection, cut or humour quality. No user ratings needed.')

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--model');a=ap.parse_args();session=None;root=ROOT/'Benchmarks'/'Shanghai_V61'
    try:
        with j.locked(root):
            path=root/'evidence'
            verify_fixture(FIXTURE)
            if not path.exists():shutil.copytree(FIXTURE,path)
            verify_fixture(path);prior=report(path)
            if prior['reviewed']==2:
                prior['requests']=j.RequestBudget(root/'requests',2,4).summary();j.write(root/'Quality_Report.json',prior);print(json.dumps(prior,indent=2,ensure_ascii=False));return 0
            budget=j.RequestBudget(root/'requests',2,4)
            if not budget.remaining:raise j.Pause('Benchmark attempt cap reached. No further calls.')
            print('This checks two known Shanghai examples, using at most 2 model requests and no new downloads. Keep extra credit usage disabled. Only proceed if authorized to share the text and frames.')
            if input('Continue with ChatGPT? Type YES: ')!='YES':return 0
            with j.cloud_session() as session:
                model=j.model_for(session,a.model);j.bind(root/'model.json',{'model':model})
                e.review(path,session,model,min(2,budget.remaining),request=budget)
            result=report(path);result['requests']=budget.summary();j.write(root/'Quality_Report.json',result)
            print(json.dumps(result,indent=2,ensure_ascii=False));print('Report:',root/'Quality_Report.json');return 0
    except (j.Pause,c.CloudError,ValueError,OSError,KeyError) as exc:
        print('Stopped:',str(exc) if isinstance(exc,(j.Pause,c.CloudError)) else type(exc).__name__,'; saved valid decisions retained.');return 2
if __name__=='__main__':raise SystemExit(main())
