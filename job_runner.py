"""V6.1 local URL-to-preview runner. Authorized sources only; no paid fallback."""
from __future__ import annotations
import argparse, contextlib, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
import pipeline as p
import replay_recovery_v91 as recovery
from Collector_V4 import review_session_v91 as review_session
import discovery_v69 as discovery
import candidate_rank as rank
import adaptive_planner as adaptive
import initial_planner as initial
import adaptive_rounds as rounds
import editorial_batch_v78 as grouped_edit
import cloud_editor as cloud
import account_store
import edit_job as edit
import reviewed_batch as render
import youtube_source as yt
import analysis_config_v85 as autoconfig
ROOT=Path(__file__).resolve().parent
class Pause(Exception):pass
class EditorialRejected(ValueError):
    def __init__(self,message,reason=None):
        super().__init__(message);self.reason=reason

# Only response-schema errors may receive a bounded repair. Never retry an
# access error, provider error, cap, user pause, or identity/checkpoint conflict.
REPAIRABLE_DISCOVERY=frozenset({'Invalid JSON','invalid block decision','invalid decision','invalid event','incomplete response; missing blocks are not reviewed','event outside reviewed scope','missing event rationale','invalid priority','missing evidence','invalid evidence reference','evidence outside block','evidence unrelated in time'})

def discovery_repair_allowed(exc,budget,consecutive):
    return (exc.reason in REPAIRABLE_DISCOVERY and consecutive==0 and budget.discovery_repairs<3 and budget.remaining>0 and not budget.recoverable and not budget.paused)


# Only fixed validation messages enter logs. Never expose arbitrary response text.
EDITORIAL_ERRORS=frozenset({
    'wrong response identity','invalid decision','invalid block decision','invalid event',
    'event outside reviewed scope','missing event rationale','invalid priority','missing evidence',
    'invalid evidence reference','evidence outside block','evidence unrelated in time',
    'incomplete response; missing blocks are not reviewed','batch scope mismatch','evidence identity mismatch',
    'Edit response identity mismatch','Missing decisions','Invalid edit decision','Invalid edit bounds',
    'Missing editorial anchor','Invalid frame references','Caption pool mismatch','Incomplete edit decisions',
    'Model did not return valid JSON; no output committed. No retry.','Invalid JSON. No retry or saved decision.','Saved identity differs','Invalid ranking JSON','Incomplete or invalid candidate ranking','Edit outside candidate interval','invalid caption review identity','event anchor required','brainstorm 20–30 options','invalid caption text','select exactly five options','invalid selected index','editorial reason required','duplicate selected captions','do not imply user approval','Invalid adaptive screening JSON','Invalid adaptive screening decisions','Invalid adaptive candidate bounds','Incomplete adaptive screening decisions','Saved adaptive screening differs','Invalid initial assessment JSON','Saved initial assessment differs','Invalid grouped editorial JSON','Invalid grouped editorial envelope','Invalid grouped editorial section','Invalid grouped editorial section identity','Incomplete grouped editorial response','Saved grouped editorial response differs','Copied benchmark headline'
})
def editorial_error(exc):
    if isinstance(exc,json.JSONDecodeError):return 'Invalid JSON'
    return str(exc) if str(exc) in EDITORIAL_ERRORS else type(exc).__name__


def emit(s):print(s,flush=True)

def permission_detail(exc):
    path=getattr(exc,'filename2',None) or getattr(exc,'filename',None)
    name=Path(os.fsdecode(path)).name if path else 'unknown file'
    name=re.sub(r'[^A-Za-z0-9_. -]','?',name)[:120]
    code=getattr(exc,'winerror',None)
    return f'PermissionError: {name}'+(f' (Windows error {code})' if type(code) is int else '')+'; local file access denied. Saved checkpoints retained where available.'

write=cloud.atomic_json
read=p.load
def fingerprint(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()
def valid_int(v,a,b):return type(v) is int and a<=v<=b

@contextlib.contextmanager
def locked(root):
    root.mkdir(parents=True,exist_ok=True)
    with (root/'.job.lock').open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise Pause('Job already running.') from None
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)

@contextlib.contextmanager
def cloud_session(saved=False):
    # Serialize local OAuth/refresh/revocation across jobs and the benchmark.
    with locked(p.STATE_DIR):
        if saved:
            store=account_store.Store(p.STATE_DIR);session=None
            try:
                session=store.load();models=store.verify(session)
                # Reuse this verified model listing for model selection below.
                session.models=lambda:models
                yield session
            except cloud.CloudError as exc:
                store.failed(session,exc);raise
            finally:
                if session:session.clear()
        else:
            session=cloud.sign_in(p.STATE_DIR)
            try:yield session
            finally:
                if not cloud.end_session(session):emit('Session cleared; remote revocation not confirmed. Manage login connections in ChatGPT settings.')


