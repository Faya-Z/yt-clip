"""Run the two-stream model experiment against a locally loaded LM Studio model."""
import argparse, json, subprocess, sys, zipfile
from pathlib import Path
import auto_research

ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--model');p.add_argument('--port',type=int,default=1234);p.add_argument('--windows',type=int,default=24,help='Initial review windows per stream; 0 = full speech coverage');args=p.parse_args()
    if args.windows<0: p.error('--windows cannot be negative')
    try: models=auto_research.endpoint(args.port,'models',timeout=5).get('data',[])
    except (OSError, ValueError, AttributeError):
        print('Cannot connect to LM Studio at localhost. Load a chat model and start the local server, then run again. No downloads were attempted.');return 1
    ids=[m['id'] for m in models if isinstance(m,dict) and isinstance(m.get('id'),str) and 'embed' not in m['id'].lower()]
    if not ids and not args.model: print('No chat model returned by the server. Load one in LM Studio.');return 1
    model=args.model
    if not model:
        if len(ids)==1: model=ids[0]
        else:
            for i,m in enumerate(ids,1): print(f'{i}: {m}')
            try: choice=int(input('Choose the loaded chat model: ')); assert 1<=choice<=len(ids);model=ids[choice-1]
            except (ValueError,AssertionError,EOFError): print('Invalid model choice.');return 1
    print(f'Model: {model}. Up to {args.windows or "all"} windows per stream. No video downloads.')
    folder=ROOT/'Research_Results';folder.mkdir(exist_ok=True); done=[]
    for source in sorted((ROOT/'research_data').glob('StreamCut_Signals_*.zip')):
        vid=source.stem.rsplit('_',1)[-1];out=folder/f'Review_{vid}.json'
        command=[sys.executable,str(ROOT/'auto_research.py'),str(source),'--output',str(out),'--model',model,'--port',str(args.port),'--windows',str(args.windows),'--resume']
        ret=subprocess.call(command,cwd=ROOT)
        if out.exists(): done.append(out)
        if ret: print(f'Stream {vid} did not complete. Resume with same model/settings.');break
    if done:
        archive=folder/'StreamCut_Automatic_Review_Results.zip'
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for f in done:z.write(f,f.name)
        print(f'Upload {archive}. Proposals are unverified; errors are recorded separately.')
    return 0 if len(done)==2 else 1

if __name__=='__main__': sys.exit(main())
