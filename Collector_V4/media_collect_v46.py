"""Unified selective media collector. Choose one advertised transport BEFORE requests.
Do not change transport after a refusal, retry access errors, or download full replays.
"""
from __future__ import annotations
import argparse, contextlib, json, os, re, subprocess, sys
from pathlib import Path
import collect, footage_collect as base, footage_hls as hls, sections, youtube_source as yt
from sections import SectionError

ROOT=Path(__file__).resolve().parent

def choose_transport(info,language,requested='auto'):
    if requested not in ('auto','hls','indexed'):raise ValueError('invalid transport')
    if requested in ('auto','hls'):
        try:return 'hls',hls.choose_hls(info,language)
        except SectionError:
            if requested=='hls':raise
    return 'indexed',sections.choose(info,language)

@contextlib.contextmanager
def open_media(plan,budget,requested='auto',resolution=360,*,cache=None):
    from yt_dlp import YoutubeDL
    binary_dir = str(Path(sys.executable).parent)
    if os.environ.get('PATH','').split(os.pathsep,1)[0] != binary_dir:
        os.environ['PATH'] = binary_dir + os.pathsep + os.environ.get('PATH','')
    log=collect.Logger()
    with YoutubeDL(dict(compat_opts={'no-certifi'},quiet=True,noprogress=True,logger=log,noplaylist=True,skip_download=True,socket_timeout=20,retries=0,extractor_retries=0,check_formats=False)) as ydl:
        budget.diagnostics['stage']='metadata'
        def fetch():
            try:
                info=ydl.extract_info(yt.watch(plan['video_id']),download=False)
                yt.validate_info(info,plan['video_id'],plan['duration'])
                if any(k.split(':')[-1] in ('access_restricted','rate_limited','http_forbidden') for k in log.events):
                    raise SectionError('provider_access_refused')
                return info
            except Exception as exc:
                collect.record_failure(log,exc,budget.diagnostics)
                raise
        info=fetch() if cache is None else cache.get(plan,fetch)
        budget.diagnostics['stage']='format_selection'
        language=plan.get('language') or yt.original_language(info)
        if resolution!=360:
            if requested!='hls':raise SectionError('production_requires_hls')
            mode,selected='hls',hls.choose_hls(info,language,resolution)
        else:mode,selected=choose_transport(info,language,requested)
        if cache is not None and hasattr(cache,'selected'):cache.selected(selected)
        budget.diagnostics.update(selected_transport=mode,format_ids=[re.sub(r'[^A-Za-z0-9_.-]', '_', str(f.get('format_id','')))[:80] for f in selected],stage='opening_tracks')
        print('Selected advertised transport:',mode,'formats:',*[f.get('format_id') for f in selected],flush=True)
        # Same transport and limits on every page, even on a playlist hit.
        reuse = mode == 'hls' and resolution == 360 and hasattr(cache, 'take_indexes')
        opened = cache.clock() if reuse else None
        indexes = cache.take_indexes(selected) if reuse else None
        try:
            if mode == 'hls':
                tracks = {}
                failure = {'code': None}
                for kind, fmt in zip(('video','audio'), selected):
                    options = {'validated_refs': indexes[kind]} if indexes else {}
                    track = hls.HlsTrack(ydl, fmt, budget, plan['duration'], kind, **options)
                    track.failure = failure
                    tracks[kind] = track
                if indexes:
                    budget.diagnostics['playlists_reused'] = True
                    print('Reused both validated review playlists. No additional playlist requests.', flush=True)
            else:
                tracks = {k: sections.IndexedTrack(sections.remote(ydl,f,budget),plan['duration'])
                          for k,f in zip(('video','audio'), selected)}
            budget.diagnostics['stage'] = 'tracks_ready'
            yield tracks
            if reuse:
                if failure['code'] is not None:
                    cache.clear()
                elif indexes is None:
                    cache.remember_indexes(selected, tracks, opened)
        except BaseException:
            if cache is not None and hasattr(cache, 'clear'):
                cache.clear()
            raise


def read_plan(path):
    if path.stat().st_size>sections.MIB:raise ValueError('oversized plan')
    p=json.loads(path.read_text('utf-8-sig'))
    if not isinstance(p,dict) or p.get('schema')!=1:raise ValueError('invalid plan')
    yt.watch(p['video_id'])
    if not base.number(p['duration']) or not 8<=p['duration']<=86400:raise ValueError('invalid duration')
    if p.get('items')!=[]:base.jobs_for(p)
    base.initial(p)
    return p

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan',type=Path,required=True);p.add_argument('--output',type=Path,default=ROOT/'Results_V46_Media');p.add_argument('--max-mib',type=int,choices=range(1,129),default=64,metavar='1..128');p.add_argument('--transport',choices=('auto','hls','indexed'),default='auto');p.add_argument('--local',type=Path);p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS);a=p.parse_args()
    try:plan=read_plan(a.plan)
    except (OSError,ValueError,KeyError,TypeError):p.error('Invalid/missing footage plan; specify the actual JSON file.')
    if not plan['items']:
        print('No worthwhile footage requested. Nothing to collect.');return 0
    if not base.visual_collect.check_version():return 2
    if not a.worker and not a.local:
        try:py=collect.bootstrap()
        except (OSError,subprocess.SubprocessError):print('Setup failed; no media requested.');return 1
        return subprocess.call([str(py),str(Path(__file__).resolve()),*sys.argv[1:],'--worker'])
    out=a.output.resolve()/plan['video_id']
    report,_=base.collect_ranges(plan,out,local=a.local,max_mib=a.max_mib,provider=lambda plan,budget:open_media(plan,budget,a.transport))
    return 0 if report['status']=='complete' else 1
if __name__=='__main__':raise SystemExit(main())