class RequestBudget:
    """Persist attempts before dispatch. A request count is not a usage estimate."""
    def __init__(self,root,limit,total_limit,request=None,stop_path=None,token_limit=0):
        if not valid_int(token_limit,0,10000000):raise ValueError('Invalid token pause')
        self.stage='other'
        self.token_limit=token_limit
        if not valid_int(limit,1,100) or not valid_int(total_limit,1,500):raise ValueError('Invalid request cap')
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.limit=limit;self.total_limit=total_limit;self.stop_path=Path(stop_path) if stop_path else None;self.used=0;self.discovery_repairs=0;self.request=request or cloud.respond;self.entries=[]
        for f in sorted(self.root.glob('*.json')):
            r=read(f);i=len(self.entries)+1
            if f.name!=f'{i:06}.json' or r['attempt']!=i or r['status'] not in ('submitted','received','failed','interrupted'):raise ValueError('Invalid request journal')
            self.entries.append(r)
        # A response receipt is written before updating the attempt journal. If
        # Windows denied that final journal write, reconcile the exact attempt
        # and checksum from disk, without making another provider request.
        for f in sorted((self.root/'pending').glob('*.json')):
            r=read(f)
            if 'attempt' not in r:continue  # V6.9 and earlier receipts
            i=r.get('attempt');raw=r.get('raw');key=r.get('request_sha256');checksum=r.get('response_sha256');usage=r.get('usage',{})
            if not valid_int(i,1,len(self.entries)) or not isinstance(raw,str) or not isinstance(key,str) or f.name!=key+'.json' or hashlib.sha256(raw.encode()).hexdigest()!=checksum or not isinstance(usage,dict) or any(k not in ('input_tokens','output_tokens','total_tokens') or type(v) is not int or v<0 for k,v in usage.items()):raise ValueError('Pending response identity mismatch')
            row=self.entries[i-1]
            if row['request_sha256']!=key or row['status'] not in ('submitted','received') or (row.get('response_sha256') and row['response_sha256']!=checksum):raise ValueError('Pending response identity mismatch')
            if row['status']=='submitted':
                row.update(status='received',response_sha256=checksum,usage=usage);write(self.root/f'{i:06}.json',row)
            if row.get('editorial_committed') is True:cloud.retry_file_lock(f.unlink,missing_ok=True)
    @property
    def paused(self):return bool(self.stop_path and self.stop_path.exists())
    @property
    def remaining(self):return 0 if self.paused or self.at_threshold else max(0,min(self.limit-self.used,self.total_limit-len(self.entries)))
    @property
    def recoverable(self):
        # Only exact request-bound pending records can actually be committed by editorial().
        # Allow one attempt to recover with zero allowance; __call__ still blocks all new requests.
        return not (self.stop_path and self.stop_path.exists()) and any((self.root/'pending').glob('*.json'))
    @staticmethod
    def tokens(row):
        usage=row.get('usage',{})
        return usage.get('total_tokens',usage.get('input_tokens',0)+usage.get('output_tokens',0))
    @property
    def run_tokens(self):
        return sum(self.tokens(r) for r in self.entries[len(self.entries)-self.used:])
    @property
    def at_threshold(self):
        return self.token_limit and self.run_tokens>=self.token_limit
    def summary(self):
        stages={}
        for row in self.entries:
            stage=row.get('stage','previous')
            stages[stage]=stages.get(stage,0)+self.tokens(row)
        return dict(reported_by_stage=stages,run_reported_tokens=self.run_tokens,run_token_pause=self.token_limit,run_attempts=self.used,job_attempts=len(self.entries),remaining_this_run=self.remaining,job_attempt_cap=self.total_limit,reported_tokens={k:sum(r.get('usage',{}).get(k,0) for r in self.entries) for k in ('input_tokens','output_tokens','total_tokens')},usage_records=sum(bool(r.get('usage')) for r in self.entries))
    def __call__(self,session,model,content,instructions,*,receipt=None):
        if not self.remaining:raise Pause('Request cap reached.')
        i=len(self.entries)+1;dest=self.root/f'{i:06}.json'
        payload=dict(model=model,content=content,instructions=instructions)
        row=dict(attempt=i,stage=self.stage,model=model,request_sha256=fingerprint(payload),images=sum(c['type']=='input_image' for c in content),created=int(time.time()),status='submitted')
        if dest.exists():raise ValueError('Attempt exists')
        write(dest,row);self.entries.append(row);self.used+=1
        def usage(d):
            row['usage']={k:v for k,v in d.items() if k in ('input_tokens','output_tokens','total_tokens') and type(v) is int and v>=0}
        try:
            raw=self.request(session,model,content,instructions,usage_observer=usage)
        except BaseException as exc:
            row.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',error_category=type(exc).__name__);write(dest,row);raise
        checksum=hashlib.sha256(raw.encode()).hexdigest()
        if receipt is not None:write(receipt,dict(attempt=i,request_sha256=row['request_sha256'],response_sha256=checksum,usage=row.get('usage',{}),raw=raw))
        row.update(status='received',response_sha256=checksum);write(dest,row)
        if row.get('usage'):
            emit(f'{self.stage} · {self.tokens(row):,} reported tokens · {self.run_tokens:,} this run')
        else:emit('Usage unavailable for this request. Token pause counts reported usage only.')
        return raw
    def has_pending(self,model,content,instructions):
        key=fingerprint(dict(model=model,content=content,instructions=instructions))
        return (self.root/'pending'/f'{key}.json').is_file()
    def editorial(self,session,model,content,instructions,commit):
        """Recover a completed but not yet committed response; never bypass validation."""
        if self.stop_path and self.stop_path.exists():raise Pause('Pause requested.')
        key=fingerprint(dict(model=model,content=content,instructions=instructions))
        dest=self.root/'pending'/f'{key}.json'
        if dest.exists():
            if dest.stat().st_size>cloud.MAX_RESPONSE*4:raise ValueError('Oversized pending response')
            record=read(dest);raw=record['raw'];checksum=hashlib.sha256(raw.encode()).hexdigest()
            if record.get('request_sha256')!=key or not any(r.get('request_sha256')==key and r.get('status')=='received' and r.get('response_sha256')==checksum for r in self.entries):raise ValueError('Pending response identity mismatch')
            emit('Recovered a previously received response; no new cloud request.')
        else:
            if self.recoverable:raise Pause('A saved response belongs to a different step. No new cloud request sent.')
            raw=self(session,model,content,instructions,receipt=dest)
        try:commit(raw)
        except (ValueError,cloud.CloudError,KeyError,TypeError) as exc:
            # Keep rejected output locally for diagnosis, not as a valid decision.
            # Write before removing pending so interruption cannot lose the response.
            detail=editorial_error(exc)
            checksum=hashlib.sha256(raw.encode()).hexdigest()
            attempt=next(r['attempt'] for r in reversed(self.entries) if r.get('request_sha256')==key and r.get('response_sha256')==checksum and r.get('status')=='received')
            write(self.root/'rejected'/f'{attempt:06}.json',dict(attempt=attempt,request_sha256=key,response_sha256=checksum,reason=detail,raw=raw))
            cloud.retry_file_lock(dest.unlink,missing_ok=True)
            raise EditorialRejected('Editorial response rejected: '+detail+'. Saved in requests/rejected.',reason=detail) from None
        # Mark the exact receipt committed before deleting it. A crash during
        # cleanup will be reconciled on restart without a duplicate request.
        checksum=hashlib.sha256(raw.encode()).hexdigest()
        row=next(r for r in reversed(self.entries) if r.get('request_sha256')==key and r.get('response_sha256')==checksum and r.get('status')=='received')
        row['editorial_committed']=True;write(self.root/f'{row["attempt"]:06}.json',row)
        cloud.retry_file_lock(dest.unlink,missing_ok=True)


