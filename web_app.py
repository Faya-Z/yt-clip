"""StreamCut V6.4: loopback-only browser UI over the existing job runner.
The browser never receives OAuth tokens. No network-facing server or paid fallback.
"""
from __future__ import annotations
import argparse, collections, contextlib, functools, hashlib, hmac, json, os, re, secrets, socket, subprocess, sys, tempfile, threading, time, webbrowser, zipfile
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
import job_runner as runner
import replay_recovery_v91 as recovery
import account_store
import storage_v65 as storage
import review_v73 as human
import review_hd as hd
import feedback_v80 as feedback
import editing_styles_v96 as looks
import export_workflow_v81 as workflow
import download_exports_v83 as delivery
import caption_regeneration_v84 as regen
import release_safety_v84 as release_safety
import bulk_recovery_v84 as bulk_recovery
import rejection_v85 as rejection
import delete_clip_v90 as deletion
import publication_v91 as posted
import reaction_v91 as reaction
import job_cleanup_v90 as cleanup
import tiktok_post_v90 as tiktok_post
import export_progress_v81 as export_progress
import importlib.util
from Collector_V4.framing_v65 import validate_overlay
from Collector_V4 import subtitles_v66 as subtitles

ROOT=Path(__file__).resolve().parent
JOB_ID=re.compile(r'[A-Za-z0-9_-]{11}(?:-[A-Za-z0-9_-]{1,40})?\Z')
PAGE=re.compile(r'page_[0-9]{3,4}\Z')
CLIP=re.compile(r'c[0-9]{3,6}\.mp4\Z')
EXPORT_VARIANT=storage.VARIANT
DIGEST=re.compile(r'[a-f0-9]{64}\Z')
MAX_UPLOAD=128*1024**2
MAX_JSON=16*1024
COMPLETE={'previews_ready','previews_ready_with_deferred_leads','no_media_candidates'}

STAGES={f'Stage: {name}':name for name in ('Collecting evidence','Preparing saved evidence','Discovery','Planning','Footage','Editing evidence','Editorial refinement','Rendering')}

class UserError(ValueError):pass

@functools.lru_cache(maxsize=4096)
def _journal_row(path,size,modified,changed,inode):
    return small_json(path,{}) or {}

def journal_usage(job,request_files=None,*,after=None):
    rows = []
    current = []
    for path in ((job/'requests').glob('*.json') if request_files is None else request_files):
        if not re.fullmatch(r'[0-9]{6}\.json', path.name):
            continue
        try:
            st = path.stat()
            row=_journal_row(path, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)
            rows.append(row)
            if after is not None and int(path.stem)>after:
                current.append(row)
        except OSError:
            continue
    usage=runner.summarized_usage(rows)
    if after is not None:
        run=runner.summarized_usage(current)
        usage.update(run_reported_tokens=run['reported_tokens']['total_tokens'],
                     run_usage_records=run['usage_records'])
    return usage


def small_json(path,default=None):
    try:
        if not path.is_file() or path.stat().st_size>2*1024**2:return default
        return json.loads(path.read_text('utf-8-sig'))
    except (OSError,ValueError):return default

@functools.lru_cache(maxsize=128)
def _polled_json(path,size,modified,changed,inode):
    return small_json(path)

def polled_json(path,default):
    try:
        st=path.stat()
        if st.st_size>128*1024:return small_json(path,default)
        row=_polled_json(path,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino)
        return row if row is not None else default
    except OSError:return default

def open_browser(url):
    if os.name=='nt':
        for base in (os.environ.get('LOCALAPPDATA'),os.environ.get('PROGRAMFILES'),os.environ.get('PROGRAMFILES(X86)')):
            if base:
                exe=Path(base)/'BraveSoftware/Brave-Browser/Application/brave.exe'
                if exe.is_file():
                    try:subprocess.Popen([str(exe),url]);return
                    except OSError:pass
    webbrowser.open(url)

