"""Run after discovery. Only this offline scoring step reads historical feedback."""
from pathlib import Path
import json
import auto_research as ar
import benchmark_research as bench
import focus_review as focus

ROOT = Path(__file__).resolve().parent
DATA = ROOT/'research_data'
OUT = ROOT/'research_v4'

def run():
    results = []
    for path in sorted(DATA.glob('StreamCut_Signals_*.zip'))+[OUT/'sources'/'StreamCut_Signals_MAkZ9PbEpWI.zip']:
        s=ar.load(path)
        old,_=ar.hybrid(s)
        new=focus.rank(s)
        labels=bench.labels(DATA/('StreamCut_feedback_'+s['id']+'.json'))
        budgets={}
        for limit in (900,1800,3600):
            r=bench.measure(old,labels,limit)
            picked,seconds=focus.select(new,limit)
            t=bench.measure(picked,labels,limit)
            assert abs(seconds-t['seconds'])<.01
            budgets[str(limit)]={'V3':r,'V4':t}
        results.append(dict(source=str(path.relative_to(ROOT)),known_events=sum(l['positive'] for l in labels),budgets=budgets))
    return results

if __name__=='__main__':
    data=run()
    (OUT/'development'/'coverage.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    for item in data:
        print(item['source'])
        for k,v in item['budgets'].items():
            print(k,[(m,len(row['positive_hits']),len(row['negative_hits']),row['seconds']) for m,row in v.items()])
