"""Bounded review media for selected moments. Never fetch a complete replay."""
from __future__ import annotations
import argparse
import contextlib
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import collect
import dense
import preview
import sections
import visual_collect
import youtube_source as yt
from sections import SectionError, MIB

DEFAULT = collect.ROOT/'Footage_Plan_lKowgSsx8PY.json'
CACHE_BYTES = 96*MIB
RESULT_BYTES = 64*MIB
VERSION = '4.9'


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def jobs_for(plan):
    if not isinstance(plan,dict) or plan.get('schema')!=1:
        raise SectionError('bad_plan')
    yt.watch(plan['video_id'])
    duration=plan['duration']
    if not number(duration) or not 8 <= duration <= 86400:
        raise SectionError('bad_duration')
    if not re.fullmatch('[a-z]{2}|',plan.get('language','')):
        raise SectionError('bad_language')
    items = plan['items']
    if not isinstance(items,list) or not 1<=len(items)<=12:
        raise SectionError('bad_count')
    seen=set()
    for item in items:
        key = item['clip_id']
        start,end = item['start'],item['end']
        hook,payoff=item.get('hook',start),item.get('payoff',end)
        if not re.fullmatch(r'c[0-9]{2,4}',key) or key in seen:
            raise SectionError('bad_clip_id')
        seen.add(key)
        if (not all(map(number,(start,end,hook,payoff))) or not 0 <= start <= hook <= payoff <= end <= duration
                or not 8 <= end-start <= 90):
            raise SectionError('bad_timing')
        speech=item.get('speech',[])
        if (not isinstance(speech,list) or len(speech)>1500 or
            any(not isinstance(pair,(list,tuple)) or len(pair)!=2 or not all(map(number,pair)) or not 0<=pair[0]<pair[1]<=duration for pair in speech)):
            raise SectionError('bad_speech')
    jobs=[]
    for item in sorted(items,key=lambda c:c['start']):
        start,end=max(0,round(item['start']-15,6)),min(duration,round(item['end']+15,6))
        if jobs and start <= jobs[-1]['b']+2 and end-jobs[-1]['a'] <= 150:
            jobs[-1]['b']=max(end,jobs[-1]['b'])
            jobs[-1]['items'].append(item)
        else:
            jobs.append(dict(a=start,b=end,items=[item]))
    if len(jobs)>6 or sum(j['b']-j['a'] for j in jobs)>540:
        raise SectionError('too_many_seconds')
    return jobs


def fingerprint(plan,local):
    key=[VERSION,plan['video_id'],plan['duration'],plan.get('language','')]
    if local:
        st=local.stat()
        key.extend([str(local.resolve()),st.st_size,st.st_mtime_ns])
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24]


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def save(path,data):
    # Independent writers must not rename or truncate the same .part file.
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix=path.name+'.',suffix='.part',delete=False,mode='w',encoding='utf-8') as f:
        part=Path(f.name)
        try:
            json.dump(data,f,allow_nan=False,separators=(',',':'))
        except BaseException:
            f.close();part.unlink(missing_ok=True);raise
    try:part.replace(path)
    finally:part.unlink(missing_ok=True)


def prune(cache, protect=()):
    files=sorted(((p.stat().st_mtime,p.stat().st_size,p) for p in cache.glob('*.mp4')
                  if p.is_file() and re.fullmatch('[0-9a-f]{24}_[0-9a-f]{16}',p.stem)))
    total=sum(size for _,size,_ in files)
    for _,size,p in files:
        if total<=CACHE_BYTES:
            break
        if p not in protect:
            p.unlink(missing_ok=True)
            p.with_suffix('.json').unlink(missing_ok=True)
            total-=size