def model_for(session,requested=None):
    models=session.models()
    if requested:
        if not any(m['slug']==requested for m in models):raise Pause('Selected model unavailable; no downgrade.')
        return requested
    def norm(x):return re.sub('[^a-z0-9]','',x.casefold())
    chosen=[m for m in models if norm(m['display_name']) in ('gpt63astra','gpt63astrastandard') or norm(m['slug']) in ('gpt63astra','gpt63astrastandard')]
    if len(chosen)!=1:
        emit('Advertised models: '+', '.join(m['display_name']+' ('+m['slug']+')' for m in models))
        raise Pause('Cannot uniquely match GPT-6.3 Astra; choose an explicit advertised model slug.')
    return chosen[0]['slug']

def plan_pages(m,ledger,max_seconds,local=False,order=None,assessment=None,*,reuse_admission=False):
    """Distinct event hypotheses, paginated; budget omissions not rejections."""
    p.v43.assert_identity(m,'package_id');p.v43.assert_identity(ledger,'ledger_id')
    if not ledger['review_complete'] or ledger['package_id']!=m['package_id'] or ledger['video_id']!=m['video_id']:raise ValueError('Incomplete discovery')
    if not valid_int(max_seconds,60,3600):raise ValueError('Invalid media cap')
    dur=m['duration'];cap=max_seconds if local else min(max_seconds,dur*.89)
    chosen=[];deferred=[];dupes=[];pages=[];current=[];total=0;page_seconds=0
    ranked=sorted(enumerate(ledger['events']),key=lambda x:(x[1]['priority']!='high',x[1]['event_time'],x[0])) if order is None else [(i,ledger['events'][i]) for i in rank.validate({'order':order},len(ledger['events']))]
    dispositions=None
    if assessment is not None:
        rows=initial.validate({'decisions':assessment},ledger);dispositions={r['id']:r for r in rows}
        ranked=[(r['id'],ledger['events'][r['id']]) for r in rows]
    for i,e in ranked:
        a,b,t=(e[k] for k in ('start','end','event_time'))
        if not all(p.v43.number(x) for x in (a,b,t)) or not 0<=a<=t<b<=dur or not 8<=b-a<=90:raise ValueError('Invalid event')
        if dispositions is not None:
            row=dispositions[i]
            if row['outcome']=='defer':deferred.append(i);continue
            a,b=row['start'],row['end']
            if any(adaptive.duplicate(dict(start=a,end=b,event_time=t),x) for x in chosen):dupes.append(i);continue
        elif any(abs(t-x['event_time'])<8 or min(b,x['end'])-max(a,x['start'])>.65*min(b-a,x['end']-x['start']) for x in chosen):dupes.append(i);continue
        item=dict(clip_id=f'c{len(chosen):04}',start=a,end=b)
        if dispositions is not None:
            # Distinct nearby events may share decoded source handles. Charge
            # them once per collector page; retain the hard page/total caps.
            trial=initial.page_charge(current+[item],dur)
            new_page=len(current)==6 or trial>540
            charge=initial.page_charge([item],dur) if new_page else trial-page_seconds
            if total+charge>cap+1e-6:deferred.append(i);continue
            if new_page:pages.append(current);current=[];page_seconds=0
        else:
            charge=min(dur,b+15)-max(0,a-15)+2
            if total+charge>cap:deferred.append(i);continue
            if len(current)==6 or page_seconds+charge>540:pages.append(current);current=[];page_seconds=0
        current.append(item);total+=charge;page_seconds+=charge;chosen.append(dict(event_index=i,start=a,end=b,event_time=t))
    if current:pages.append(current)
    if reuse_admission and dispositions is not None:
        deferred.sort(key=lambda i:dispositions[i]['outcome']!='review')
    return dict(schema=1,video_id=m['video_id'],ledger_id=ledger['ledger_id'],max_seconds=max_seconds,conservative_seconds=round(total,3),chosen=chosen,deferred=deferred,duplicates=dupes,pages=[dict(schema=1,video_id=m['video_id'],duration=dur,language='',items=items) for items in pages])

