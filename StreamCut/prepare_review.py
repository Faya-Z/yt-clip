"""Build a small, feedback-free ChatGPT upload pack from a collected signals ZIP."""
from __future__ import annotations
import argparse, json, zipfile
from pathlib import Path
import auto_research as ar
import compact_review as cr

ROOT=Path(__file__).resolve().parent

def make_pack(source, output, first=1, count=4):
    if first<1 or count<1:raise ValueError('Batch numbers must be positive.')
    saved=ar.load(source)
    # ID validation prevents arbitrary output paths.
    from youtube_source import watch
    watch(saved['id'])
    folder=Path(output)/saved['id'];stats=cr.prepare(saved,folder)
    files=sorted(folder.glob('batch_*.json'))
    chosen=files[first-1:first-1+count]
    if not chosen:raise ValueError(f'Only {len(files)} batches available.')
    pack=folder/f'StreamCut_AI_{saved["id"]}_{first:03}-{first+len(chosen)-1:03}.zip'
    index={'video_id':saved['id'],'total_batches':len(files),'included_batches':[f.name for f in chosen], 'window_count':sum(len(json.loads(f.read_text(encoding='utf-8'))['windows']) for f in chosen),'instructions':'Review each included window, return schema-1 JSON decisions. Do not claim visual verification. The complete manifest is retained locally for import; this ZIP contains no ratings.'}
    tmp=pack.with_suffix('.zip.part')
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(folder/'PROMPT.txt','PROMPT.txt');z.writestr('INDEX.json',json.dumps(index,indent=2))
        for f in chosen:z.write(f,f.name)
    tmp.replace(pack)
    return pack,index,stats

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('signals',type=Path);p.add_argument('--output',type=Path,default=ROOT/'AI_Review');p.add_argument('--first',type=int,default=1);p.add_argument('--count',type=int,default=4);a=p.parse_args()
    pack,index,_=make_pack(a.signals,a.output,a.first,a.count);print(f"{index['window_count']} windows in {len(index['included_batches'])}/{index['total_batches']} batches. Upload:\n{pack}\nNo model has reviewed these windows yet.")
if __name__=='__main__': main()