class Controller:
    def __init__(self,root=ROOT,account=None):
        self.root=Path(root).resolve();self.jobs=self.root/'Jobs';self.imports=self.root/'Web_Imports'
        self.lock=threading.RLock();self.run=None;self.lines=collections.deque(maxlen=300);self.serial=0;self.worker=None;self.upload_lock=threading.Lock();self.shutdown=None
        self.account=account if account is not None else account_store.Store(runner.p.STATE_DIR);self.auth_thread=None;self.auth_action=None;self.auth_notice="";self.regeneration_done=threading.Event();self.regeneration_done.set();self.last_empty_cleanup=None;self.post_trends=tiktok_post.Trends(self.root);self.closing=False
    def account_status(self):
        with self.lock:
            status=self.account.status()
            if self.auth_action:status.update(status=self.auth_action,detail={'connecting':'Complete sign-in in your browser.','checking':'Verifying saved ChatGPT login…','disconnecting':'Removing saved login…'}[self.auth_action])
            elif self.auth_notice:
                status['detail']=self.auth_notice
                if status['status']=='connected':status['status']='unverified'
            return status
    def account_action(self,action):
        with self.lock:
            if self.auth_action or (self.run and self.run['running']):raise UserError('Wait for the current account operation or job to finish.')
            if not self.account.supported:raise UserError('Saved account connection requires Windows.')
            status=self.account_status()
            if action=='check' and not status['saved']:raise UserError('Connect ChatGPT first.')
            if action=='connect' and status['status']=='connected':raise UserError('ChatGPT is already connected.')
            if action=='connect' and status['saved'] and status['status']=='unverified':raise UserError('Check the existing connection or disconnect first.')
            self.auth_action={'connect':'connecting','check':'checking','disconnect':'disconnecting'}[action];self.auth_notice=''
            def work():
                notice=''
                try:
                    with runner.locked(self.account.root):
                        if action=='disconnect':
                            revoked=self.account.disconnect();notice='Disconnected. Remote revocation '+('confirmed.' if revoked else 'not confirmed; manage connections in ChatGPT settings.')
                        elif action=='connect':self.account.connect()
                        else:self.account.check()
                except Exception as exc:
                    notice='Account operation did not complete. '+('Another StreamCut session is using this account.' if isinstance(exc,runner.Pause) else 'Check the connection or reconnect.')
                finally:
                    with self.lock:self.auth_action=None;self.auth_notice=notice
            self.auth_thread=threading.Thread(target=work,name='streamcut-account',daemon=False);self.auth_thread.start()
            return self.account_status()
    def auto_check(self,initial=False):
        with self.lock:
            if self.auth_action or (self.run and self.run['running']):return
            state=self.account_status()
            if state['saved'] and (initial or (state['status']=='connected' and time.time()-state['checked']>=account_store.CHECK_INTERVAL)):
                try:self.account_action('check')
                except UserError:pass
    def path(self,jid):
        if not isinstance(jid,str) or not JOB_ID.fullmatch(jid):raise UserError('Invalid job ID.')
        p=(self.jobs/jid).resolve()
        if p.parent!=self.jobs.resolve():raise UserError('Invalid job path.')
        return p
    def resolve_source(self,source):
        if not isinstance(source,str) or not source.strip() or len(source)>2048:raise UserError('Enter a YouTube URL or choose a replay ZIP.')
        source=source.strip().strip('"')
        if source.startswith('upload:'):
            digest=source[7:]
            if not DIGEST.fullmatch(digest):raise UserError('Invalid imported replay.')
            p=self.imports/(digest+'.zip')
            if not p.is_file():raise UserError('Imported ZIP no longer exists.')
            return str(p),runner.archive_info(p)['video_id']
        if source.lower().endswith('.zip'):
            p=Path(source).expanduser()
            if not p.is_absolute() or not p.is_file():raise UserError('Paste a valid absolute ZIP path or use Import ZIP.')
            return str(p.resolve()),runner.archive_info(p)['video_id']
        vid=runner.yt.video_id(source);return runner.yt.watch(vid),vid
    def log(self,line):
        # Logs are rendered as text. Do not include OAuth URLs or signed media URLs.
        line=re.sub(r'https?://[^\s\"\'<>]+',lambda m: m[0] if m[0].startswith('https://chatgpt.com/settings/') else '[URL omitted]',str(line))
        with self.lock:
            if self.run and line.strip() in STAGES:self.run['phase']=STAGES[line.strip()]
            self.serial+=1;self.lines.append({'id':self.serial,'text':line[:2000]})
    def start(self,data):
        if not isinstance(data,dict) or data.get('consent') is not True:raise UserError('Confirm media permission and ChatGPT plan usage first.')
        token_pause=data.get('token_pause',0)
        if not runner.valid_int(token_pause,0,10000000):raise UserError('Invalid token pause.')
        auto=data.get('auto_config') is True
        requests,total,seconds=(data.get(k) for k in ('requests','total','seconds'))
        if not all((runner.valid_int(requests,1,100),runner.valid_int(total,1,500),runner.valid_int(seconds,60,3600))):raise UserError('Check request and footage limits.')
        additional=data.get('adaptive_seconds',0)
        if type(additional) is not int or (additional!=0 and not runner.valid_int(additional,60,3600)):raise UserError('Additional footage ceiling must be 0 or 60–3600 seconds.')
        model=data.get('model','')
        if not isinstance(model,str) or len(model)>120 or not re.fullmatch(r'[A-Za-z0-9_.:-]*',model):raise UserError('Invalid model override.')
        with self.lock:
            if self.run and self.run['running']:raise UserError('Another job is already running.')
            jid=data.get('job_id')
            if jid:
                dest=self.path(jid)
                if not dest.is_dir():raise UserError('Saved job not found.')
                vid=jid[:11];source=runner.yt.watch(vid)
            else:
                source,vid=self.resolve_source(data.get('source'));jid=vid;dest=self.path(jid)
                if source.lower().endswith('.zip') and (dest/'source.zip').is_file():
                    old=runner.archive_info(dest/'source.zip');new=runner.archive_info(Path(source))
                    if not old.get('inputs',{}).get('visuals',{}).get('usable') and new.get('inputs',{}).get('visuals',{}).get('usable'):
                        jid=vid+'-visual-retry';dest=self.path(jid)
                        if (dest/'source.zip').exists() and runner.p.digest(dest/'source.zip')!=runner.p.digest(Path(source)):raise UserError('A different visual recovery job already exists.')
            settings=small_json(dest/'settings.json',{}) or {}
            status=small_json(dest/'status.json',{}) or {}
            cfg=runner.autoconfig.load(dest) if auto else None
            # Preserve manual historical plans when opening an existing job.
            if auto and settings and not cfg:
                auto=False;seconds=settings['max_seconds'];additional=(small_json(dest/'adaptive_limit.json',{}) or {}).get('additional_seconds',0)
                total=status.get('requests',{}).get('job_attempt_cap',total);requests=min(total,requests)
            if cfg:
                requests,total,seconds=cfg['requests'],cfg['total'],cfg['seconds'];additional=(small_json(dest/'adaptive_limit.json',{}) or {}).get('additional_seconds',cfg['adaptive_seconds'])
            if status.get('status') in COMPLETE:
                if not additional or status.get('status')!='previews_ready_with_deferred_leads' or status.get('adaptive_complete') is True:raise UserError('This job already has completed results. Open its review instead.')
                if not (dest/'media_pages.json').is_file() or not status.get('deferred_events'):raise UserError('No saved deferred candidate plan to continue.')
            saved_limit=small_json(dest/'adaptive_limit.json',{}) or {}
            if saved_limit and not additional:raise UserError('Resume with an explicit additional footage ceiling.')
            if additional and additional<status.get('adaptive_seconds_committed',0):raise UserError('The additional ceiling is below already committed footage.')
            if settings:
                if settings.get('max_seconds')!=seconds:raise UserError('Resume using the saved footage limit.')
                if settings.get('local_sha256') is not None:raise UserError('This earlier local-recording job must be resumed with the original CLI.')
                if model and model!=settings.get('model'):raise UserError('Resume using the saved model.')
                model=settings.get('model') or model
            if self.auth_action or self.account_status()['status']!='connected':raise UserError('Connect ChatGPT in the account panel before starting analysis.')
            hit=None if source.lower().endswith('.zip') else recovery.candidate(dest)
            if hit and data.get('recheck')!=hit[0]:
                return dict(recheck=hit[0],job_id=jid)
            temp=tempfile.TemporaryDirectory(prefix='streamcut-web-');pause=Path(temp.name)/'pause'
            args=[sys.executable,'-u',str(self.root/'job_runner.py'),source,'--jobs',str(self.jobs),'--token-pause',str(token_pause),'--run-requests',str(requests),'--job-requests',str(total),'--max-seconds',str(seconds),'--pause-file',str(pause),'--saved-account']
            if hit:args+=['--metadata-recheck',hit[0]]
            if not settings:
                args+=['--adaptive-initial']
                if data.get('pair_adaptive') is True:args+=['--pair-adaptive']
            if auto:args+=['--auto-config']
            if additional:args+=['--adaptive-seconds',str(additional)]
            if model:args+=['--model',model]
            if jid!=vid:args+=['--name',jid[12:]]
            self.lines.clear();self.run=dict(job_id=jid,running=True,pause_requested=False,exit_code=None,started=int(time.time()),requests=requests,total=total,seconds=seconds,model=model)
            self.run.update(token_pause=token_pause,auto_config=auto,
                            start_attempts=sum(1 for f in (dest/'requests').glob('*.json')
                                               if re.fullmatch(r'[0-9]{6}\.json',f.name) and f.is_file()))
            self.pause_path=pause;self.log('Starting job · using saved ChatGPT account.\n')
            self.worker=threading.Thread(target=self._execute,args=(args,temp),name='streamcut-job',daemon=False);self.worker.start()
            return dict(self.run)
    def start_export(self,jid,data):
        if not isinstance(data,dict) or data.get('consent') is not True:raise UserError('Confirm permission to retrieve this selected HD section.')
        page,clip,res,mode,x,y,cap=(data.get(k) for k in ('page','clip','resolution','mode','x','y','max_mib'))
        if not isinstance(page,str) or not PAGE.fullmatch(page) or not isinstance(clip,str) or not CLIP.fullmatch(clip+'.mp4') or type(res) is not int or res not in (720,1080) or mode not in ('fit','crop','original','track') or not all((runner.valid_int(x,0,100),runner.valid_int(y,0,100),runner.valid_int(cap,32,256))):raise UserError('Invalid export settings.')
        text=validate_overlay(data.get('text',''),data.get('placement','top'),data.get('font_size',65))
        track,offset,subsize=subtitles.options(data.get('subtitles','off'),data.get('subtitle_offset',0),data.get('subtitle_size',54))
        if track!='off' and text and data.get('placement','top')=='bottom':raise UserError('Choose top or middle title placement with subtitles.')
        if mode=='track' and importlib.util.find_spec('cv2') is None:raise UserError('Enable subject tracking using Enable_Subject_Tracking.bat, then restart StreamCut.')
        with self.lock:
            if self.auth_action or (self.run and self.run['running']):raise UserError('Wait for the current account operation or job to finish.')
            d=self.saved(jid);job=self.path(jid)
            if d['settings'].get('local_sha256') is not None:raise UserError('Local-recording jobs require the original HD source; no automatic remote substitution.')
            matches=[c for c in d['clips'] if c['page']==page and c['file']==clip+'.mp4']
            if len(matches)!=1:raise UserError('Clip not listed in saved previews.')
            tr0,tr1=data.get('trim_start'),data.get('trim_end')
            if tr0 is not None or tr1 is not None:
                if type(tr0) is not int or type(tr1) is not int or not 0<=tr0<tr1<=round((matches[0]['end']-matches[0]['start'])*1000) or tr1-tr0<1000:raise UserError('Trim must be at least one second, within the preview.')
            manifest=job/page/'previews/manifest.json'
            if not manifest.resolve().is_relative_to(job):raise UserError('Invalid manifest path.')
            if track!='off':subtitles.load(manifest,clip,track,offset)
            temp=tempfile.TemporaryDirectory(prefix='streamcut-export-');self.pause_path=Path(temp.name)/'pause'
            args=[sys.executable,'-u',str(self.root/'Collector_V4/production.py'),'--manifest',str(manifest),'--clip',clip,'--resolution',str(res),'--mode',mode,'--x',str(x),'--y',str(y),'--max-mib',str(cap)]
            if text:args+=['--text='+text,'--placement',data.get('placement','top'),'--font-size',str(data.get('font_size',65))]
            if track!='off':args+=['--subtitles',track,'--subtitle-offset',str(offset),'--subtitle-size',str(subsize)]
            if tr0 is not None:args+=['--trim-start',str(tr0),'--trim-end',str(tr1)]
            self.lines.clear();self.run=dict(job_id=jid,kind='export',running=True,pause_requested=False,exit_code=None,started=int(time.time()),requests=0,total=0,seconds=0,model='')
            self.log('Starting HD export · no cloud AI requests.\n');self.worker=threading.Thread(target=self._execute,args=(args,temp),name='streamcut-export',daemon=False);self.worker.start();return dict(self.run)
    def review_action(self,jid,page,cid,action,data=None):
        job=self.path(jid)
        with self.lock:
            if self.run and self.run['running']:raise UserError('Wait for the current job or export to finish.')
            if not job.is_dir():raise UserError('Saved job not found.')
            if self.queued_for(jid,page,cid):raise UserError('This clip has a queued export.')
            try:
                with runner.locked(job):
                    if action=='context':return human.prepare(job,page,cid)
                    if action=='save':
                        result=human.save(job,page,cid,data)
                        if result['status']=='rejected':
                            rejection.remove(job,page,cid);self.last_empty_cleanup=None
                            result['preview_delete_pending']=(job/page/'previews'/(cid+'.mp4')).exists()
                            if result['preview_delete_pending']:self.log('Rejected preview file locked; automatic cleanup will retry.\n')
                        return result
                    if action=='feedback':return feedback.save(job,page,cid,data)
            except runner.Pause:raise UserError('Job is already running.') from None
    def delete_clip(self,jid,page,cid):
        with self.lock:
            if self.auth_action or (self.run and self.run['running']):raise UserError('Wait for the current operation to finish.')
            job=self.path(jid)
            if not job.is_dir() or cleanup.linked(job) or cleanup.linked(self.jobs):raise UserError('Saved job not found or linked.')
            if self.queued_for(jid,page,cid):raise UserError('This clip has a queued export.')
            try:
                with runner.locked(job):
                    destinations=[]
                    if self.run and (self.run.get('job_id')==jid or jid in self.run.get('bulk_jobs',[])):
                        for row in [self.run,*self.run.get('bulk_results',[])]:
                            if (row.get('job_id',self.run['job_id']),row.get('page'),row.get('clip_id'))==(jid,page,cid) and row.get('download_path'):destinations.append(Path(row['download_path']).parent)
                    result=deletion.start(self.root,job,page,cid,destinations)
            except runner.Pause:raise UserError('Job is already running.') from None
            if self.run and (self.run.get('job_id')==jid or jid in self.run.get('bulk_jobs',[])):
                if (self.run.get('job_id'),self.run.get('page'),self.run.get('clip_id'))==(jid,page,cid):self.run=None
                elif self.run.get('bulk_results'):self.run['bulk_results']=[x for x in self.run['bulk_results'] if (x.get('job_id',self.run['job_id']),x.get('page'),x.get('clip_id'))!=(jid,page,cid)]
            self.last_empty_cleanup=None
            self.auto_clean_empty_jobs()
            return result
    def regenerate_captions(self,jid,page,cid,data):
        job=self.path(jid)
        if not isinstance(data,dict) or data.get('consent') is not True:raise UserError('Confirm one caption-only ChatGPT request.')
        with self.lock:
            if self.auth_action or self.run and self.run['running']:raise UserError('Wait for the current operation.')
            if self.account_status()['status']!='connected':raise UserError('Connect ChatGPT first.')
            state=self.saved(jid,details=False);cap=state['summary'].get('requests',{}).get('job_attempt_cap')
            if not runner.valid_int(cap,1,500):raise UserError('Saved job has no verified request limit.')
            model=state['settings'].get('model')
            if not model:raise UserError('Saved job model unavailable.')
            human.lookup(job,page,cid,verify=True)
            self.regeneration_done.clear()
            self.run=dict(job_id=jid,kind='caption',running=True,started=int(time.time()),requests=1,total=cap,seconds=0,model=model,phase='caption_regeneration',pause_requested=False,exit_code=None)
            self.log('Regenerating five headlines · one explicit request. Original captions retained.\n')
        code=1
        try:
            with runner.locked(job):
                budget=runner.RequestBudget(job/'requests',1,cap)
                budget.stage='captions'
                if not budget.remaining:raise UserError('Saved job request cap reached; no request sent.')
                if budget.recoverable:raise UserError('Recover interrupted analysis first.')
                with runner.cloud_session(saved=True) as session:
                    chosen=runner.model_for(session,model)
                    rows=regen.regenerate(job,page,cid,session,chosen,budget)
                code=0
                return {'captions':rows}
        except (OSError,ValueError,KeyError,TypeError,runner.Pause,runner.cloud.CloudError) as exc:
            raise UserError(str(exc)[:300] if isinstance(exc,(ValueError,runner.Pause,runner.cloud.CloudError)) else 'Regeneration failed; original captions retained.') from None
        finally:
            with self.lock:
                self.run.update(running=False,ended=int(time.time()),exit_code=code,phase='complete' if code==0 else 'failed')
                self.log('Caption request finished.\n' if code==0 else 'Caption request stopped; original alternatives retained.\n');self.regeneration_done.set()

    def queued_exports(self):
        path=self.root/'Web_Runtime'/'approved_export_queue.json'
        if not path.exists():return []
        if path.is_symlink() or path.stat().st_size>1048576:raise UserError('Invalid export queue file.')
        rows=human.read(path)
        if not isinstance(rows,list) or len(rows)>100:raise UserError('Invalid export queue file.')
        for row in rows:
            if not isinstance(row,dict) or not JOB_ID.fullmatch(str(row.get('job_id',''))) or not PAGE.fullmatch(str(row.get('page',''))) or not CLIP.fullmatch(str(row.get('clip_id',''))+'.mp4') or not isinstance(row.get('review'),dict) or row.get('status') not in ('queued','paused','starting','failed'):
                raise UserError('Invalid export queue entry.')
        return rows
    def save_export_queue(self,rows):
        path=self.root/'Web_Runtime'/'approved_export_queue.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        human.cloud.atomic_json(path,rows)
    def queue_snapshot(self):
        return [{k:v for k,v in row.items() if k!='review'} for row in self.queued_exports()]
    def queued_for(self,jid,page,cid):
        return any((r['job_id'],r['page'],r['clip_id'])==(jid,page,cid) and r['status'] in ('queued','paused') for r in self.queued_exports())
    def manage_export_queue(self,data):
        with self.lock:
            rows=self.queued_exports()
            if data.get('action')=='resume':
                if self.run and self.run['running']:raise UserError('Wait for the current export.')
                if not workflow.authorized(self.root):raise UserError('Authorize selected HD retrieval first.')
                for row in rows:
                    if row['status']=='paused':row['status']='queued'
                self.save_export_queue(rows);self.drain_export_queue()
            elif data.get('action')=='remove':
                key=(data.get('job_id'),data.get('page'),data.get('clip_id'))
                rows=[r for r in rows if (r['job_id'],r['page'],r['clip_id'])!=key or r['status']=='starting']
                self.save_export_queue(rows)
            else:raise UserError('Invalid export queue action.')
            return self.queue_snapshot()
    def drain_export_queue(self):
        with self.lock:
            if self.closing or self.auth_action or self.run and self.run['running'] or not workflow.authorized(self.root):return
            rows=self.queued_exports()
            # A crash during dispatch must not silently submit another retrieval.
            for row in rows:
                if row['status']=='starting':row.update(status='failed',error='Interrupted before export started; approve again to retry.')
            item=next((r for r in rows if r['status']=='queued'),None)
            if not item:
                if rows:self.save_export_queue(rows)
                return
            item['status']='starting';self.save_export_queue(rows)
            try:
                self.approve_export(item['job_id'],item['page'],item['clip_id'],{'review':item['review'],'consent':False},dispatch=True)
            except (UserError,ValueError,OSError,KeyError,TypeError,runner.Pause) as exc:
                item.update(status='failed',error='Queued approval could not start; approve again to retry.');self.log('Queued approval could not start. No automatic retry.\n')
            else:rows.remove(item)
            self.save_export_queue(rows)
    def approve_export(self,jid,page,cid,data,*,dispatch=False):
        job=self.path(jid)
        if not isinstance(data,dict) or not isinstance(data.get('review'),dict):raise UserError('Invalid approval')
        with self.lock:
            active=self.run if self.run and self.run['running'] else None
            if self.auth_action or active and active.get('kind')!='export':raise UserError('Wait for the current operation.')
            if not workflow.authorized(self.root) and data.get('consent') is not True:raise UserError('Authorize selected HD retrieval first.')
            if self.saved(jid,details=False)['settings'].get('local_sha256') is not None:raise UserError('Original local recording required for HD export.')
            if not dispatch:
                rows=self.queued_exports();key=(jid,page,cid)
                if any((r['job_id'],r['page'],r['clip_id'])==key and r['status'] in ('queued','paused') for r in rows):raise UserError('This clip is already queued.')
                if active:
                    if (active.get('job_id')==jid or jid in active.get('bulk_jobs',[])) and (active.get('bulk_total') or (active.get('page'),active.get('clip_id'))==(page,cid)):
                        raise UserError('This clip or bulk job is already exporting.')
                    # Validate without writing to the job currently locked by the exporter.
                    _,validated=human.build_review(job,page,cid,data['review']|{'status':'approved'})
                    rows=[r for r in rows if (r['job_id'],r['page'],r['clip_id'])!=key]
                    if len(rows)>=100:raise UserError('Export queue full; finish existing exports first.')
                    rows.append(dict(job_id=jid,page=page,clip_id=cid,review=validated,status='queued'))
                    if data.get('consent') is True:workflow.set_authorized(self.root,True)
                    self.save_export_queue(rows);self.log('Approved clip added to export queue.\n')
                    return {'queued':True,'export_queue':self.queue_snapshot()}
                if any((r['job_id'],r['page'],r['clip_id'])==key for r in rows):
                    self.save_export_queue([r for r in rows if (r['job_id'],r['page'],r['clip_id'])!=key])
            try:
                with runner.locked(job):
                    if dispatch:
                        path,validated=human.build_review(job,page,cid,data['review']|{'status':'approved'})
                        if validated!=data['review']:raise UserError('Queued clip evidence or approval changed; approve again.')
                        human.cloud.atomic_json(path,validated)
                    else:human.save(job,page,cid,data['review']|{'status':'approved'})
                    hd.approved(job,page,cid,1080,workflow.CAP)
                    found=hd.available(job,page,cid,1080,verify=True)
                    if found and human.batch.sha(found[0])==found[1]['sha256']:
                        file=workflow.save_copy(job,page,cid,1080,*found)
                        downloaded,warning=self.deliver(file,found[1]['sha256'])
                        if data.get('consent') is True:workflow.set_authorized(self.root,True)
                        self.lines.clear();self.run=dict(job_id=jid,kind='export',running=False,pause_requested=False,exit_code=1 if warning else 0,started=int(time.time()),ended=int(time.time()),requests=0,total=0,seconds=0,model='',page=page,clip_id=cid,resolution=1080,phase='delivery_pending' if warning else 'complete',progress={'phase':'delivery_pending'} if warning else {'phase':'complete','percent':100},output=str(file.relative_to(job)),output_bytes=file.stat().st_size,reused=True,download_path=downloaded,delivery_warning=warning)
                        self.log('Existing verified export reused · no download or render.\n')
                        if warning:self.log(warning+'\n')
                        return dict(self.run)
            except runner.Pause:raise UserError('Job is already running.') from None
            if data.get('consent') is True:workflow.set_authorized(self.root,True)
            return self.start_local_export(jid,page,cid,dict(resolution=1080,max_mib=workflow.CAP,consent=True,auto_save=True))
    def deliver(self,file,digest, destination=None):
        try:return str(delivery.save(self.root,file,digest,destination=destination)),None
        except (OSError,ValueError):return None,'Video verified in job Exports, but copying to the download folder failed. Retry saving from Exports; no rendering needed.'
    def export_library(self):
        rows=[]
        for job in self.jobs.glob('*'):
            if not JOB_ID.fullmatch(job.name) or not job.is_dir() or job.is_symlink():continue
            archive=job/'Exports'
            if archive.is_symlink():continue
            for path in archive.glob('*.mp4'):
                if not delivery.NAME.fullmatch(path.name) or not path.name.startswith(job.name+'_page_') or path.is_symlink() or deletion.archive_deleted(job,path):continue
                try:
                    st=path.stat();rows.append(dict(job_id=job.name,name=path.name,display_name=delivery.event_stem(path)+'.mp4',bytes=st.st_size,updated=int(st.st_mtime)))
                except OSError:continue
        rows.sort(key=lambda r:r['updated'],reverse=True)
        return dict(folder=str(delivery.folder(self.root)),items=rows[:500],total=len(rows))
    def delivery_action(self,action,data):
        with self.lock:
            if action=='open':return dict(folder=delivery.open_folder(self.root))
            if self.run and self.run['running']:raise UserError('Finish the current export before changing or copying files.')
            if action=='settings':return dict(folder=delivery.set_folder(self.root,data.get('folder')))
            if action=='copy':
                job=self.path(data.get('job_id'));path,digest=delivery.archived(job,data.get('name'))
                if deletion.archive_deleted(job,path):raise UserError('Clip has been deleted.')
                output=delivery.save(self.root,path,digest);return dict(path=str(output))
            raise UserError('Invalid export action.')
    def bulk_export(self,jid,data):
        """Only explicitly selected, validated choices; serial export, no new AI or implicit approvals."""
        items=data.get('items') if isinstance(data,dict) else None
        if not isinstance(items,list) or not 1<=len(items)<=20:raise UserError('Select 1–20 clips to export.')
        groups={}
        for item in items:
            if not isinstance(item,dict):raise UserError('Invalid selection.')
            source=item.get('job_id',jid)
            if jid!='*' and source!=jid:raise UserError('Wrong replay for this selection.')
            path=self.path(source)
            if not path.is_dir() or path.name!=source or cleanup.linked(self.jobs) or cleanup.linked(self.jobs/source):raise UserError('Saved job not found or linked.')
            groups.setdefault(source,[]).append(item)
        with self.lock:
            if self.auth_action or self.run and self.run['running']:raise UserError('Wait for the current operation.')
            if not workflow.authorized(self.root) and data.get('consent') is not True:raise UserError('Authorize selected HD retrieval first.')
            batches={};prepared=[]
            with contextlib.ExitStack() as locks:
                for source,choices in groups.items():
                    job=self.path(source)
                    if self.saved(source)['settings'].get('local_sha256') is not None:raise UserError('Original local recording required for HD export.')
                    locks.enter_context(runner.locked(job))
                    pairs=batches[source]=[]
                    posts=posted.history(self.root,source[:11])
                    for item in choices:
                        if not isinstance(item,dict) or not isinstance(item.get('review'),dict):raise UserError('Invalid selected review.')
                        page,cid=item.get('page'),item.get('clip_id')
                        if not isinstance(page,str) or not PAGE.fullmatch(page) or not isinstance(cid,str) or not CLIP.fullmatch(cid+'.mp4') or (page,cid) in pairs:raise UserError('Invalid or duplicate selected clip.')
                        if self.queued_for(source,page,cid):raise UserError('A selected clip is already queued.')
                        review=item['review']
                        if all(type(review.get(k)) is int for k in ('start_ms','end_ms')) and posted.match(posts,'/'.join((source,page,cid)),review['start_ms'],review['end_ms']):
                            raise UserError('Already posted or overlapping a posted clip. Export individually to override.')
                        pairs.append((page,cid));prepared.append(human.build_review(job,page,cid,item['review']|{'status':'approved'}))
                for path,value in prepared:human.cloud.atomic_json(path,value)
                for source,pairs in batches.items():
                    for page,cid in pairs:hd.approved(self.path(source),page,cid,1080,workflow.CAP)
            if data.get('consent') is True:workflow.set_authorized(self.root,True)
            first=next(iter(batches))
            return self.start_local_export(first,*batches[first][0],dict(resolution=1080,max_mib=workflow.CAP,consent=True,auto_save=True),batch=batches[first],groups=batches)
    def resume_bulk(self,jid):
        job=self.path(jid)
        with self.lock:
            if self.auth_action or self.run and self.run['running']:raise UserError('Wait for the current operation.')
            if not workflow.authorized(self.root):raise UserError('Authorise selected HD retrieval before resuming.')
            with runner.locked(job):
                doc=bulk_recovery.load(job)
                if not doc:raise UserError('No unfinished export queue.')
                pairs=bulk_recovery.remaining(job,doc)
                if not pairs:raise UserError('All selected exports are already complete.')
                if doc.get('destination')!=str(delivery.folder(self.root)):raise UserError('Download folder changed; select clips again to use the new folder.')
            return self.start_local_export(jid,*pairs[0],dict(resolution=1080,max_mib=workflow.CAP,consent=True,auto_save=True),batch=pairs,resume_queue=doc)
    def cancel_export(self):
        with self.lock:
            if not self.run or not self.run['running'] or self.run.get('kind')!='export' or not self.run.get('clip_id'):raise UserError('No active reviewed export.')
            if self.run.get('phase') not in ('rendering','verifying'):raise UserError('Cancellation is available during rendering or verification; source retrieval must finish safely.')
            self.export_cancel.set();return {'cancel_requested':True}
    def start_local_export(self,jid,page,cid,options=None,*,batch=None,resume_queue=None,groups=None):
        job=self.path(jid)
        with self.lock:
            if self.run and self.run['running']:raise UserError('Wait for the current job or export to finish.')
            folder,_,c=human.lookup(job,page,cid)
            review=human.state(folder,c)['review']
            if not review or review['status']!='approved':raise UserError('Approve this cut and caption first.')
            options=options or {}
            if not isinstance(options,dict):raise UserError('Invalid export options.')
            res=options.get('resolution',360);cap=options.get('max_mib',192)
            if type(res) is not int or res not in (360,720,1080):raise UserError('Invalid export resolution.')
            if res!=360:
                if options.get('consent') is not True:raise UserError('Confirm permission for the selected HD source interval.')
                if self.saved(jid)['settings'].get('local_sha256') is not None:raise UserError('Local-recording jobs require original HD media; no automatic remote substitution.')
                hd.approved(job,page,cid,res,cap)
            self.lines.clear();self.run=dict(job_id=jid,kind='export',running=True,pause_requested=False,exit_code=None,started=int(time.time()),requests=0,total=0,seconds=0,model='',page=page,clip_id=cid,resolution=res,phase='starting',progress={})
            groups=groups or {jid:batch or [(page,cid)]}
            pairs=[(source,pg,clip) for source,entries in groups.items() for pg,clip in entries]
            destination=delivery.folder(self.root) if options.get('auto_save') is True and res!=360 else None
            queues={}
            if batch:
                try:
                    for source,entries in groups.items():
                        queues[source]=resume_queue or bulk_recovery.new(self.path(source),entries,destination)
                except (ValueError,OSError):
                    self.run=None;raise
                self.run.update(bulk_jobs=list(groups),bulk_total=len(pairs),bulk_index=0,bulk_results=[])
            self.export_cancel=threading.Event()
            self.log('Rendering approved local review export · no downloads or AI requests.' if res==360 else 'Retrieving only the approved HD interval · no AI requests.')
            # Exports do not accept pause, but server close uses this marker.
            temp=tempfile.TemporaryDirectory(prefix='streamcut-local-export-');self.pause_path=Path(temp.name)/'pause'
            def report(row):
                with self.lock:
                    old=self.run.get('progress',{});self.run.update(phase=row['phase'],progress=row)
                    if old.get('phase')!=row['phase'] or row.get('percent',0)//10!=old.get('percent',0)//10 or row.get('received_bytes',0)//(8*1048576)!=old.get('received_bytes',0)//(8*1048576):
                        self.log(row['phase'].replace('_',' ').capitalize()+(' · replay playlists reused' if row.get('playlists_reused') else '')+(' · '+str(row['source_seconds'])+'s source preparation' if row.get('source_seconds') is not None else '')+(' · '+str(row['percent'])+'%' if 'percent' in row else '')+(' · '+str(round(row['received_bytes']/1048576,1))+' MiB received' if 'received_bytes' in row else '')+'\n')
            def work():
                code=1
                try:
                    with contextlib.ExitStack() as locks:
                        for source in groups:locks.enter_context(runner.locked(self.path(source)))
                        for index,(source,pg,clip) in enumerate(pairs,1):
                            job=self.path(source)
                            queue=queues.get(source)
                            if self.export_cancel.is_set():raise export_progress.Cancelled('Export cancelled')
                            with self.lock:
                                self.run.update(job_id=source,page=pg,clip_id=clip,phase='starting',progress={})
                                self.run.pop('output',None);self.run.pop('output_bytes',None);self.run.pop('error',None);self.run.pop('download_path',None);self.run.pop('delivery_warning',None)
                                if batch:self.run['bulk_index']=index;self.log(f'Export {index}/{len(pairs)} · {pg}/{clip}\n')
                            try:
                                if res==360:human.render_local(job,pg,clip,callback=report,cancel=self.export_cancel)
                                else:hd.render(job,pg,clip,res,cap,consent=True,callback=report,cancel=self.export_cancel)
                                if options.get('auto_save') is True and res!=360:
                                    report(dict(phase='saving'))
                                    found=hd.available(job,pg,clip,res,verify=True)
                                    if not found:raise ValueError('Verified export not found for automatic saving')
                                    file=workflow.save_copy(job,pg,clip,res,*found)
                                    downloaded,warning=self.deliver(file,found[1]['sha256'],destination)
                                    with self.lock:self.run.update(output=str(file.relative_to(job)),output_bytes=file.stat().st_size,download_path=downloaded,delivery_warning=warning)
                                    if warning:self.log(warning+'\n')
                                delivery_pending=bool(self.run.get('delivery_warning'))
                                if delivery_pending:
                                    report(dict(phase='delivery_pending'));self.log('Verified job copy retained; download delivery pending. Retry without rendering.\n')
                                else:
                                    report(dict(phase='complete',percent=100));self.log('Approved export verified and ready.\n')
                                if batch:
                                    with self.lock:self.run['bulk_results']=[*self.run['bulk_results'],dict(job_id=source,page=pg,clip_id=clip,status='complete' if not delivery_pending else 'delivery_pending',output=self.run.get('output'),download_path=self.run.get('download_path'),delivery_warning=self.run.get('delivery_warning'))]
                                    bulk_recovery.mark(job,queue,pg,clip,self.run['bulk_results'][-1])
                            except export_progress.Cancelled:raise
                            except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as exc:
                                if not batch:raise
                                detail=re.sub(r'https?://[^\s]+','[URL omitted]',str(exc)[:250] if isinstance(exc,ValueError) else type(exc).__name__)
                                with self.lock:
                                    self.run['error']=detail;self.run['bulk_results']=[*self.run['bulk_results'],dict(job_id=source,page=pg,clip_id=clip,status='failed',error=detail)]
                                bulk_recovery.mark(job,queue,pg,clip,self.run['bulk_results'][-1]);report(dict(phase='failed'));self.log('Selected clip export failed: '+detail+'\n')
                    if batch:
                        delivered=sum(x['status']=='complete' for x in self.run['bulk_results'])
                        self.log(f'Batch finished · {delivered}/{len(pairs)} saved to folder.\n');code=0 if delivered==len(pairs) else 1
                    else:code=1 if self.run.get('delivery_warning') else 0
                except export_progress.Cancelled:
                    report(dict(phase='cancelled'));self.log('Export cancelled. Saved approval and reusable source retained.\n')
                except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError,runner.Pause) as exc:
                    detail=str(exc)[:300] if isinstance(exc,ValueError) else type(exc).__name__
                    detail=re.sub(r'https?://[^\s]+','[URL omitted]',detail)
                    with self.lock:self.run['error']=detail
                    report(dict(phase='failed'));self.log('Export stopped: '+detail)
                finally:
                    with self.lock:
                        self.run.update(running=False,exit_code=code,ended=int(time.time()));temp.cleanup()
                        if code!=0:
                            rows=self.queued_exports()
                            for item in rows:
                                if item['status']=='queued':item['status']='paused'
                            if rows:self.save_export_queue(rows)
                    # Release the job lock before starting the next approved clip.
                    self.drain_export_queue()
            self.worker=threading.Thread(target=work,name='streamcut-local-export',daemon=False);self.worker.start();return dict(self.run)
    def exports(self,job,page,filename):
        out=[];root=job/page/'production'/filename[:-4]
        for p in sorted(root.glob('*/*/export.json')):
            res,variant=p.parent.parent.name,p.parent.name
            if res not in ('720','1080') or not EXPORT_VARIANT.fullmatch(variant) or not p.resolve().is_relative_to(job):continue
            data=small_json(p,{}) or {};file=p.parent/'video.mp4';ident=data.get('identity',{})
            if data.get('variant')!=variant or ident.get('clip_id')!=filename[:-4] or ident.get('video_id')!=job.name[:11] or ident.get('resolution')!=int(res) or not file.resolve().is_relative_to(job) or not file.is_file() or data.get('bytes')!=file.stat().st_size:continue
            out.append(dict(resolution=int(res),variant=variant,media=data.get('media',{}),tracking=data.get('tracking'),overlay=data.get('overlay'),subtitles=data.get('subtitles'),trim_ms=data.get('trim_ms'),url=f'/export/{job.name}/{page}/{filename[:-4]}/{res}/{variant}/video.mp4'))
        return out
    def _execute(self,args,temp):
        code=-1;proc=None
        try:
            proc=subprocess.Popen(args,cwd=self.root,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=dict(os.environ,PYTHONUTF8='1',PYTHONUNBUFFERED='1'),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:proc.stdin.write('YES\n');proc.stdin.close()
            except (BrokenPipeError,OSError):pass
            with proc.stdout:
                for line in proc.stdout:self.log(line)
            code=proc.wait()
        except Exception as exc:
            self.log('Launcher stopped: '+type(exc).__name__+'\n')
            if proc is not None:
                self.pause_path.touch();code=proc.wait()
        finally:
            with self.lock:
                self.run.update(running=False,exit_code=code,ended=int(time.time()));self.log('Run ended. Saved progress is retained.\n');temp.cleanup();self.last_empty_cleanup=None
    def pause(self):
        with self.lock:
            if not self.run or not self.run['running']:raise UserError('No active job.')
            if self.run.get('kind') in ('export','caption'):raise UserError('An individual export must finish its current bounded operation.')
            self.pause_path.touch();self.run['pause_requested']=True
            return dict(self.run)
    def close(self):
        # A closed browser tab does not stop the backend. On server exit, request a safe pause.
        with self.lock:
            self.closing=True
            if self.run and self.run['running'] and self.run.get('kind')!='caption':self.pause_path.touch()
            worker=self.worker
        if worker and worker.is_alive():worker.join()
        hd.close_retrieval_worker()
        self.regeneration_done.wait()
        if self.auth_thread and self.auth_thread.is_alive():self.auth_thread.join()
    def saved(self,jid,*,details=True,after=None):
        p=self.path(jid)
        if not p.is_dir():raise UserError('Saved job not found.')
        read=small_json if details else polled_json
        summary=read(p/'status.json',{}) or {};settings=read(p/'settings.json',{}) or {}
        index=read(p/'discovery/review/queue_index.json',[]) or []
        if not isinstance(summary,dict) or not isinstance(settings,dict):raise UserError('Saved job metadata is invalid.')
        # These counts describe saved files, not validated new model decisions; final status is from runner.
        responses=sum(1 for f in (p/'discovery/responses').glob('*.json') if f.is_file())
        request_files=[f for f in (p/'requests').glob('*.json') if re.fullmatch(r'[0-9]{6}\.json',f.name) and f.is_file()]
        attempts=len(request_files)
        manifests=[]
        if details:
            posts=posted.history(self.root,jid[:11])
            self.post_trends.kick();post_ranks,post_source=self.post_trends.snapshot()
        for mf in sorted(p.glob('page_*/previews/manifest.json')):
            pg=mf.parent.parent.name
            if not PAGE.fullmatch(pg) or not mf.resolve().is_relative_to(p):continue
            m=read(mf,{}) or {}
            if not isinstance(m,dict) or m.get('video_id')!=jid[:11] or not isinstance(m.get('clips',[]),list):continue
            for c in m.get('clips',[]):
                if not isinstance(c,dict):continue
                if rejection.rejected(mf.parent.parent,c) or human.deleted(mf.parent.parent,c):continue
                filename=c.get('file','')
                if not isinstance(filename,str) or not CLIP.fullmatch(filename):continue
                file=(mf.parent/filename).resolve()
                if not file.is_relative_to(p) or not file.is_file():continue
                row=dict(page=pg,file=filename,title=c.get('title',c.get('clip_id')),start=c['start'],end=c['end'],captions=c.get('captions',[]),media=c.get('media',{}),url=f'/media/{jid}/{pg}/{filename}',exports=self.exports(p,pg,filename) if details else [],framing=c.get('framing'),subtitle_tracks=subtitles.available(mf,filename[:-4]) if details else [])
                if details:row.update(post_tags=tiktok_post.post_tags(c,post_ranks),post_tag_source=post_source,post_description=tiktok_post.clean_description(c.get('post_description')))
                if details and human.SHA.fullmatch(c.get('sha256','')):
                    row.update(human.state(mf.parent.parent,c))
                    saved=row['review'] or human.identity(c)
                    row['posted']=posted.match(posts,'/'.join((jid,pg,c['clip_id'])),saved['start_ms'],saved['end_ms'])
                    row['reaction']=reaction.suggestion(c)
                    row['edit_plan']=looks.route(c)
                    try:row['regenerated_captions']=regen.load(mf.parent.parent,c)
                    except (OSError,ValueError,KeyError,TypeError):row['regenerated_captions']=[]
                    row['internal_skips']=c.get('internal_skips',[]);row['editorial_version']=c.get('editorial_version');row['feedback']=feedback.load(mf.parent.parent,c);row['boundary_audit']=human.audit(mf.parent.parent,c);row['review_enabled']=True
                    if row['context']:row['context']['url']=f'/context/{jid}/{pg}/{filename}'
                    if row['local_export']:row['local_export']['url']=f'/review-export/{jid}/{pg}/{filename}'
                    row['approved_hd']=[]
                    # Probe exports only after an approval and when the HD cache exists.
                    if row['review'] and row['review']['status']=='approved' and (mf.parent.parent/'review_hd'/filename[:-4]).is_dir():
                        for res in (720,1080):
                            result=hd.available(p,pg,filename[:-4],res,verify=False)
                            if result:row['approved_hd'].append(dict(resolution=res,sha256=result[1]['sha256'],url=f'/approved-hd/{jid}/{pg}/{filename}/{res}'))
                manifests.append(row)
        try:
            queue=bulk_recovery.load(p);unfinished=sum(x['status']!='complete' for x in queue['items']) if queue else 0
        except (ValueError,OSError,KeyError,TypeError):unfinished=0
        result=dict(auto_config=(p/runner.autoconfig.NAME).is_file(),unfinished_exports=unfinished,id=jid,status=summary.get('status','saved'),reason=summary.get('reason',''),settings=settings,summary=summary,saved_batches=responses,total_batches=len(index) if isinstance(index,list) else 0,attempts=attempts,clips=manifests)
        if not details:result['usage']=journal_usage(p,request_files,after=after) if (p/'requests').is_dir() else summary.get('requests',{})
        return result
    def empty_jobs(self):
        with self.lock:
            if self.auth_action or (self.run and self.run['running']) or self.upload_lock.locked():raise UserError('Wait until StreamCut is idle.')
            if self.jobs.exists() and (self.jobs.is_symlink() or cleanup.linked(self.jobs)):raise UserError('Unexpected linked jobs folder.')
            rows=[]
            queued={r['job_id'] for r in self.queued_exports() if r['status'] in ('queued','paused')}
            for job in self.jobs.glob('*'):
                if job.name in queued:continue
                plan=cleanup.inspect(job)
                if plan:rows.append({'id':plan['id'],'bytes':plan['bytes']})
            return {'jobs':rows,'bytes':sum(x['bytes'] for x in rows)}
    def clean_empty_jobs(self,data):
        ids=data.get('ids') if isinstance(data,dict) else None
        if not isinstance(ids,list) or not ids or len(ids)>500 or not all(isinstance(x,str) and JOB_ID.fullmatch(x) for x in ids) or len(set(ids))!=len(ids) or data.get('consent') is not True:raise UserError('Confirm the exact empty jobs to remove.')
        with self.lock:
            if self.auth_action or (self.run and self.run['running']) or self.upload_lock.locked():raise UserError('Wait until StreamCut is idle.')
            if self.jobs.exists() and cleanup.linked(self.jobs):raise UserError('Unexpected linked jobs folder.')
            removed=[];skipped=[];isolated=[];freed=0
            for jid in ids:
                if any(r['job_id']==jid and r['status'] in ('queued','paused') for r in self.queued_exports()):skipped.append(jid);continue
                job=self.jobs/jid
                try:
                    if not job.is_dir() or cleanup.linked(job):skipped.append(jid);continue
                    with runner.locked(job):plan=cleanup.inspect(job)
                    # Windows cannot rename a directory with its lock file open. Server lock
                    # prevents new UI work; rename fails if another Windows process holds it.
                    if not plan:skipped.append(jid);continue
                    if cleanup.archive_and_remove(job,plan,self.root/'Job_Feedback',self.root/'Job_Cleanup'):
                        removed.append(jid);freed+=plan['bytes']
                    else:isolated.append(jid)
                except (OSError,ValueError,runner.Pause):skipped.append(jid)
            if self.run and self.run.get('job_id') in removed+isolated:self.run=None
            return dict(removed=removed,skipped=skipped,isolated=isolated,freed_bytes=freed)
    def auto_clean_empty_jobs(self):
        """Sweep on first idle state refresh and after rejection/run completion."""
        with self.lock:
            if self.auth_action or (self.run and self.run['running']) or self.upload_lock.locked():return
            now=time.monotonic()
            if self.last_empty_cleanup is not None and now-self.last_empty_cleanup<30:return
            self.last_empty_cleanup=now
            try:
                # Retry physical deletion independently of whole-job eligibility.
                for job in self.jobs.glob('*'):
                    if not JOB_ID.fullmatch(job.name) or not job.is_dir() or cleanup.linked(job):continue
                    try:
                        with runner.locked(job):
                            rejection.retry_rejected_previews(job);deletion.retry(job)
                    except (OSError,ValueError,runner.Pause):continue
                plan=self.empty_jobs()
                ids=[row['id'] for row in plan['jobs']]
                for start in range(0,len(ids),500):
                    result=self.clean_empty_jobs({'ids':ids[start:start+500],'consent':True})
                    for jid in result['removed']:self.log('Automatically removed empty completed replay '+jid+'; feedback retained.\n')
                    for jid in result['isolated']:self.log('Empty replay '+jid+' isolated in Job_Cleanup; some files are locked.\n')
                    if result['removed']:self.log(f"Automatic cleanup reclaimed {result['freed_bytes']/1048576:.1f} MiB.\n")
            except (UserError,OSError,ValueError):self.log('Automatic empty-job cleanup skipped; saved files protected.\n')
    def storage_status(self):
        return storage.inventory(self.jobs,self.imports,self.root)
    def evict_cache(self,jid,data):
        if not isinstance(data,dict) or data.get('consent') is not True:raise UserError('Confirm that you want to clear finished HD source caches.')
        with self.lock:
            if self.auth_action or (self.run and self.run['running']) or self.upload_lock.locked():raise UserError('Wait until the app is idle.')
            job=self.path(jid)
            if not job.is_dir():raise UserError('Saved job not found.')
            try:
                with runner.locked(job):return storage.evict(job)
            except runner.Pause:raise UserError('Job is already running.') from None
    def snapshot(self,after=0):
        self.drain_export_queue()
        self.auto_check()
        self.auto_clean_empty_jobs()
        with self.lock:
            active=dict(self.run) if self.run else None;logs=[x for x in self.lines if x['id']>after];cursor=self.serial
        jobs=[]
        for p in self.jobs.glob('*'):
            if not p.is_dir() or not JOB_ID.fullmatch(p.name):continue
            try:
                current=active and active['job_id']==p.name
                after=active.get('start_attempts') if current else None
                d=self.saved(p.name,details=False,after=after)
                config=polled_json(p/runner.autoconfig.NAME,{}) if d['auto_config'] else {}
                limit=config.get('total') if isinstance(config,dict) else None
                if not runner.valid_int(limit,1,500):limit=None
                if current and active.get('auto_config'):active['total']=limit
                if limit:d['usage']['automatic_cap']=limit
                jobs.append({k:d[k] for k in ('id','status','reason','saved_batches','total_batches','attempts','settings','auto_config')}|{'usage':d['usage'],'clips':len(d['clips']),'updated':int(p.stat().st_mtime),'adaptive_seconds':d['summary'].get('adaptive_seconds',0),'adaptive_complete':d['summary'].get('adaptive_complete',False),'deferred_events':d['summary'].get('deferred_events',0),'adaptive_over_budget':d['summary'].get('adaptive_over_budget',0),'initial_screened':d['summary'].get('initial_screened'), 'initial_over_budget':d['summary'].get('initial_over_budget')})
            except (OSError,ValueError,KeyError,TypeError):continue
        jobs.sort(key=lambda x:x['updated'],reverse=True)
        return dict(active=active,logs=logs,cursor=cursor,jobs=jobs,account=self.account_status(),tracking_available=importlib.util.find_spec('cv2') is not None,hd_authorized=workflow.authorized(self.root),export_queue=self.queue_snapshot())


def create_app(controller,host,token):
    app=FastAPI(title='StreamCut local',docs_url=None,redoc_url=None,openapi_url=None)
    origin='http://'+host
    @app.middleware('http')
    async def local_only(req:Request,call_next):
        if req.headers.get('host')!=host or req.headers.get('sec-fetch-site')=='cross-site':return JSONResponse({'detail':'Local access only.'},403)
        if req.method not in ('GET','HEAD') and (req.headers.get('origin')!=origin or not hmac.compare_digest(req.headers.get('x-streamcut-token',''),token)):
            return JSONResponse({'detail':'Invalid local session.'},403)
        if req.url.path.startswith('/api/') and not hmac.compare_digest(req.headers.get('x-streamcut-token',''),token):return JSONResponse({'detail':'Invalid local session.'},403)
        if req.method=='POST' and req.url.path!='/api/import':
            length=req.headers.get('content-length','')
            limit=128*1024 if req.url.path.endswith('/bulk-export') else MAX_JSON
            if not length.isdigit() or int(length)>limit:return JSONResponse({'detail':'Request too large.'},413)
        response=await call_next(req)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Cross-Origin-Resource-Policy':'same-origin','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})
        return response
    @app.exception_handler(UserError)
    async def user_error(req,exc):return JSONResponse({'detail':str(exc)},400)
    @app.get('/')
    def index():return HTMLResponse((ROOT/'web/index.html').read_text('utf-8').replace('__TOKEN__',token))
    @app.get('/assets/{name}')
    def asset(name:str):
        if name not in ('app.js','editing.js','style.css'):raise HTTPException(404)
        return FileResponse(ROOT/'web'/name,media_type='application/javascript' if name.endswith('.js') else 'text/css')
    @app.get('/api/editing-styles')
    def editing_styles():
        with controller.lock:
            return looks.library(controller.root)

    @app.post('/api/editing-styles')
    def update_styles(data:dict):
        with controller.lock:
            try:
                return looks.update_preferences(controller.root,data,runner.write)
            except (OSError,TypeError,ValueError) as exc:
                detail=str(exc) if type(exc) is ValueError else 'Could not save local style preferences.'
                raise UserError(detail) from None

    @app.get('/api/state')
    def state(after:int=0):return controller.snapshot(max(0,after))
    @app.get('/api/downloads')
    def downloads():return controller.export_library()
    @app.post('/api/downloads/{action}')
    def download_action(action:str,data:dict):
        try:return controller.delivery_action(action,data)
        except ValueError as exc:raise UserError(str(exc)) from None
        except (OSError,TypeError,KeyError):raise UserError('Could not access the download folder. Check its path, permissions and available disk space.') from None
    @app.get('/api/empty-jobs')
    def empty_jobs():return controller.empty_jobs()
    @app.post('/api/empty-jobs')
    def clean_empty_jobs(data:dict):return controller.clean_empty_jobs(data)
    @app.get('/api/storage')
    def storage_status():return controller.storage_status()
    @app.post('/api/jobs/{jid}/evict-hd')
    async def evict_hd(jid:str,req:Request):
        try:return controller.evict_cache(jid,await req.json())
        except UserError:raise
        except (ValueError,OSError,TypeError):raise UserError('Cache cleanup stopped. Check local files.') from None
    @app.post('/api/account/{action}')
    def account(action:str):
        if action not in ('connect','check','disconnect'):raise HTTPException(404)
        return controller.account_action(action)
    @app.get('/api/publications')
    def publications():
        with controller.lock:return posted.summary(controller.root)
    @app.post('/api/publications/forget')
    def forget_publication(data:dict):
        with controller.lock:
            try:posted.forget(controller.root,data.get('video'),data.get('key'))
            except (ValueError,TypeError,OSError):raise UserError('Could not remove this local record.') from None
            return dict(ok=True)
    @app.get('/api/jobs/{jid}')
    def job(jid:str):return controller.saved(jid)
    @app.post('/api/start')
    async def start(req:Request):
        try:data=await req.json();return controller.start(data)
        except UserError:raise
        except (ValueError,KeyError,OSError,zipfile.BadZipFile,TypeError):raise UserError('Invalid source or job settings. Check the replay ZIP or URL.') from None
    @app.post('/api/jobs/{jid}/export')
    async def start_export(jid:str,req:Request):
        try:return controller.start_export(jid,await req.json())
        except UserError:raise
        except (ValueError,KeyError,OSError,TypeError):raise UserError('Invalid export request.') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/context')
    def prepare_context(jid:str,page:str,cid:str):
        try:
            result=controller.review_action(jid,page,cid,'context');return dict(result,url=f'/context/{jid}/{page}/{cid}.mp4')
        except UserError:raise
        except (ValueError,KeyError,OSError,TypeError,zipfile.BadZipFile,subprocess.SubprocessError):raise UserError('Could not verify retained footage. Original previews remain unchanged.') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/save')
    def save_review(jid:str,page:str,cid:str,data:dict):
        try:return controller.review_action(jid,page,cid,'save',data)
        except UserError:raise
        except ValueError as exc:raise UserError(str(exc)) from None
        except (KeyError,OSError,TypeError):raise UserError('Could not save review; check the clip and retained footage.') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/posted')
    def mark_posted(jid:str,page:str,cid:str,data:dict):
        with controller.lock:
            job=controller.path(jid)
            try:
                posted.mark(controller.root,job,page,cid,data.get('posted'))
                return dict(ok=True)
            except (ValueError,OSError,KeyError,TypeError) as exc:raise UserError(str(exc)[:180]) from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/delete')
    def delete_clip(jid:str,page:str,cid:str,data:dict):
        if data.get('delete') is not True:raise UserError('Explicit deletion required.')
        try:return controller.delete_clip(jid,page,cid)
        except UserError:raise
        except (ValueError,OSError,KeyError,TypeError) as exc:raise UserError('Could not delete clip: '+str(exc)[:220]) from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/caption-preview')
    def caption_preview(jid:str,page:str,cid:str,data:dict):
        try:return human.preview_caption(controller.path(jid),page,cid,data)
        except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError):raise UserError('Could not render caption preview. Check available footage and caption length.') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/presentation-preview')
    def presentation_preview(jid:str,page:str,cid:str,data:dict):
        try:return human.presentation_preview(controller.path(jid),page,cid,data)
        except ValueError as exc:raise UserError(str(exc)) from None
        except (OSError,KeyError,TypeError,subprocess.SubprocessError):raise UserError('Could not prepare V3 preview') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/feedback')
    def save_feedback(jid:str,page:str,cid:str,data:dict):
        try:return controller.review_action(jid,page,cid,'feedback',data)
        except ValueError as exc:raise UserError(str(exc)) from None
        except (OSError,KeyError,TypeError):raise UserError('Could not save clip feedback') from None
    @app.get('/api/jobs/{jid}/feedback')
    def feedback_bundle(jid:str):
        return feedback.bundle(controller.path(jid))
    @app.post('/api/export-preference')
    def export_preference(data:dict):
        try:return {'hd_authorized':workflow.set_authorized(controller.root,data.get('enabled'))}
        except (ValueError,OSError,TypeError):raise UserError('Invalid export preference') from None
    @app.post('/api/export-queue')
    def export_queue(data:dict):return controller.manage_export_queue(data)
    @app.post('/api/export-cancel')
    def cancel_export():return controller.cancel_export()
    @app.post('/api/jobs/{jid}/resume-bulk')
    def resume_bulk(jid:str):
        try:return controller.resume_bulk(jid)
        except (ValueError,OSError,KeyError,TypeError,runner.Pause) as exc:raise UserError(str(exc)[:300] if isinstance(exc,ValueError) else 'Could not resume export queue.') from None
    @app.post('/api/jobs/{jid}/bulk-export')
    def bulk_export(jid:str,data:dict):
        try:return controller.bulk_export(jid,data)
        except (ValueError,OSError,KeyError,TypeError,runner.Pause) as exc:raise UserError(str(exc)[:300] if isinstance(exc,ValueError) else 'Could not start selected exports.') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/regenerate-captions')
    def regenerate_captions(jid:str,page:str,cid:str,data:dict):
        return controller.regenerate_captions(jid,page,cid,data)
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/approve-export')
    def approve_export(jid:str,page:str,cid:str,data:dict):
        try:return controller.approve_export(jid,page,cid,data)
        except (ValueError,OSError,KeyError,TypeError) as exc:raise UserError(str(exc)[:300] if isinstance(exc,ValueError) else 'Could not approve export.') from None
    @app.post('/api/jobs/{jid}/review/{page}/{cid}/export')
    def start_local_export(jid:str,page:str,cid:str,data:dict):
        try:return controller.start_local_export(jid,page,cid,data)
        except UserError:raise
        except (ValueError,KeyError,OSError,TypeError):raise UserError('Invalid local review export.') from None
    @app.get('/context/{jid}/{page}/{filename}')
    @app.head('/context/{jid}/{page}/{filename}')
    def context_media(jid:str,page:str,filename:str):
        if not CLIP.fullmatch(filename):raise HTTPException(404)
        try:
            folder,_,c=human.lookup(controller.path(jid),page,filename[:-4]);cached=human.cached(folder,c,verify=True)
            if cached is None:raise ValueError('No context')
            return FileResponse(cached[0],media_type='video/mp4')
        except (UserError,ValueError,KeyError,OSError,TypeError):raise HTTPException(404,'Verified context unavailable') from None
    @app.get('/review-export/{jid}/{page}/{filename}')
    @app.head('/review-export/{jid}/{page}/{filename}')
    def review_export(jid:str,page:str,filename:str):
        if not CLIP.fullmatch(filename):raise HTTPException(404)
        try:
            folder,_,c=human.lookup(controller.path(jid),page,filename[:-4]);state=human.state(folder,c)
            if not state['local_export']:raise ValueError('No export')
            root,_=human.rendered_path(folder,c,state['review']);path=human.inside(root/'video.mp4',folder)
            if human.batch.sha(path)!=state['local_export']['sha256']:raise ValueError('Changed export')
            return FileResponse(path,media_type='video/mp4')
        except (UserError,ValueError,KeyError,OSError,TypeError):raise HTTPException(404,'Verified reviewed export unavailable') from None
    @app.get('/approved-hd/{jid}/{page}/{filename}/{res}')
    @app.head('/approved-hd/{jid}/{page}/{filename}/{res}')
    def approved_hd(jid:str,page:str,filename:str,res:int):
        if not CLIP.fullmatch(filename) or res not in (720,1080):raise HTTPException(404)
        try:
            result=hd.available(controller.path(jid),page,filename[:-4],res)
            if not result or human.batch.sha(result[0])!=result[1]['sha256']:raise ValueError('No verified export')
            return FileResponse(result[0],media_type='video/mp4')
        except (UserError,ValueError,KeyError,OSError,TypeError):raise HTTPException(404,'Approved HD export unavailable') from None
    @app.get('/export/{jid}/{page}/{clip}/{res}/{variant}/video.mp4')
    @app.head('/export/{jid}/{page}/{clip}/{res}/{variant}/video.mp4')
    def export_media(jid:str,page:str,clip:str,res:str,variant:str):
        if not PAGE.fullmatch(page) or not CLIP.fullmatch(clip+'.mp4') or res not in ('720','1080') or not EXPORT_VARIANT.fullmatch(variant):raise HTTPException(404)
        d=controller.saved(jid)
        if not any(c['page']==page and c['file']==clip+'.mp4' and any(e['resolution']==int(res) and e['variant']==variant for e in c['exports']) for c in d['clips']):raise HTTPException(404)
        job=controller.path(jid);file=(job/page/'production'/clip/res/variant/'video.mp4').resolve()
        if not file.is_relative_to(job) or not file.is_file():raise HTTPException(404)
        return FileResponse(file,media_type='video/mp4')
    @app.post('/api/pause')
    def pause():return controller.pause()
    @app.post('/api/shutdown')
    def shutdown():
        with controller.lock:
            if controller.run and controller.run['running']:raise UserError('Pause and wait for the current step before stopping StreamCut.')
            if controller.auth_action:raise UserError('Wait for the account operation to finish.')
            if controller.upload_lock.locked():raise UserError('Wait for the replay ZIP import to finish.')
            if controller.shutdown:controller.shutdown()
        return {'stopping':True}
    @app.post('/api/import')
    async def import_zip(req:Request):
        if req.headers.get('content-type')!='application/zip':raise UserError('Choose a replay ZIP.')
        length=req.headers.get('content-length','')
        if not length.isdigit() or not 0<int(length)<=MAX_UPLOAD:raise HTTPException(413,'ZIP exceeds 128 MiB; paste its absolute path instead.')
        if not controller.upload_lock.acquire(blocking=False):raise UserError('An import is already in progress.')
        temp=None
        try:
            controller.imports.mkdir(parents=True,exist_ok=True);fd,name=tempfile.mkstemp(dir=controller.imports,suffix='.part');temp=Path(name);size=0;h=hashlib.sha256()
            with os.fdopen(fd,'wb') as f:
                async for chunk in req.stream():
                    size+=len(chunk)
                    if size>MAX_UPLOAD or size>int(length):raise HTTPException(413,'ZIP too large.')
                    h.update(chunk);f.write(chunk)
            if size!=int(length):raise UserError('Incomplete ZIP import.')
            try:info=runner.archive_info(temp)
            except (ValueError,KeyError,OSError,zipfile.BadZipFile,TypeError):raise UserError('Not a combined StreamCut replay ZIP.') from None
            digest=h.hexdigest();dest=controller.imports/(digest+'.zip')
            if not dest.exists():os.replace(temp,dest)
            return {'source':'upload:'+digest,'video_id':info['video_id'],'size':size}
        finally:
            if temp:temp.unlink(missing_ok=True)
            controller.upload_lock.release()
    @app.get('/review-subtitles/{jid}/{page}/{cid}/srt')
    def review_subtitles(jid:str,page:str,cid:str):
        try:
            folder,_,c=human.lookup(controller.path(jid),page,cid,verify=True)
            saved=human.state(folder,c)['review']
            if not saved or saved['status']=='rejected':raise ValueError('No saved review')
            data=human.subtitle_data(folder,c,saved)
            if not data:raise ValueError('Subtitles disabled')
            return Response(subtitles.sidecar(data,'srt'),media_type='text/plain',headers={'Content-Disposition':f'attachment; filename="{cid}_review.srt"'})
        except (UserError,ValueError,KeyError,OSError,TypeError):raise HTTPException(404,'Timed subtitles unavailable for saved cut') from None
    @app.get('/subtitles/{jid}/{page}/{clip}/{kind}')
    def subtitle_media(jid:str,page:str,clip:str,kind:str,track:str='primary',offset_ms:int=0):
        if not PAGE.fullmatch(page) or not CLIP.fullmatch(clip+'.mp4') or kind not in ('vtt','srt') or track not in subtitles.TRACKS:raise HTTPException(404)
        d=controller.saved(jid)
        if not any(c['page']==page and c['file']==clip+'.mp4' for c in d['clips']):raise HTTPException(404)
        try:
            manifest=controller.path(jid)/page/'previews/manifest.json'
            if not manifest.resolve().is_relative_to(controller.path(jid)):raise ValueError('Invalid path')
            data=subtitles.load(manifest,clip,track,offset_ms)
            return Response(subtitles.sidecar(data,kind),media_type='text/vtt' if kind=='vtt' else 'text/plain',headers={'Content-Disposition':f'attachment; filename="{clip}.srt"'} if kind=='srt' else None)
        except (ValueError,KeyError,OSError,TypeError):raise HTTPException(404,'Timed subtitles unavailable') from None
    @app.get('/media/{jid}/{page}/{filename}')
    @app.head('/media/{jid}/{page}/{filename}')
    def media(jid:str,page:str,filename:str):
        if not PAGE.fullmatch(page) or not CLIP.fullmatch(filename):raise HTTPException(404)
        d=controller.saved(jid)
        if not any(c['page']==page and c['file']==filename for c in d['clips']):raise HTTPException(404)
        path=(controller.path(jid)/page/'previews'/filename).resolve()
        if not path.is_relative_to(controller.path(jid)) or not path.is_file():raise HTTPException(404)
        return FileResponse(path,media_type='video/mp4')
    return app


