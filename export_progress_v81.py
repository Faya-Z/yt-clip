"""Bounded local subprocess progress; no cloud requests or URL logging."""
from __future__ import annotations
import os,queue,subprocess,threading,time,tempfile,math
from pathlib import Path

class Cancelled(ValueError):pass

def emit(callback,phase,**fields):
    if callback is not None:callback(dict(phase=phase,**fields))

def threads():
    # Leave capacity for the UI; do not force all stages to two threads.
    return max(2,min(8,(os.cpu_count() or 4)-1))

def run_ffmpeg(cmd,*,cwd=None,duration,phase='rendering',callback=None,cancel=None,timeout=900,inspect_stderr=None):
    """Use FFmpeg's machine-readable output, not file-size guesses. No pipe deadlock."""
    if not math.isfinite(duration) or duration<=0:raise ValueError('Invalid export duration')
    if cancel is not None and cancel.is_set():raise Cancelled('Export cancelled')
    cmd=[cmd[0],'-progress','pipe:1','-nostats',*cmd[1:]]
    start=time.monotonic();last_advance=start;last_emit=0;done=0;speed=None;fields={};q=queue.Queue()
    emit(callback,phase,percent=0,processed_seconds=0,duration=duration,elapsed=0)
    with tempfile.TemporaryFile() as err:
        proc=subprocess.Popen(cmd,cwd=cwd,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        def read():
            try:
                for line in proc.stdout:q.put(line.strip())
            finally:q.put(None)
        reader=threading.Thread(target=read,daemon=True);reader.start()
        try:
            eof=False
            while not eof:
                now=time.monotonic()
                if cancel is not None and cancel.is_set():raise Cancelled('Export cancelled; saved approval and HD cache retained.')
                if now-start>timeout:raise ValueError('Export timed out during '+phase)
                try:line=q.get(timeout=.5)
                except queue.Empty:line=''
                if line is None:eof=True
                elif '=' in line:
                    k,v=line.split('=',1);fields[k]=v
                    if k=='progress':
                        try:
                            # Both out_time_us and historical out_time_ms are microseconds.
                            t=max(0,min(duration,int(fields.get('out_time_us',fields.get('out_time_ms','0')))/1e6))
                            if t>done:last_advance=now;done=t
                        except ValueError:pass
                        try:
                            s=float(fields.get('speed','0').rstrip('x'));speed=s if math.isfinite(s) and s>0 else None
                        except ValueError:pass
                        fields={}
                if now-last_emit>=1 or eof:
                    emit(callback,phase,percent=min(99,round(done/duration*100)),processed_seconds=round(done,2),duration=duration,elapsed=round(now-start),speed=speed,eta=round((duration-done)/speed) if speed and now-last_advance<15 else None,seconds_without_progress=round(now-last_advance));last_emit=now
            code=proc.wait(timeout=15)
            if code:
                err.seek(0);detail=err.read(4096).decode('utf8','replace')
                # Don't expose arbitrary command lines, paths or URLs in UI diagnostics.
                reason='encoder unavailable' if 'Unknown encoder' in detail else 'filter or encoding failure'
                raise ValueError(f'FFmpeg {phase} failed (exit {code}; {reason})')
            if inspect_stderr is not None:
                err.seek(0);inspect_stderr(err)
            emit(callback,phase,percent=100,processed_seconds=duration,duration=duration,elapsed=round(time.monotonic()-start))
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            reader.join(timeout=2);proc.stdout.close()

def verify(path,duration,callback=None,cancel=None):
    run_ffmpeg(['ffmpeg','-nostdin','-v','error','-xerror','-threads',str(threads()),'-i',str(path),'-f','null','-'],duration=duration,phase='verifying',callback=callback,cancel=cancel,timeout=600)