def cached(cache,source,job):
    possible=[]
    for path in cache.glob(source+'_*.json'):
        try:
            meta=json.loads(path.read_text('utf-8'))
            a,b=meta['source_start'],meta['source_end']
            # A five-second trim should reuse the handles we already collected.
            if (number(a) and number(b) and 0 <= a < b <= a+160
                    and a <= job['a']+5 and job['b']-5 <= b):
                if all(a<=i['start']<i['end']<=b for i in job['items']):
                    possible.append((abs(a-job['a'])+abs(b-job['b']),path.with_suffix('.mp4'),meta))
        except (OSError,ValueError,KeyError,TypeError):
            continue
    for _,path,meta in sorted(possible):
        try:
            if path.stat().st_size>24*MIB or sha(path)!=meta['sha256']:
                continue
            check=preview.validate_proxy(path,meta['source_end']-meta['source_start'])
            if any(check[k]!=meta[k] for k in check):
                continue
            os.utime(path,None)
            return path,meta,True
        except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
            continue
    return None


@contextlib.contextmanager
def open_tracks(plan,budget):
    from yt_dlp import YoutubeDL
    os.environ['PATH']=str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH','')
    opts=dict(compat_opts={'no-certifi'},quiet=True,noprogress=True,logger=collect.Logger(),
              noplaylist=True,skip_download=True,socket_timeout=25,retries=1,extractor_retries=1)
    with YoutubeDL(opts) as ydl:
        vid=plan['video_id']
        info=ydl.extract_info(yt.watch(vid),download=False)
        yt.validate_info(info,vid,plan['duration'])
        selected=sections.choose(info,plan.get('language') or yt.original_language(info))
        tracks={}
        for name,fmt in zip(('video','audio'),selected):
            tracks[name]=sections.IndexedTrack(sections.remote(ydl,fmt,budget),plan['duration'])
        yield tracks


def produce(cache,source,job,duration,local,tracks):
    a,b=job['a'],job['b']
    tag=hashlib.sha256(repr((a,b)).encode()).hexdigest()[:16]
    target=cache/(source+'_'+tag+'.mp4')
    with tempfile.TemporaryDirectory(dir=cache,prefix='render-') as d:
        tmp=Path(d)
        parts={}
        for name,track in (tracks or {}).items():
            path=tmp/(name+'.mp4')
            parts[name]=(path,track.materialize(a,b,path))
        file=tmp/'proxy.mp4'
        meta=preview.render(file,a,b,local=local,tracks=parts,duration=duration)
        meta.update(sha256=sha(file),bytes=file.stat().st_size,
                    fragments={k:p for k,(_,p) in parts.items()})
        file.replace(target)
        save(target.with_suffix('.json'),meta)
    return target,meta,False


def measure_cached(path,meta,hit):
    """Use only local, versioned, checksum-bound evidence for a previously validated proxy."""
    key=[1,meta['sha256'],meta['source_start'],meta['source_end'],meta['audio'],dense.FPS,dense.HZ]
    cached_data=meta.pop('measurement',None)
    if hit and isinstance(cached_data,dict) and cached_data.get('key')==key:
        evidence=cached_data.get('data')
        if isinstance(evidence,dict):
            try:
                digest=hashlib.sha256(json.dumps(evidence,sort_keys=True,allow_nan=False).encode()).hexdigest()
            except (ValueError,TypeError):
                digest=None
            if digest is not None and digest==cached_data.get('digest'):
                return evidence,True
    evidence=dense.measure(path,meta)
    entry=dict(key=key,data=evidence,digest=hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest())
    with contextlib.suppress(OSError):
        save(path.with_suffix('.json'),meta | dict(measurement=entry))
    return evidence,False


def reason(exc):
    if isinstance(exc,SectionError):
        return str(exc)
    if isinstance(exc,subprocess.TimeoutExpired):
        return 'timeout'
    if isinstance(exc,subprocess.SubprocessError):
        return 'media_process_failed'
    if isinstance(exc,OSError):
        return 'io_error'
    return collect.classify(exc)