def archive_info(path):
    with zipfile.ZipFile(path) as z:
        if z.getinfo('replay.json').file_size>1024**2:raise ValueError('Oversized manifest')
        m=json.loads(z.read('replay.json'))
    yt.watch(m['video_id']);return m

def copy_atomic(src,dest):
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.copy-') as tmp:
        f=Path(tmp)/dest.name;shutil.copyfile(src,f);os.replace(f,dest)

def call(args):return subprocess.call([sys.executable,*map(str,args)],cwd=ROOT)

def require_visual_evidence(root, job, *, allow_text_only=False):
    # Do not invalidate or reinterpret an old job's saved evidence or receipts.
    _,_,packets=p.job_scope(job)
    images=sum(len(row['images']) for row,_ in packets)
    emit(f'Visual evidence: {images} discovery contact sheets across {len(packets)} batches.')
    if not images:
        if (root/'settings.json').exists() or any((root/'requests').glob('[0-9][0-9][0-9][0-9][0-9][0-9].json')):
            emit('WARNING: saved job has no discovery images. Existing evidence and decisions retained.')
        elif not allow_text_only:
            raise Pause('No usable visual evidence. No AI requests sent. Recover storyboards or explicitly opt into text-only analysis.')
        else:emit('WARNING: explicit text-only analysis; visual events may be missed.')
    return images


def prepare_source(root,vid,bundle=None,*,allow_text_only=False):
    source=root/'source.zip';job=root/'discovery';new_source=not source.exists()
    if bundle is not None and archive_info(bundle)['video_id']!=vid:raise ValueError('Wrong replay')
    if source.exists():
        if bundle is not None and p.digest(source)!=p.digest(bundle):raise ValueError('Source changed; use new job')
    elif bundle is not None:
        if not allow_text_only and not archive_info(bundle).get('inputs',{}).get('visuals',{}).get('usable'):
            raise Pause('Replay ZIP has no usable visual evidence. No AI requests sent; recover storyboards first.')
        copy_atomic(bundle,source)
    else:
        out=root/'collection';args=[ROOT/'Collector_V4/replay_collect.py',yt.watch(vid),'--output',out,'--skip-chat']
        # A second explicit Start after a local storyboard validation failure
        # may recover the visuals without fetching the transcript again.
        for diagnostic in (out/vid).glob(f'StreamCut_Visuals_{vid}*.zip'):
            try:
                with zipfile.ZipFile(diagnostic) as z:old=json.loads(z.read('storyboards.json'))
                if old.get('status')=='no_frames':args+=['--retry-visuals-only'];break
            except (OSError,ValueError,KeyError,zipfile.BadZipFile):pass
        # The collector itself enforces provider refusal restrictions on retries.
        if allow_text_only:call(args)
        else:subprocess.call([sys.executable,*map(str,args)],cwd=ROOT,env=dict(os.environ,STREAMCUT_CHECK_TRACKS='1'))
        found=[]
        for f in (out/vid).glob(f'StreamCut_Replay_{vid}_*.zip'):
            try:
                m=archive_info(f)
                if m['video_id']==vid and m['status'] in ('complete','partial') and any(r['usable'] for r in m['inputs'].values()):found.append((f,m))
            except (OSError,ValueError,KeyError,zipfile.BadZipFile):continue
        if not found:
            from Collector_V4.collect import saved_failure
            reason=saved_failure(out/vid,vid)
            if recovery.candidate(root):
                raise Pause((reason or 'Replay metadata unavailable.')+' Use Start or Resume for one confirmed check when available.')
            raise Pause(reason or 'No usable replay evidence. Collection diagnostics retained.')
        f,m=max(found,key=lambda pair:(sum(r['usable'] for r in pair[1]['inputs'].values()),pair[1]['status']=='complete',pair[0].stat().st_mtime_ns))
        if not allow_text_only and not m.get('inputs',{}).get('visuals',{}).get('usable'):
            raise Pause('No usable storyboard images. Collection retained; no AI requests sent. Recover visual evidence before analysing.')
        copy_atomic(f,source)
    if archive_info(source)['video_id']!=vid:raise ValueError('Wrong saved replay')
    if not job.exists():
        try:p.prepare_job(source,job,expected=vid)
        except Exception:
            if new_source and not job.exists():source.unlink(missing_ok=True)
            raise
    state,_,_=p.job_scope(job)
    if state['source_sha256']!=p.digest(source):raise ValueError('Saved source changed')
    return job

def complete_footage(path,plan):
    if not path.is_file():return False
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())>13 or sum(i.file_size for i in z.infolist())>65*1024**2 or len(set(z.namelist()))!=len(z.namelist()):raise ValueError('Unexpected footage archive')
        r=json.loads(z.read('footage.json'))
        if r['plan_sha256']!=fingerprint(plan) or r['video_id']!=plan['video_id']:raise ValueError('Wrong footage plan')
        if r['status']!='complete':return False
        if z.testzip():raise ValueError('Corrupt footage')
    return True

def collect_page(root,plan,local=None):
    root.mkdir(parents=True,exist_ok=True);path=root/'plan.json';marker=root/'media_attempt.json';out=root/'collection';vid=plan['video_id']
    if path.exists() and read(path)!=plan:raise ValueError('Plan changed')
    if not path.exists():write(path,plan)
    footage=out/vid/f'StreamCut_Footage_{vid}.zip'
    if complete_footage(footage,plan):return footage
    if marker.exists():raise Pause('Earlier media request incomplete. Diagnostics and cache retained; no automatic retry or fallback.')
    write(marker,dict(plan_sha256=fingerprint(plan),status='submitted'))
    args=[ROOT/'Collector_V4/media_collect_v46.py','--plan',path,'--output',out,'--max-mib','96']
    if local is not None:args+=['--local',local]
    if local is None and review_session._active is not None:
        code=review_session._active.page(root.parent,root.name)
    else:code=call(args)
    ok=complete_footage(footage,plan);write(marker,dict(plan_sha256=fingerprint(plan),status='complete' if ok else 'stopped',exit_code=code))
    if not ok:
        if recovery.candidate(root.parent):
            raise Pause('Metadata stopped before footage transfer. Previews retained. Resume only after the public replay is available again.')
        raise Pause('Selective footage incomplete. No retry or alternate transport.')
    return footage

