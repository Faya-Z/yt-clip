"""One short-lived metadata cache per job process. Never cache media or write URLs."""
from contextlib import contextmanager
from pathlib import Path
import os,subprocess,sys,time,re
from urllib.parse import parse_qs,urlsplit

def url_lifetime(url, now):
    """Use the earliest advertised expiry and leave two minutes for retrieval."""
    parts = urlsplit(url)
    values = parse_qs(parts.query, keep_blank_values=True).get('expire', [])
    values += re.findall(r'/expire/([^/]*)(?=/|$)', parts.path)
    if not values:
        return 300
    if not all(re.fullmatch('[0-9]{1,12}', v) for v in values):
        return 0
    return max(0, min(map(int, values)) - now - 120)


def reuse_seconds(selected, now):
    limit = 1800 if len(selected) == 2 else 300
    for fmt in selected:
        limit = min(limit, url_lifetime(fmt.get('url', ''), now))
    return limit


class Metadata:
    """One worker, one replay. Keep parsed VOD indexes only in process memory."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        self.wall = wall
        self.clock = clock
        self.entry = self.playlists = None

    def clear(self):
        self.entry = self.playlists = None

    def get(self, plan, fetch):
        key = (plan['video_id'], plan['duration'], plan.get('language'))
        if self.entry:
            prior, created, info = self.entry
            if prior == key and 0 <= self.clock()-created < self.ttl and self.wall() < self.deadline:
                print('Reusing validated replay metadata for this page.', flush=True)
                return info
        self.clear()
        created = self.clock()
        info = fetch()
        self.ttl = 300
        self.deadline = self.wall()+300
        self.entry = key, created, info
        return info

    def selected(self, formats):
        now = self.wall()
        self.ttl = reuse_seconds(formats, now)
        self.deadline = now + self.ttl

    @staticmethod
    def _selection(formats):
        return tuple((x.get('format_id'), x['url']) for x in formats)

    def take_indexes(self, formats):
        if self.playlists is None:
            return None
        selection, created, deadline, ttl, refs = self.playlists
        if (self.entry is not None and selection == self._selection(formats)
                and 0 <= self.clock()-created < ttl and self.wall() < deadline
                and self.wall() < self.deadline):
            return refs
        self.playlists = None
        return None

    def remember_indexes(self, formats, tracks, opened):
        # Caller supplies only fully parsed, unencrypted, complete VOD playlists.
        if self.entry is None or set(tracks) != {'video','audio'}:
            return
        refs = {kind: tuple(track.refs) for kind, track in tracks.items()}
        now = self.wall()
        ttl = min(1800, self.deadline-now)
        for rows in refs.values():
            if not rows:
                return
            # The parser rejects changes of init URL within a track.
            if rows[0].init:
                ttl = min(ttl, url_lifetime(rows[0].init, now))
            for row in rows:
                ttl = min(ttl, url_lifetime(row.url, now))
                if ttl <= 0:
                    return
        self.playlists = self._selection(formats), opened, now+ttl, ttl, refs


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