def package(output,report,files):
    output.mkdir(parents=True,exist_ok=True)
    suffix={'complete':'','partial':'_partial','failed':'_diagnostic'}[report['status']]
    dest=output/('StreamCut_Footage_'+report['video_id']+suffix+'.zip')
    # A new plan for the same replay must never overwrite earlier evidence.
    if dest.exists():
        try:
            with zipfile.ZipFile(dest) as z:
                same=json.loads(z.read('footage.json')).get('plan_sha256')==report['plan_sha256']
        except (OSError,ValueError,KeyError,zipfile.BadZipFile):same=False
        if not same:dest=dest.with_name(dest.stem+'_'+report['plan_sha256'][:16]+dest.suffix)
    part=dest.with_suffix('.zip.part')
    with zipfile.ZipFile(part,'w') as z:
        z.writestr('footage.json',json.dumps(report,allow_nan=False,ensure_ascii=False,indent=2),zipfile.ZIP_DEFLATED)
        for name,(path,evidence) in sorted(files.items()):
            z.write(path,name+'.mp4',zipfile.ZIP_STORED)
            z.writestr(name+'.json',json.dumps(evidence,allow_nan=False,separators=(',',':')),zipfile.ZIP_DEFLATED)
    part.replace(dest)
    print('Upload this ZIP to ChatGPT:',dest,flush=True)
    return dest