def bind(path,value):
    if path.exists() and read(path)!=value:raise ValueError('Saved identity differs')
    if not path.exists():write(path,value)

def prepare_edit(root,footage,plan,signals=None):
    dest=root/'editing';record=root/'editing_identity.json'
    bind(record,dict(footage_sha256=p.digest(footage),plan_sha256=fingerprint(plan),signals_sha256=p.digest(signals) if signals else None))
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=root,prefix='.edit-') as tmp:
            stage=Path(tmp)/'editing';args=[ROOT/'Collector_V4/edit_review_v46.py',footage,'--plan',root/'plan.json','--output',stage]
            if signals:args+=['--signals',signals]
            if call(args):raise Pause('Editing preparation failed. Source retained.')
            edit.scope(stage);os.rename(stage,dest)
    edit.scope(dest);return dest

def preview_page(root,decisions,footage):
    import rejection_v85 as rejection
    dest=root/'previews';bind(root/'preview_identity.json',dict(footage_sha256=p.digest(footage),decisions_sha256=fingerprint(decisions)))
    if not dest.exists():render.prepare(footage,decisions,dest)
    m=read(dest/'manifest.json')
    for c in m['clips']:
        if rejection.rejected(root,c):continue
        if p.digest(p.safe_file(dest,c['file']))!=c['sha256']:raise ValueError('Preview changed')
    return dest/'manifest.json'