def run_local_server(server,sock,platform=None):
    """Windows loopback HTTP uses sockets only; jobs run via synchronous subprocesses.
    Avoid the Proactor transport shutdown race (WinError 10054). Do not
    suppress errors or alter the global event-loop policy.
    """
    if (sys.platform if platform is None else platform)=='win32':
        import asyncio
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as loop:
            loop.run(server.serve(sockets=[sock]))
    else:server.run(sockets=[sock])

def main():
    import uvicorn
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--no-browser',action='store_true');parser.add_argument('--port',type=int,default=0);a=parser.parse_args()
    controller=Controller()
    with runner.locked(ROOT/'Web_Runtime'):
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.bind(('127.0.0.1',a.port));sock.listen(128);host=f'127.0.0.1:{sock.getsockname()[1]}'
            # Runtime lock held; acquire each job lock before touching stale temps.
            if controller.jobs.is_dir():
                for job in controller.jobs.iterdir():
                    if not JOB_ID.fullmatch(job.name) or not storage.safe_dir(job,controller.jobs):continue
                    try:
                        with runner.locked(job):
                            removed=release_safety.cleanup_job(job)
                            if removed:controller.log(f'Cleaned {len(removed)} abandoned temporary files in {job.name}.')
                    except (runner.Pause,OSError):continue
            controller.auto_check(initial=True)
            controller.post_trends.enabled=True;controller.post_trends.kick()
            app=create_app(controller,host,secrets.token_urlsafe(32));config=uvicorn.Config(app,host='127.0.0.1',port=sock.getsockname()[1],access_log=False,log_level='warning',proxy_headers=False,workers=1);server=uvicorn.Server(config);controller.shutdown=lambda:setattr(server,'should_exit',True)
            print('StreamCut local web app: http://'+host,flush=True);print('Keep this window open. Browser tabs can be closed; stop from the dashboard when idle.',flush=True)
            def launch():
                for _ in range(100):
                    if server.started:open_browser('http://'+host);return
                    time.sleep(.1)
            if not a.no_browser:threading.Thread(target=launch,daemon=True).start()
            try:run_local_server(server,sock)
            finally:controller.close()

if __name__=='__main__':main()
