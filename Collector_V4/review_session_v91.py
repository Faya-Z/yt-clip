"""One short-lived metadata cache per job process. Never cache media or write URLs."""
from contextlib import contextmanager
from pathlib import Path
import os,subprocess,sys,time,re
from urllib.parse import parse_qs,urlsplit

def reuse_seconds(selected,now):
    # Only extend when both selected tracks provide an explicit expiry.
    limit=1800 if len(selected)==2 else 300
    for fmt in selected:
        parts=urlsplit(fmt.get('url',''))
        values=parse_qs(parts.query).get('expire',[])+re.findall(r'/expire/([0-9]+)(?=/|$)',parts.path)
        expiries=[int(v) for v in values if re.fullmatch('[0-9]{1,12}',v)]
        limit=min(limit,min(expiries)-now-120 if expiries else 300)
    return max(0,limit)


class Metadata:
    def __init__(self,clock=time.monotonic,wall=time.time):
        self.wall=wall
        self.clock=clock
        self.entry=None

    def get(self,plan,fetch):
        key=(plan['video_id'],plan['duration'],plan.get('language'))
        if self.entry:
            prior,created,info=self.entry
            if prior==key and 0<=self.clock()-created<self.ttl and self.wall()<self.deadline:
                print('Reusing validated replay metadata for this page.',flush=True)
                return info
        self.entry=None
        created=self.clock()
        info=fetch()
        self.ttl=300
        self.deadline=self.wall()+300
        self.entry=key,created,info
        return info


    def selected(self,formats):
        now=self.wall()
        self.ttl=reuse_seconds(formats,now)
        self.deadline=now+self.ttl

class ReviewWorker:
    def __init__(self):
        self.proc=None
        self.job=None

    def close(self):
        p,self.proc=self.proc,None
        if p is None:return
        try:
            try:p.stdin.close()
            except OSError:pass
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill();p.wait()
        finally:p.stdout.close()

    def page(self,job,page):
        from Collector_V4 import collect
        if self.proc is not None and job!=self.job:self.close()
        if not self.proc:
            self.job=job
            py=collect.bootstrap()
            script=Path(__file__).with_name('review_session_v91.py')
            self.proc=subprocess.Popen([str(py),'-u',str(script),str(job)],stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',
                env=dict(os.environ,PYTHONUTF8='1'))
        try:
            self.proc.stdin.write(page+'\n');self.proc.stdin.flush()
            for line in self.proc.stdout:
                if line.strip()=='SC_PAGE_OK':return 0
                if line.strip()=='SC_PAGE_STOP':break
                print(line,end='',flush=True)
        except OSError:pass
        self.close()
        return 1


_active=None

@contextmanager
def session():
    global _active
    worker=ReviewWorker()
    _active=worker
    try:yield worker
    finally:
        _active=None
        worker.close()

def serve(job):
    import re
    import media_collect_v46 as media
    if not media.base.visual_collect.check_version():return
    cache=Metadata()
    for line in sys.stdin:
        page=line.strip()
        if not re.fullmatch(r'page_[0-9]{3,4}',page):return
        folder=job/page
        if folder.resolve()!=folder:return
        plan=media.read_plan(folder/'plan.json')
        if plan['video_id']!=job.name[:11] or not plan['items']:return
        out=folder/'collection'/plan['video_id']
        if out.resolve()!=out:return
        result,_=media.base.collect_ranges(plan,out,max_mib=96,
            provider=lambda plan,budget:media.open_media(plan,budget,cache=cache))
        if result['status']!='complete':
            print('SC_PAGE_STOP',flush=True)
            return
        print('SC_PAGE_OK',flush=True)

if __name__=='__main__':
    try:serve(Path(sys.argv[1]).resolve())
    except Exception as exc:
        print('Review worker stopped:',type(exc).__name__,flush=True)
        sys.exit(1)