def review_html(root,summary):
    import rejection_v85 as rejection
    cards=[]
    for f in sorted(root.glob('page_*/previews/manifest.json')):
        for c in read(f)['clips']:
            if rejection.rejected(f.parent.parent,c):continue
            rel=(f.parent/c['file']).relative_to(root).as_posix();title=html.escape(c.get('title',c['clip_id']))
            opts=''.join(f'<li><textarea readonly rows="2" onclick="this.select()">{html.escape(x)}</textarea></li>' for x in c['captions'])
            cards.append(f'<article><h2>{title}</h2><p>{c["start"]:.2f}s – {c["end"]:.2f}s · proposed</p><video controls preload="metadata" src="{html.escape(rel,quote=True)}"></video><ol>{opts}</ol></article>')
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>StreamCut previews</title><style>body{background:#17191e;color:#f2f2f2;font:16px system-ui;max-width:1000px;margin:auto;padding:24px}article{background:#282b34;padding:20px;border-radius:12px;margin:18px 0}video{width:min(100%,640px);display:block}textarea{background:#17191d;color:inherit;width:95%;border:1px solid #53565d;border-radius:5px;padding:8px;font:inherit}li{margin:7px 0}p{color:#bfc5d1}</style><h1>StreamCut · review previews</h1>'''
    page+=f'<p>Status: {html.escape(summary["status"])}. Deferred events: {summary.get("deferred_events","unknown")}. Research previews only; evidence may have gaps.</p>'+''.join(cards)
    if not cards:page+='<p>No clip previews produced yet. A paused or insufficient-evidence job is not proof that the replay has no worthwhile moments.</p>'
    (root/'Review.html').write_text(page+'</html>',encoding='utf-8')

def process_page(root,i,plan,budget,session,model,signals,local=None):
    if budget.paused:raise Pause('Pause requested before next media step.')
    page=root/f'page_{i:03}'
    if not budget.remaining and not (page/'editing'/'manifest.json').exists():raise Pause('Budget reached before next media/AI pass.')
    emit(f'Media and editing page {i}')
    budget.stage='editing';emit('Stage: Footage');footage=collect_page(page,plan,local);emit('Stage: Editing evidence');evidence=prepare_edit(page,footage,plan,signals);emit('Stage: Editorial refinement')
    grouping=(root/'editorial_strategy_v78.json').exists()
    if grouping and read(root/'editorial_strategy_v78.json')!=dict(schema=1,strategy='bounded_section_groups'):raise ValueError('Invalid editorial strategy')
    # Only opt in before a page's first dispatch; never migrate a pending
    # single-section receipt. A grouped marker persists through resume.
    group_active=(evidence/grouped_edit.MARKER).exists()
    if grouping and not group_active and not budget.recoverable:group_active=grouped_edit.enable(evidence)
    from efficient_edit_v94 import EditingRequest
    editing_request=EditingRequest(budget)
    editor=grouped_edit if group_active else edit
    editing=edit.finish(evidence,allow_partial=True)
    emit(f'Editing sections: {editing["reviewed_sections"]}/{editing["total_sections"]}; {editing["proposed_clips"]} proposed clips; {budget.remaining} new requests available this run.')
    while editing['status']!='proposed' or editor.has_pending(evidence,model,editing_request):
        if not budget.remaining and not budget.recoverable:raise Pause('Editing paused at request cap.')
        before=(editing['reviewed_sections'],budget.used,budget.recoverable)
        editing=editor.review(evidence,session,model,max(1,min(6,budget.remaining)),request=editing_request)
        emit(f'Editing sections: {editing["reviewed_sections"]}/{editing["total_sections"]}; {editing["proposed_clips"]} proposed clips; {budget.remaining} new requests available this run.')
        if before==(editing['reviewed_sections'],budget.used,budget.recoverable):raise Pause('Editing made no progress. Check saved response and request budget.')
    if budget.paused:raise Pause('Pause requested before rendering. Editorial decisions retained.')
    emit('Stage: Rendering');mf=preview_page(page,read(evidence/'Proposed_Edits.json'),footage);return len(read(mf)['clips'])

def run(root,vid,budget,session,model,*,max_seconds=540,bundle=None,local=None,adaptive_seconds=None,adaptive_initial=False,allow_text_only=False,auto_expand=False):
    root=Path(root).resolve();allow_text_only=allow_text_only or local is not None;job=prepare_source(root,vid,bundle,allow_text_only=allow_text_only)
    require_visual_evidence(root,job,allow_text_only=allow_text_only)
    # Only fresh jobs opt in. An existing legacy job may have a pending
    # ranking receipt whose request hash must not change.
    strategy=root/'initial_strategy.json'
    if strategy.exists():
        if read(strategy)!={'schema':1,'strategy':'editorial_admission'}:raise ValueError('Unknown initial strategy')
        adaptive_initial=True
    elif adaptive_initial and not (root/'settings.json').exists() and not (root/'media_pages.json').exists():
        write(root/'editorial_strategy_v78.json',dict(schema=1,strategy='bounded_section_groups'))
        write(strategy,dict(schema=1,strategy='editorial_admission'))
        write(root/'adaptive_round_strategy.json',dict(schema=1,strategy='reuse_initial_admission_v77'))
    else:adaptive_initial=False
    reuse_admission=(root/'adaptive_round_strategy.json').exists() and read(root/'adaptive_round_strategy.json')==dict(schema=1,strategy='reuse_initial_admission_v77')
    bind(root/'settings.json',dict(schema=1,video_id=vid,model=model,max_seconds=max_seconds,local_sha256=p.digest(local) if local else None))
    summary=dict(schema=1,video_id=vid,status='in_progress',previews=0)
    try:
        if adaptive_seconds is None and (root/'adaptive_limit.json').is_file():adaptive_seconds=read(root/'adaptive_limit.json')['additional_seconds']
        if adaptive_seconds is not None:
            if not valid_int(adaptive_seconds,60,3600):raise ValueError('Invalid additional footage ceiling')
            summary['adaptive_seconds']=adaptive_seconds
            if not (root/'adaptive_limit.json').exists():write(root/'adaptive_limit.json',dict(schema=1,additional_seconds=adaptive_seconds))
        budget.stage='discovery';emit('Stage: Discovery');progress=p.progress(job);summary['discovery']=progress;emit(f'Discovery {progress["reviewed_batches"]}/{progress["total_batches"]} batches')
        consecutive_repairs=0
        while not progress['review_complete'] or (job/'active_discovery_v68.json').exists() or (job/discovery.MARKER).exists():
            if not budget.remaining and not budget.recoverable and not progress['review_complete']:raise Pause('Discovery paused at request cap.')
            before=(progress['reviewed_batches'],budget.used,budget.recoverable,(job/'active_discovery_v68.json').exists(),(job/discovery.MARKER).exists())
            try:
                # One dispatch at a time so a successful group resets the
                # consecutive retry limit; valid partial decisions stay saved.
                progress=discovery.review(job,session,model,1,request=budget)
            except EditorialRejected as exc:
                if not discovery_repair_allowed(exc,budget,consecutive_repairs):raise
                budget.discovery_repairs+=1;consecutive_repairs+=1
                progress=p.progress(job);summary['discovery']=progress
                emit(f'Automatic discovery repair {budget.discovery_repairs}/3: retry only unfinished decisions; validated blocks retained.')
                continue
            consecutive_repairs=0;summary['discovery']=progress
            after=(progress['reviewed_batches'],budget.used,budget.recoverable,(job/'active_discovery_v68.json').exists(),(job/discovery.MARKER).exists())
            if before==after:raise Pause('Discovery made no progress. Check saved response and request budget.')
        budget.stage='planning';emit('Stage: Planning');_,m,packets=p.job_scope(job);ledger=p.v43.ledger(m,p.pairs_for(job,m,packets))
        if adaptive_initial:
            if (root/'media_pages.json').exists() and not (root/'initial_assessment.json').exists():raise ValueError('Missing saved initial assessment')
            assessment=initial.assess(root,m,ledger,session,model,budget)
            pages=plan_pages(m,ledger,max_seconds,local is not None,assessment=assessment,reuse_admission=reuse_admission)
            screened=sum(r['outcome']=='defer' for r in assessment)
            summary.update(initial_strategy='editorial_admission',initial_screened=screened,initial_over_budget=len(pages['deferred'])-screened)
            emit(f'Initial assessment: {len(assessment)-screened} worth examining, {screened} screened for now; no footage quota.')
        elif (root/'media_pages.json').exists():
            # Preserve immutable plans created by older releases. Reproduce them
            # before accepting, never silently change the planned source ranges.
            prior=read(root/'media_pages.json');order=rank.order(root,m,ledger,session,model,budget) if (root/'candidate_ranking.json').exists() else None
            pages=plan_pages(m,ledger,max_seconds,local is not None,order)
        else:
            if len(ledger['events'])>1 and not budget.remaining and not budget.recoverable and not (root/'candidate_ranking.json').exists():raise Pause('Discovery complete. Request cap reached before global candidate ranking.')
            order=rank.order(root,m,ledger,session,model,budget);pages=plan_pages(m,ledger,max_seconds,local is not None,order)
        bind(root/'media_pages.json',pages);summary.update(media_pages=len(pages['pages']),selected_events=len(pages['chosen']),planned_footage_seconds=pages['conservative_seconds'],deferred_events=len(pages['deferred']),duplicate_hypotheses=len(pages['duplicates']))
        emit(f'Footage plan: {len(pages["chosen"])} selected hypotheses, {len(pages["deferred"])} deferred, {len(pages["duplicates"])} duplicates; {pages["conservative_seconds"]:.1f}/{max_seconds} seconds including context.')
        if not pages['pages'] and not (adaptive_seconds is not None and pages['deferred']):
            if budget.recoverable:raise Pause('A saved response remains unmatched. No additional footage requested.')
            summary['status']=('previews_ready_with_deferred_leads' if adaptive_initial else 'media_budget_deferred') if pages['deferred'] else 'no_media_candidates'
            if adaptive_initial and pages['deferred']:
                summary['reason']='No hypotheses admitted within the current ceiling; deferred leads are unverified.'
            return summary
        signals=next(iter(sorted((job/'review'/'sources').glob('StreamCut_Signals_*.zip'))),None)
        if signals:
            with zipfile.ZipFile(signals) as z:
                if 'signals.json' not in z.namelist():signals=None
        for i,plan in enumerate(pages['pages'],1):
            summary['previews']+=process_page(root,i,plan,budget,session,model,signals,local)
        if adaptive_seconds is not None and pages['deferred']:
            summary['adaptive_seconds']=adaptive_seconds
            budget.stage='planning';emit('Stage: Planning')
            if (root/'adaptive_round_strategy.json').exists():
                if not reuse_admission and read(root/'adaptive_round_strategy.json')!=dict(schema=1,strategy='feedback_between_groups'):raise ValueError('Invalid adaptive round strategy')
                write(root/'adaptive_limit.json',dict(schema=1,additional_seconds=adaptive_seconds))
                base_previews=summary['previews'];processed={}
                def process_records(records):
                    for record in records:
                        if record['page'] not in processed:processed[record['page']]=process_page(root,record['page'],record['plan'],budget,session,model,signals,local)
                    budget.stage='planning'
                    return base_previews+sum(processed.values())
                rounds.run(root,m,ledger,pages,session,model,budget,adaptive_seconds,summary,process_records,emit,Pause,initial_assessment=assessment if reuse_admission else None,auto_expand=auto_expand)
            else:
                context=initial.feedback(root,pages) if adaptive_initial else None
                if context is not None:
                    summary['feedback_events']=len(context['outcomes'])
                    emit(f'Adaptive screening uses {len(context["outcomes"])} completed footage-review outcomes (not user approvals).')
                rows=adaptive.screening(root,m,ledger,pages,session,model,budget,feedback=context,source_root=root) if context is not None else adaptive.screening(root,m,ledger,pages,session,model,budget,source_root=root)
                records=adaptive.load_records(root,m,ledger,pages,rows,adaptive_seconds)
                write(root/'adaptive_limit.json',dict(schema=1,additional_seconds=adaptive_seconds))
                def update_adaptive():
                    st=adaptive.state(m,ledger,pages,rows,records,adaptive_seconds)
                    summary.update(adaptive_selected=st['processed'],adaptive_seconds_committed=st['seconds'],adaptive_screened=len(st['screened']),adaptive_duplicate_hypotheses=len(st['duplicates']),adaptive_pending=len(st['pending']),adaptive_over_budget=len(st['over_budget']),adaptive_complete=not(st['pending'] or st['over_budget']),media_pages=len(pages['pages'])+len(records),selected_events=len(pages['chosen'])+len(records),planned_footage_seconds=round(pages['conservative_seconds']+st['seconds'],3),deferred_events=len(st['screened'])+len(st['pending'])+len(st['over_budget']))
                    return st
                update_adaptive()
                for record in records:
                    summary['previews']+=process_page(root,record['page'],record['plan'],budget,session,model,signals,local)
                while True:
                    st=update_adaptive()
                    emit(f'Adaptive footage: {st["seconds"]:.1f}/{adaptive_seconds} additional seconds committed; {len(st["pending"])} recommended leads fit, {len(st["over_budget"])} exceed ceiling, {len(st["screened"])} screened for now.')
                    if not st['pending']:break
                    if budget.paused or not budget.remaining:raise Pause('Adaptive review paused before next candidate; saved clips retained.')
                    if budget.recoverable:raise Pause('Saved response remains unmatched. No additional footage requested.')
                    record=adaptive.save_next(root,m,ledger,pages,rows,records,adaptive_seconds)
                    records.append(record);update_adaptive()
                    summary['previews']+=process_page(root,record['page'],record['plan'],budget,session,model,signals,local)
        if budget.recoverable:raise Pause('A saved response remains unmatched. Previews retained; inspect pending receipt before completing the job.')
        summary['status']='previews_ready_with_deferred_leads' if summary['deferred_events'] else 'previews_ready';return summary
    except EditorialRejected as exc:
        summary.update(status='paused',reason=str(exc));return summary
    except (Pause,cloud.CloudError) as exc:
        summary.update(status='paused' if isinstance(exc,Pause) else 'cloud_stopped',reason=str(exc));return summary
    except KeyboardInterrupt:
        summary.update(status='interrupted',reason='Stopped by user; validated results retained.');return summary
    except PermissionError as exc:
        summary.update(status='error',reason=permission_detail(exc));raise
    except BaseException:
        summary.update(status='error',reason='Validation or processing stopped; inspect local files.');raise
    finally:
        # A provider error may occur after some batches were committed in this call.
        try:summary['discovery']=p.progress(job)
        except (ValueError,KeyError,OSError):pass
        if budget.at_threshold and summary.get('status')=='paused':
            summary['reason']=f'Reported token pause reached ({budget.run_tokens:,} this run). Resume with a fresh run allowance.'
        summary.update(requests=budget.summary(),publication_ready=False);write(root/'status.json',summary);review_html(root,summary);emit(json.dumps(summary,indent=2,ensure_ascii=False))

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('source',help='YouTube URL or replay ZIP');ap.add_argument('--jobs',type=Path,default=ROOT/'Jobs');ap.add_argument('--token-pause',type=int,default=0);ap.add_argument('--run-requests',type=int,default=1);ap.add_argument('--job-requests',type=int,default=16);ap.add_argument('--max-seconds',type=int,default=240);ap.add_argument('--adaptive-initial',action='store_true',help='Evidence-based admission for new jobs');ap.add_argument('--adaptive-seconds',type=int,help='Additional cumulative footage ceiling for deferred leads, 60–3600 seconds');ap.add_argument('--model');ap.add_argument('--local',type=Path);ap.add_argument('--name');ap.add_argument('--prepare-only',action='store_true');ap.add_argument('--auto-config',action='store_true',help='Configure analysis from replay duration and expand footage for admitted candidates');ap.add_argument('--allow-text-only',action='store_true',help='Explicit opt-in to lower confidence analysis when visual evidence is missing');ap.add_argument('--saved-account',action='store_true',help=argparse.SUPPRESS);ap.add_argument('--metadata-recheck',help=argparse.SUPPRESS);ap.add_argument('--pause-file',type=Path,help=argparse.SUPPRESS);a=ap.parse_args();session=None
    try:
        if not valid_int(a.run_requests,1,100) or not valid_int(a.job_requests,1,500) or not valid_int(a.max_seconds,60,3600) or (a.adaptive_seconds is not None and not valid_int(a.adaptive_seconds,60,3600)):raise ValueError('Invalid budget')
        bundle=Path(a.source).resolve() if a.source.lower().endswith('.zip') else None;vid=archive_info(bundle)['video_id'] if bundle else yt.video_id(a.source)
        if a.name and not re.fullmatch('[A-Za-z0-9_-]{1,40}',a.name):raise ValueError('Invalid job suffix')
        root=(a.jobs/(vid+('-'+a.name if a.name else ''))).resolve()
        with locked(root), recovery.recheck(root,a.metadata_recheck), review_session.session():
            emit('Job: '+str(root));emit('Stage: Preparing saved evidence' if (root/'source.zip').is_file() else 'Stage: Collecting evidence');job=prepare_source(root,vid,bundle,allow_text_only=a.allow_text_only or a.local is not None);emit(json.dumps(p.progress(job),indent=2))
            if a.prepare_only:return 0
            require_visual_evidence(root,job,allow_text_only=a.allow_text_only or a.local is not None)
            if a.auto_config:
                meta=archive_info(root/'source.zip');progress=p.progress(job)
                cfg=autoconfig.configure(root,meta['duration'],progress['total_batches'])
                a.run_requests,a.job_requests,a.max_seconds=cfg['requests'],cfg['total'],cfg['seconds']
                a.adaptive_seconds=read(root/'adaptive_limit.json')['additional_seconds'] if (root/'adaptive_limit.json').exists() else cfg['adaptive_seconds']
                emit(f'Automatic analysis: {a.run_requests} requests/run, {a.job_requests} requests/job; initial {a.max_seconds}s, adaptive starts at {a.adaptive_seconds}s. Expand only for admitted leads; no clip quota.')
            budget=RequestBudget(root/'requests',a.run_requests,a.job_requests,stop_path=a.pause_file,token_limit=a.token_pause)
            if budget.paused or (not budget.remaining and not budget.recoverable and not (root/'settings.json').exists()):raise Pause('Job request cap reached or pause requested; no sign-in.')
            emit(f'At most {budget.remaining} cloud attempts this run. Actual plan usage varies. No paid API fallback. Keep extra credit use disabled in ChatGPT Settings > Usage.\nOnly analyze authorized media; text and still frames will be sent to OpenAI.')
            if input('Use your ChatGPT plan? Type YES: ')!='YES':return 0
            with cloud_session(saved=a.saved_account) as session:
                model=model_for(session,a.model);emit('Selected model: '+model)
                result=run(root,vid,budget,session,model,max_seconds=a.max_seconds,bundle=bundle,local=a.local.resolve() if a.local else None,adaptive_seconds=a.adaptive_seconds,adaptive_initial=a.adaptive_initial,allow_text_only=a.allow_text_only,auto_expand=a.auto_config)
                if a.saved_account and result['status']=='cloud_stopped':
                    account_store.Store(p.STATE_DIR).failed(session,cloud.CloudError(result.get('reason','')))
            emit('Local review: '+str(root/'Review.html'))
            return 0 if result['status'] in ('previews_ready','previews_ready_with_deferred_leads','no_media_candidates') else 2
    except PermissionError as exc:
        emit('Stopped: '+permission_detail(exc));return 2
    except (ValueError,OSError,KeyError,Pause,cloud.CloudError,zipfile.BadZipFile) as exc:
        emit('Stopped: '+(str(exc) if isinstance(exc,(Pause,cloud.CloudError)) else type(exc).__name__+'; check job files.'));return 2
if __name__=='__main__':raise SystemExit(main())
