"""One bounded HD collector subprocess; reuse advertised playlists for nearby approved clips.
Only one retrieval at a time, fresh byte/request budget on every clip, no retry on refusal.
Signed provider URLs stay in the collector's memory, never in the app's saved queue.
"""
from __future__ import annotations
import contextlib,json,os,queue,re,subprocess,sys,tempfile,threading,time
from pathlib import Path
from urllib.parse import urlsplit,parse_qs


class ProviderCache:
    def __init__(self,open_media,*,ttl=300,clock=time.monotonic):
        self.open_media=open_media;self.ttl=ttl;self.clock=clock;self.context=None;self.tracks=None;self.key=None;self.opened=0;self.valid_until=float("inf")
    def close(self):
        context=self.context
        self.context=self.tracks=self.key=None
        if context is not None:context.__exit__(None,None,None)
    @contextlib.contextmanager
    def __call__(self,plan,budget,transport,res):
        key=(plan['video_id'],plan['duration'],plan.get('language'),transport,res)
        if self.key!=key or self.clock()-self.opened>=self.ttl or time.time()+60>=self.valid_until:
            self.close()
            context=self.open_media(plan,budget,transport,res)
            tracks=context.__enter__()
            self.context=context;self.tracks=tracks;self.key=key;self.opened=self.clock()
            expiry=[]
            for track in tracks.values():
                for ref in getattr(track,'refs',()):
                    for url in (ref.url,ref.init):
                        if not url:continue
                        query=parse_qs(urlsplit(url).query).get('expire',[])
                        path=re.search(r'/expire/(\d+)(?:/|$)',urlsplit(url).path)
                        for value in [*query,*([path[1]] if path else [])]:
                            if value.isdigit():expiry.append(int(value))
            self.valid_until=min(expiry,default=float('inf'))
        else:
            # HLS refs are immutable; each clip has its own bounded accounting.
            if any(t.failure.get('code') for t in self.tracks.values()):
                self.close();raise ValueError('Previous HD provider failure; no retry.')
            for track in self.tracks.values():track.budget=budget
            budget.diagnostics.update(stage='cached_hls_playlists',selected_transport=transport,playlists_reused=True)
            if budget.on_count:budget.on_count(0)
        try:yield self.tracks
        except BaseException:
            self.close();raise


class Worker:
    def __init__(self,python,script):
        self.lines=queue.Queue();self.errors=tempfile.TemporaryFile();self.proc=None
        try:
            self.proc=subprocess.Popen([str(python),'-u',str(script),'--session'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.errors,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except BaseException:
            self.errors.close();raise
        def read():
            try:
                for line in self.proc.stdout:self.lines.put(line)
            finally:self.lines.put(None)
        self.reader=threading.Thread(target=read,daemon=True);self.reader.start()
    def close(self):
        if self.proc.poll() is None:
            try:self.proc.stdin.close();self.proc.wait(timeout=3)
            except (OSError,subprocess.TimeoutExpired):self.proc.kill();self.proc.wait()
        self.reader.join(timeout=2)
        with contextlib.suppress(OSError):self.proc.stdin.close()
        self.proc.stdout.close();self.errors.close()
    def retrieve(self,job,page,cid,res,cap,callback=None):
        self.proc.stdin.write(json.dumps([str(job),page,cid,res,cap])+'\n');self.proc.stdin.flush()
        start=time.monotonic();last=start;received=0;heartbeat=start;phase='preparing_download';row={};phase_start=start
        while True:
            now=time.monotonic()
            if now-start>900:raise ValueError('HD source retrieval timed out')
            try:line=self.lines.get(timeout=1)
            except queue.Empty:
                if callback and now-heartbeat>=3:
                    callback(dict(row,phase=phase,received_bytes=received,limit_bytes=cap*1048576,elapsed=round(now-phase_start),eta=None,seconds_without_progress=round(now-last)));heartbeat=now
                continue
            if line is None:raise ValueError('HD collector stopped unexpectedly')
            if line.startswith('SC_DONE '):
                if line.strip()!='SC_DONE ok':raise ValueError('HD source retrieval failed')
                return
            if not line.startswith('SC_PROGRESS '):continue
            row=json.loads(line[12:]);now=time.monotonic();n=row.get('received_bytes',received);heartbeat=now
            if phase!=row['phase']:phase_start=now
            phase=row['phase']
            if phase=='downloading':row.update(elapsed=round(now-start),bytes_per_second=round((n-received)/max(.1,now-last)))
            last=now;received=n
            if callback:callback(row)