def initial(plan):
    return dict(schema=1,collector=VERSION,video_id=plan['video_id'],duration=plan['duration'],
                plan_sha256=hashlib.sha256(json.dumps(plan,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest(),
                status='failed',sections=[],errors=[])


def collect_ranges(plan,output,*,local=None,max_mib=64,provider=open_tracks):
    jobs=jobs_for(plan)
    report=initial(plan)
    report.update(mode='local' if local else 'network',planned_seconds=round(sum(j['b']-j['a'] for j in jobs),3))
    budget=sections.Budget(max_mib*MIB)
    files={}
    cache=output/'.footage-cache'
    try:
        if not all(shutil.which(n) for n in ('ffmpeg','ffprobe')):
            raise SectionError('ffmpeg_or_ffprobe_missing')
        if local and not local.is_file():
            raise SectionError('missing_local_source')
        source=fingerprint(plan,local)
        cache.mkdir(parents=True,exist_ok=True)
        prune(cache)
        hits=[cached(cache,source,j) for j in jobs]
        print(f"{len(jobs)} sections, {sum(bool(x) for x in hits)} cached. {report['planned_seconds']} seconds including handles.",flush=True)
        if not local:
            # Refuse an aggregate whole-replay request too, even when split across jobs.
            if report['planned_seconds'] >= plan['duration']*.90:
                raise SectionError('whole_replay_refused')
        def analyse(i,produced):
            path,meta,hit=produced
            evidence,reused=measure_cached(path,meta,hit)
            clips=[]
            for item in jobs[i]['items']:
                clips.append(dict(clip_id=item['clip_id'],start=item['start'],end=item['end'],
                             handles=[round(item['start']-meta['source_start'],3),round(meta['source_end']-item['end'],3)],
                             suggestion=dense.suggest(item,evidence,item.get('speech',[]))))
            name='section_%02d'%(i+1)
            return name,path,evidence,meta | dict(name=name,cached=hit,measurements_reused=reused,clips=clips)
        # Keep one provider client on one thread. Decode and analyse the previous
        # section while the next request is active. Two bounded workers for local input.
        with ThreadPoolExecutor(max_workers=2) as pool, contextlib.ExitStack() as stack:
            pending={}
            tracks=None
            network_error=None
            def local_job(i):
                return analyse(i,produce(cache,source,jobs[i],plan['duration'],local,None))
            for i,job in enumerate(jobs):
                print(f"Preparing {i+1}/{len(jobs)}",flush=True)
                try:
                    if hits[i]:
                        pending[pool.submit(analyse,i,hits[i])]=i
                    elif local:
                        pending[pool.submit(local_job,i)]=i
                    else:
                        if network_error:
                            raise SectionError(network_error)
                        if tracks is None:
                            try:
                                tracks=stack.enter_context(provider(plan,budget))
                                report['transport']='hls' if all(hasattr(t,'format_id') for t in tracks.values()) else 'indexed'
                                for track in tracks.values():
                                    needed={ref.first for k,j in enumerate(jobs) if not hits[k]
                                            for ref in track.select(j['a'],j['b'])}
                                    if len(needed)==len(track.refs):
                                        raise SectionError('whole_track_refused')
                            except Exception as exc:
                                network_error=reason(exc)
                                raise
                        produced=produce(cache,source,job,plan['duration'],None,tracks)
                        pending[pool.submit(analyse,i,produced)]=i
                except Exception as exc:
                    code=reason(exc)
                    if code in ('http_401','http_403','http_429','provider_access_refused','media_budget','range_ignored'):
                        network_error=code
                    report['errors'].append(dict(section=i+1,code=code))
                    print('Could not collect section',i+1,code,flush=True)
            total=0
            # Resolve in planned source order rather than worker completion order.
            # Under the result cap, the same sections must survive every run.
            for future in sorted(pending,key=pending.__getitem__):
                i=pending[future]
                try:
                    name,path,evidence,section=future.result()
                    if total+section['bytes']>RESULT_BYTES-2*MIB:
                        raise SectionError('result_limit')
                    files[name]=(path,evidence)
                    total+=section['bytes']
                    report['sections'].append(section)
                    print('Ready:',name,flush=True)
                except Exception as exc:
                    report['errors'].append(dict(section=i+1,code=reason(exc)))
    except Exception as exc:
        report['errors'].append(dict(code=reason(exc)))
    report['sections'].sort(key=lambda x:x['name'])
    report.update(status='complete' if len(files)==len(jobs) else 'partial' if files else 'failed',
                  media_budget_bytes=budget.limit,media_bytes=budget.received,range_requests=budget.requests)
    if budget.diagnostics:
        report['media_diagnostics']=budget.diagnostics
        if 'selected_transport' in budget.diagnostics:
            report['transport']=budget.diagnostics['selected_transport']
    print(report['status'], 'Media bytes received:',budget.received,flush=True)
    dest=package(output,report,files)
    with contextlib.suppress(OSError):
        prune(cache)
    return report,dest


def main():
    if not visual_collect.check_version() or collect.COLLECTOR_VERSION!=VERSION:
        return 2
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',type=Path,default=DEFAULT)
    p.add_argument('--local',type=Path,help='Existing, authorised recording on the same timeline')
    p.add_argument('--output',type=Path,default=collect.ROOT/'Results')
    p.add_argument('--max-mib',type=int,choices=range(1,129),metavar='1..128',default=64)
    p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
    a=p.parse_args()
    try:
        if a.plan.stat().st_size > MIB:
            raise SectionError('plan_size')
        plan=json.loads(a.plan.read_text('utf-8'))
        jobs_for(plan)
        initial(plan)
    except (OSError,ValueError,KeyError,TypeError,OverflowError):
        p.error('Invalid or missing footage plan. Extract the complete collector folder.')
    if not a.local and not a.worker:
        print('StreamCut V4. Retrieving short authorised sections only. No login or full replay.',flush=True)
        try:
            py=collect.bootstrap()
            return subprocess.call([str(py),str(Path(__file__).resolve()),'--worker',*sys.argv[1:]])
        except (OSError,subprocess.SubprocessError):
            report=initial(plan)
            report['errors'].append(dict(code='dependency_setup_failed'))
            package(a.output,report,{})
            return 1
    report,_=collect_ranges(plan,a.output,local=a.local,max_mib=a.max_mib)
    return 0 if report['status']=='complete' else 1

if __name__=='__main__':
    raise SystemExit(main())
