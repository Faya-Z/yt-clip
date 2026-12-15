"""One replay evidence bundle. No footage retrieval and no model calls.
Use authorised public/unlisted replays only. Successful inputs are reusable.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, subprocess, sys, tempfile, zipfile
from pathlib import Path
import collect, youtube_source as yt

ROOT=Path(__file__).resolve().parent
FIRST='DsT5ukdmwcs'
MIB=1024**2

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def inspect(path,vid,kind):
    """Return report + usable flag; no stale/mismatched source acceptance."""
    try:
        with zipfile.ZipFile(path) as z:
            if len(z.namelist())!=len(set(z.namelist())) or z.testzip():return None
            if kind=='signals':
                r=json.loads(z.read('diagnostics.json'))
                if r['video_id']!=vid:return None
                s=json.loads(z.read('signals.json')) if 'signals.json' in z.namelist() else None
                if s and (s['id']!=vid or not 0<s['duration']<=86400):return None
                usable=bool(s and (s.get('words') or s.get('heat') or s.get('chat') or s.get('alternative',{}).get('words')))
            else:
                r=json.loads(z.read('storyboards.json'))
                if r['video_id']!=vid:return None
                usable=bool(r.get('sheets'))
                if usable and (not 0<r['duration']<=86400 or any(s['file'] not in z.namelist() for s in r['sheets'])):return None
            return dict(status=r['status'],usable=usable,report=r)
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile):return None

def best(folder,vid,kind,*,usable=False):
    base=f'StreamCut_{"Signals" if kind=="signals" else "Visuals"}_{vid}'
    found=[]
    for suffix in ('','_partial','_diagnostic'):
        p=folder/(base+suffix+'.zip');r=inspect(p,vid,kind)
        if r and (not usable or r['usable']):found.append((p,r))
    return max(found,key=lambda pair:(pair[1]['usable'],pair[1]['status'] in ('success','complete'),pair[0].stat().st_mtime_ns),default=(None,None))

def refused(report):
    if not report:return False
    r=report['report']
    keys=[r.get('error_category'),r.get('visual_callback_error')]+[k.split(':')[-1] for k in r.get('provider_events',{})]
    keys += [x.get('error') for x in r.get('errors',[]) if isinstance(x,dict)]
    return any(k in ('access_restricted','rate_limited','http_forbidden','provider_access_refused','http_401','http_403','http_429') for k in keys)

def bounded_fetch(ydl,url,limit):
    import storyboard_research as sb
    if not sb.allowed(url):raise sb.StopVisuals('unexpected_host')
    data=bytearray()
    try:
        with ydl.urlopen(url) as response:
            if not sb.allowed(response.url):raise sb.StopVisuals('unexpected_host')
            status=getattr(response,'status',200)
            if status in (401,403,429):raise sb.StopVisuals('http_'+str(status))
            if status!=200:raise sb.StopVisuals('unexpected_status')
            n=response.headers.get('Content-Length')
            if n is not None:
                n=int(n)
                if n<=0 or n>limit:raise sb.StopVisuals('byte_budget')
            while len(data)<limit:
                block=response.read(min(65536,limit-len(data)))
                if not block:break
                data.extend(block)
                if n is not None and len(data)==n:break
            if (n is None and len(data)==limit) or (n is not None and len(data)!=n):raise sb.StopVisuals('byte_budget_or_short_read',len(data))
            return bytes(data)
    except sb.StopVisuals:raise
    except Exception as exc:
        status=getattr(exc,'status',None)
        if status in (401,403,429):raise sb.StopVisuals('http_'+str(status),len(data)) from None
        # Do not hide bytes consumed by unsuccessful requests.
        raise sb.StopVisuals('visual_request_failed',len(data)) from None

def visuals(ydl,info,folder,max_sheets,max_mib):
    import storyboard_research as sb
    vid=info['id'];yt.validate_info(info,vid)
    output=folder/f'StreamCut_Visuals_{vid}.zip';staged=output.with_suffix('.staged.zip')
    r=sb.collect(info,[(0,float(info['duration']))],lambda url,cap:bounded_fetch(ydl,url,cap),staged,max_sheets,max_mib*MIB,
                 cache_dir=ROOT/'.visual-cache',spread=True,notify=lambda n,total,hit:print(f'Storyboard {n}/{total}'+(' (cached)' if hit else ''),flush=True))
    # A local geometry rejection is not a provider refusal. A second advertised
    # layout is safe to try once, using only the remaining original sheet/byte
    # budget. Do not switch formats after a provider/access/network failure.
    remaining_sheets=max_sheets-r.get('requested_sheets',0)
    remaining_bytes=max_mib*MIB-r['bytes_downloaded']
    if (r['status']=='no_frames' and r['errors'] and all(e['error']=='geometry_mismatch' for e in r['errors'])
            and remaining_sheets>0 and remaining_bytes>0):
        other=dict(info,formats=[f for f in info.get('formats',[]) if f.get('format_id')!=r.get('format_id')])
        if list(sb.layouts(other)):
            print('Storyboard layout rejected locally; trying one alternative advertised layout within the original budget.',flush=True)
            prior={k:r[k] for k in ('format_id','status','requested_sheets','bytes_downloaded','bytes_reused','errors')}
            r=sb.collect(other,[(0,float(info['duration']))],lambda url,cap:bounded_fetch(ydl,url,cap),staged,remaining_sheets,remaining_bytes,
                         cache_dir=ROOT/'.visual-cache',spread=True,prior_attempt=prior,notify=lambda n,total,hit:print(f'Alternative storyboard {n}/{total}'+(' (cached)' if hit else ''),flush=True))
    print(f"Visual evidence: {r['valid_sheets']}/{r.get('requested_sheets',0)} valid sheets, {r['usable_frames']} usable frames ({r['status']}).",flush=True)
    if not r['usable_frames']:
        print('WARNING: no usable storyboard frames; visual discovery cannot be performed.',flush=True)
        geometry=next((e['geometry'] for e in r['errors'] if 'geometry' in e),None)
        if geometry:print('Storyboard geometry diagnostic: '+json.dumps(geometry),flush=True)
    return sb.publish_result(staged,output,r['status'])

def bundle(folder,vid,entries,attempts,*,skip_chat=False):
    inputs={};duration=None;usable=0
    for kind,(p,r) in entries.items():
        if not p:continue
        if r['usable']:
            with zipfile.ZipFile(p) as z:
                doc=json.loads(z.read('signals.json' if kind=='signals' else 'storyboards.json'))
            d=doc['duration']
            if duration is not None and abs(d-duration)>1:raise ValueError('inconsistent source durations')
            duration=d;usable+=1
        inputs[kind]=dict(file=p.name,sha256=digest(p),size=p.stat().st_size,status=r['status'],usable=r['usable'])
    def ready(kind,r):
        if r is None:return False
        if r['status'] in ('success','complete'):return True
        d=r['report']
        return (kind=='signals' and skip_chat and d.get('quick_profile_complete') is True
                and d.get('chat_policy')=='omitted_by_request' and d.get('stage')=='complete'
                and not d.get('error_category') and not refused(r))
    status='complete' if usable==2 and all(ready(k,r) for k,(_,r) in entries.items()) else 'partial' if usable else 'diagnostic'
    m=dict(schema=1,video_id=vid,duration=duration,status=status,inputs=inputs,attempts=attempts,media_downloaded=False,collection_profile='quick_no_chat' if skip_chat else 'with_chat')
    dest=folder/f'StreamCut_Replay_{vid}.zip'
    # Version results by exact source bytes; do not overwrite earlier evidence.
    token=hashlib.sha256(json.dumps(dict(inputs=inputs,profile=m['collection_profile']),sort_keys=True).encode()).hexdigest()[:12]
    dest=dest.with_name(dest.stem+'_'+token+('.zip' if status=='complete' else '_'+status+'.zip'))
    with tempfile.NamedTemporaryFile(dir=folder,suffix='.part',delete=False) as tmp:part=Path(tmp.name)
    try:
        with zipfile.ZipFile(part,'w',zipfile.ZIP_STORED) as z:
            z.writestr('replay.json',json.dumps(m,indent=2))
            for kind,(p,r) in entries.items():
                if p:z.write(p,inputs[kind]['file'])
        part.replace(dest)
    finally:part.unlink(missing_ok=True)
    return dest,m

def run(vid,folder,max_sheets,max_mib,*,retry=False,skip_chat=False,retry_visuals_only=False):
    folder.mkdir(parents=True,exist_ok=True)
    sig=best(folder,vid,'signals');vis=best(folder,vid,'visuals');attempts=[]
    # Reuse existing usable partial evidence by default. Explicit retry only for incomplete non-refused sources.
    blocked=refused(sig[1]) or refused(vis[1]) or any(refused(inspect(p,vid,k)) for k,label in (('signals','Signals'),('visuals','Visuals')) for suffix in ('_partial','_diagnostic') for p in [folder/f'StreamCut_{label}_{vid}{suffix}.zip'] if p.exists())
    need_s=not sig[1] or (retry and sig[1]['status']!='success' and not blocked)
    need_v=not vis[1] or (retry and vis[1]['status']!='complete' and not blocked)
    if retry_visuals_only:
        need_s=False;need_v=bool(sig[1] and sig[1]['usable'] and (not vis[1] or not vis[1]['usable']))
    if blocked:need_s=need_v=False;attempts.append('previous_provider_refusal_no_retry')
    elif sig[1] and not sig[1]['usable'] and not retry and not vis[1]:
        need_v=False;attempts.append('previous_empty_attempt_preserved')
    if need_s:
        attempts.append('signals')
        def callback(ydl,info):
            attempts.append('visuals_shared_metadata');visuals(ydl,info,folder,max_sheets,max_mib)
            if refused(best(folder,vid,'visuals')[1]):raise ValueError('provider_access_refused')
        collect.collect(yt.watch(vid),'',folder,skip_chat=skip_chat,refresh=retry,after_signals=callback if need_v else None,strict_access=True)
        sig=best(folder,vid,'signals');vis=best(folder,vid,'visuals')
        # No second extraction following a failed cold start or callback.
    elif need_v:
        attempts.append('visuals_only')
        from yt_dlp import YoutubeDL
        log=collect.Logger()
        os.environ['PATH']=str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH','')
        try:
            with YoutubeDL(dict(compat_opts={'no-certifi'},quiet=True,logger=log,noplaylist=True,skip_download=True,ignore_no_formats_error=True,socket_timeout=20,retries=0,extractor_retries=0)) as ydl:
                info=ydl.extract_info(yt.watch(vid),download=False);yt.validate_info(info,vid)
                if any(k.split(':')[-1] in ('access_restricted','rate_limited','http_forbidden') for k in log.events):raise ValueError('provider_access_refused')
                visuals(ydl,info,folder,max_sheets,max_mib)
        except Exception as exc:
            attempts.append('visual_error:'+collect.classify(exc))
            with zipfile.ZipFile(folder/f'StreamCut_Visuals_{vid}_diagnostic.zip','w') as z:z.writestr('storyboards.json',json.dumps(dict(video_id=vid,status='metadata_failed',error_category=collect.classify(exc),provider_events=dict(log.events))))
        vis=best(folder,vid,'visuals')
    dest,m=bundle(folder,vid,dict(signals=sig,visuals=vis),attempts,skip_chat=skip_chat)
    print(f"{m['status']}. Upload this ONE ZIP:\n{dest}",flush=True)
    return dest,m

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('url',nargs='?',default=yt.watch(FIRST));p.add_argument('--output',type=Path,default=ROOT/'Results_V46');p.add_argument('--max-sheets',type=int,default=160);p.add_argument('--max-mib',type=int,default=48);p.add_argument('--retry-incomplete',action='store_true');p.add_argument('--skip-chat',action='store_true');p.add_argument('--retry-visuals-only',action='store_true',help='Retry missing storyboard evidence using existing signals; never retry a provider refusal');p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS);a=p.parse_args()
    vid=yt.video_id(a.url)
    if not 1<=a.max_sheets<=200 or not 1<=a.max_mib<=128:p.error('invalid storyboard budget')
    if not a.worker:
        print('Authorised replay research only. No video/audio download or account login.',flush=True)
        try:py=collect.bootstrap(visual=True)
        except (OSError,subprocess.SubprocessError):print('Setup failed; send the visible error.');return 1
        return subprocess.call([str(py),str(Path(__file__).resolve()),*sys.argv[1:],'--worker'])
    _,m=run(vid,a.output.resolve()/vid,a.max_sheets,a.max_mib,retry=a.retry_incomplete,skip_chat=a.skip_chat,retry_visuals_only=a.retry_visuals_only)
    return 0 if m['status']!='diagnostic' else 1
if __name__=='__main__':raise SystemExit(main())
