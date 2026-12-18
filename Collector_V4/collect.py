"""Collect reduced YouTube replay evidence with StreamCut's existing parsers."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import time

COLLECTOR_VERSION = '4.9'
ROOT = Path(__file__).resolve().parent
DEFAULT_URL = 'https://www.youtube.com/live/S2zQ2pdp3bs'
REQ = ['yt-dlp[default]==2026.12.12', 'deno==2.9.9']


def classify(message):
    s = str(message).lower()
    for category, phrases in [
        ('replay_processing', ('wait for the stream to finish',)),
        ('missing_duration', ('no usable duration was found',)),
        ('invalid_metadata', ('could not read this single youtube video',)),
        ('certificate', ('certificate verify failed','certificate_verify_failed')),
        ('network_or_dns', ('getaddrinfo', 'name resolution', 'resolve host', 'name or service not known', 'connection refused', 'network is unreachable')),
        ('access_restricted', ('provider_access_refused','members only','age restricted','confirm your age','join this channel','not available in your country','video is private','provider access restricted', 'this replay is restricted', 'sign in', 'not a bot', 'captcha', 'private video', 'members-only', 'age-restricted', 'login required')),
        ('rate_limited', ('429', 'too many requests')),
        ('http_forbidden', ('http error 401','403', 'forbidden')),
        ('javascript_runtime', ('javascript runtime', 'challenge solving', 'js challenge', 'deno', 'ejs')),
        ('timeout', ('timed out', 'timeout')),
        ('unavailable', ('unavailable', 'not available', 'not found', '404')),
        ('format', ('format', 'formats')),
        ('caption', ('subtitle', 'caption')),
        ('chat', ('live chat', 'chat replay')),
    ]:
        if any(p in s for p in phrases):
            return category
    return 'other'


MESSAGES = {
    'access_restricted': 'YouTube access warning. Collection stopped before further requests. Choose another authorised public replay.',
    'rate_limited': 'YouTube rate limit reported. Stop collection and wait.',
    'http_forbidden': 'YouTube refused access. Choose another authorised public replay.',
    'replay_processing': 'The stream is live, upcoming or still processing.',
    'missing_duration': 'YouTube returned no usable replay duration.',
    'invalid_metadata': 'YouTube returned incomplete or mismatched replay metadata.',
    'unavailable': 'The requested YouTube resource was unavailable.',
    'format': 'No compatible review tracks advertised. No AI requests sent.',
}


def failure_category(category, events):
    if not isinstance(events, dict):
        return category
    for reason in ('rate_limited','http_forbidden','access_restricted'):
        if any(events.get(prefix+reason) for prefix in ('warning:', 'error:')):
            return reason
    return category


def saved_failure(folder, vid):
    try:
        file = folder / f'StreamCut_Signals_{vid}_diagnostic.zip'
        if file.is_symlink() or not file.is_file():
            return None
        with zipfile.ZipFile(file) as z:
            if z.getinfo('diagnostics.json').file_size > 65536:
                return None
            d = json.loads(z.read('diagnostics.json'))
        if not isinstance(d,dict) or d.get('video_id') != vid or d.get('status') != 'failed' or d.get('stage') != 'metadata':
            return None
        return MESSAGES.get(failure_category(d.get('error_category'),d.get('provider_events')))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, zipfile.BadZipFile):
        return None


def access_hint(message):
    text=str(message).lower().replace('’',"'")
    for key,terms in (
        ('bot_check',('not a bot','captcha','confirm you are human')),
        ('age_check',('age-restricted','age restricted','confirm your age')),
        ('membership',('members-only','members only','join this channel')),
        ('private',('private video','video is private')),
        ('region',('not available in your country','geo-restricted')),
        ('sign_in',('sign in','login required')),
        ('processing',('still processing','being processed','wait for the stream to finish')),
        ('rate_limit',('http error 429','too many requests')),
        ('forbidden',('http error 401','http error 403'))):
        if any(x in text for x in terms):return key
    return None


def record_failure(log,exc,diag):
    hint=access_hint(exc)
    if hint:log.hints.add(hint)
    diag['provider_events']=dict(log.events)
    diag['provider_hints']=sorted(log.hints)
    diag['metadata_reason']=failure_category(classify(exc),log.events)
    print('Metadata check:',', '.join(diag['provider_hints']) or diag['metadata_reason'],flush=True)


class Logger:
    # Never persist raw provider messages: they may contain signed URLs.
    def __init__(self):
        self.events = Counter()
        self.hints = set()
    def debug(self, msg):
        pass
    def warning(self, msg):
        if hint:=access_hint(msg):self.hints.add(hint)
        self.events['warning:' + classify(msg)] += 1
    def error(self, msg):
        if hint:=access_hint(msg):self.hints.add(hint)
        self.events['error:' + classify(msg)] += 1


def bootstrap(visual=False):
    env = ROOT / '.collector-env'
    py = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    required = REQ + (['Pillow>=11.3'] if visual else [])
    check = "from importlib.metadata import version; assert version('yt-dlp') == '2026.12.12'; assert version('deno') == '2.9.9'; import yt_dlp, yt_dlp_ejs" + ("; import PIL" if visual else "")
    # Use the existing user-owned collector environment if it is already compatible.
    # Never update that environment from this isolated development build.
    if os.name == 'nt' and not py.is_file():
        previous=Path.home()/'Downloads'/'StreamCut_Signal_Collector'/'.collector-env'/'Scripts'/'python.exe'
        if previous.is_file():
            try:
                if subprocess.run([str(previous),'-c',check],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20).returncode==0:
                    print('Reusing compatible existing collector dependencies.',flush=True);return previous
            except (OSError,subprocess.SubprocessError):pass
    if not py.is_file():
        print('Creating private collector environment...', flush=True)
        subprocess.run([sys.executable, '-m', 'venv', str(env)], check=True)
    if subprocess.run([str(py), '-c', check], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        print('Installing missing YouTube tools...', flush=True)
        subprocess.run([str(py), '-m', 'pip', '--disable-pip-version-check', 'install', '--only-binary=:all:', *required], check=True)
        subprocess.run([str(py), '-c', check], check=True)
    else:
        print('Reusing existing YouTube tools (no pip request).', flush=True)
    return py


def archive(out, vid, report, signals, suffix=""):
    out.mkdir(parents=True, exist_ok=True)
    dest = out / f'StreamCut_Signals_{vid}{suffix}.zip'
    tmp = dest.with_suffix('.zip.part')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('diagnostics.json', json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
        if signals is not None:
            z.writestr('signals.json', json.dumps(signals, ensure_ascii=False, allow_nan=False))
    tmp.replace(dest)
    return dest


def cached_bundle(out, vid):
    path = out / f'StreamCut_Signals_{vid}.zip'
    try:
        with zipfile.ZipFile(path) as z:
            report = json.loads(z.read('diagnostics.json'))
            saved = json.loads(z.read('signals.json'))
        if saved['id'] == vid and report['video_id'] == vid and saved['duration'] > 0:
            return saved, report
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        pass
    return None, None


def chat_progress(path, duration):
    # Read only a bounded tail; use latest complete JSON line, not fragment count.
    try:
        with path.open('rb') as f:
            size = path.stat().st_size
            f.seek(max(0, size - 65536)); rows = f.read(65536).splitlines()
        for raw in reversed(rows):
            try:
                t = float(json.loads(raw)['replayChatItemAction']['videoOffsetTimeMsec']) / 1000
                return min(100, max(0, 100*t/duration)), size
            except (KeyError, ValueError, TypeError):
                continue
        return None, size
    except OSError:
        return None, 0


def supplementary(yt,ydl,info,signals,lang,work,notify,prior=None,strict_access=False):
    """Creator subtitles can translate other speakers and omit the host."""
    if signals.get('access_error'):return
    if not signals.get('caption','').startswith('Creator captions') or not info.get('automatic_captions'):
        return
    language=lang or yt.original_language(info)
    try:
        alt=yt.get_signals(ydl,dict(info,subtitles={}),signals['id'],language,work,notify,include_chat=False,**({'strict_access':True} if strict_access else {}))
        if alt.get('access_error'):
            signals['access_error']=alt['access_error'];return
        if alt['words'] and alt['words']!=signals['words'] and not yt.fragmented_words(alt['words']):
            signals['alternative']={k:alt[k] for k in ('id','duration','caption','words')}
            return
    except Exception:
        pass
    old=(prior or {}).get('alternative')
    if (old and old['id']==signals['id'] and old['duration']==signals['duration']
        and old['caption'].split(' · ')[-1].split('-')[0]==language):
        signals['alternative']=old


def review_formats(info,language):
    from media_collect_v46 import choose_transport,SectionError
    try:mode,_=choose_transport(info,language)
    except SectionError:raise ValueError('No compatible review formats') from None
    return mode

def collect(url, lang, out, *, skip_chat=False, refresh=False, refresh_captions=False, after_signals=None, strict_access=False):
    import youtube_source as yt
    from yt_dlp import YoutubeDL
    from yt_dlp.version import __version__
    vid = yt.video_id(url)
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    prior, prior_report = cached_bundle(out, vid)
    if refresh_captions and not prior:
        print('No existing signal ZIP in Results. Run full collection first.', flush=True); return 1
    if prior and not refresh and not skip_chat and prior.get('chat'):
        # Upgrade legacy or differently requested subtitle tracks without a second chat download.
        if (prior_report.get('schema', 0) < 3 or 'supplementary_tokens' not in prior_report or prior_report.get('requested_language') != (lang or 'auto')
                or not prior.get('words') or yt.fragmented_words(prior['words'])):
            refresh_captions = True
    if prior and not refresh and not refresh_captions and not skip_chat and prior_report.get('requested_language')== (lang or 'auto') and prior_report.get('status')=='success' and (prior.get('chat') or not prior_report.get('available',{}).get('replay_chat')):
        print(f'Reusing saved signals: {out / ("StreamCut_Signals_"+vid+".zip")} (use --refresh to recollect)', flush=True); return 0
    os.environ['PATH'] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get('PATH', '')
    log = Logger(); signals = None
    diag = dict(schema=3, collector=COLLECTOR_VERSION, video_id=vid, requested_language=lang or 'auto', collected_at=datetime.now(timezone.utc).isoformat(), python=sys.version.split()[0], yt_dlp=__version__, deno_available=bool(shutil.which('deno')), status='failed', stage='metadata', chat_policy='omitted_by_request' if skip_chat else 'retain_existing' if refresh_captions else 'requested')
    try:
        with tempfile.TemporaryDirectory(prefix='streamcut-signals-') as temp:
            work = Path(temp)
            def notify(value, msg): print(msg, flush=True)
            last = 0.0
            def tick(item):
                nonlocal last
                now = time.monotonic()
                if now-last < 10: return
                last = now
                pct, size = chat_progress(work/'activity.live_chat.json.part', float(info['duration']))
                print(f'Chat replay: ~{pct:.1f}% of stream timeline; {size/1048576:.1f} MiB' if pct is not None else f'Chat replay still downloading ({size/1048576:.1f} MiB so far)...', flush=True)
            opts = dict(compat_opts={'no-certifi'}, quiet=True, logger=log, noprogress=True, noplaylist=True, socket_timeout=30, retries=0 if strict_access else 1, extractor_retries=0 if strict_access else 1, fragment_retries=0 if strict_access else 1, ignore_no_formats_error=True, outtmpl=str(work/'unused.%(ext)s'), paths={'home':str(work)}, progress_hooks=[tick], skip_download=True)
            print('Retrieving replay metadata (no video download)...', flush=True)
            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(yt.watch(vid), download=False)
                yt.validate_info(info, vid)
                if strict_access and any(k.split(':')[-1] in ('access_restricted','rate_limited','http_forbidden') for k in log.events):
                    raise ValueError('provider access restricted')
                if strict_access and os.environ.get('STREAMCUT_CHECK_TRACKS')=='1':
                    mode=review_formats(info,lang or yt.original_language(info))
                    print('Review formats advertised ('+mode+'). Later access may change.',flush=True)
                diag['available'] = dict(heatmap_points=len(info.get('heatmap') or []), chapters=len(info.get('chapters') or []), creator_caption_languages=sorted(k for k in (info.get('subtitles') or {}) if k!='live_chat'), auto_caption_languages=sorted(info.get('automatic_captions') or {}), replay_chat=bool((info.get('subtitles') or {}).get('live_chat')), video_formats=len(info.get('formats') or []))
                diag['stage']='signals'
                if refresh_captions or (prior and not refresh and not skip_chat): yt.validate_duration(prior['duration'], float(info['duration']))
                signals = yt.get_signals(ydl, info, vid, lang, work, notify, include_chat=False, **({'strict_access':True} if strict_access else {}))
                if refresh_captions:
                    signals['chat']=prior.get('chat',{})
                    if 'chat_collection' in prior:signals['chat_collection']=prior['chat_collection']
                    # A failed caption refresh must not erase useful older captions.
                    if not signals['words']:
                        signals['words']=prior['words']; signals['caption']=prior['caption']
                        signals['warnings'].append('Caption refresh failed; retained previous captions.')
                        diag['requested_language'] = prior_report.get('requested_language', 'unknown')
                        diag['schema'] = prior_report.get('schema', 2)
                    elif yt.fragmented_words(signals['words']) and not yt.fragmented_words(prior['words']) and prior['words']:
                        signals['words']=prior['words']; signals['caption']=prior['caption']
                        signals['warnings'].append('Refresh returned fragmented captions; retained previous cleaner captions.')
                        diag['requested_language'] = prior_report.get('requested_language', 'unknown')
                        diag['schema'] = prior_report.get('schema', 2)
                    if not signals['heat']: signals['heat']=prior.get('heat',[])
                if not strict_access or not any(k.split(':')[-1] in ('access_restricted','rate_limited','http_forbidden') for k in log.events):
                    supplementary(yt,ydl,info,signals,lang,work,notify,prior,strict_access=strict_access)
                diag['supplementary_tokens']=len(signals.get('alternative',{}).get('words',[]))
                # Save captions and visual evidence before beginning optional large chat collection.
                interim = diag | dict(status='partial',stage='visuals_pending',retrieved=yt.status(signals))
                archive(out,vid,interim,signals,'_partial')
                if after_signals is not None:
                    if not signals.get('access_error') and not any(k.split(':')[-1] in ('access_restricted','rate_limited','http_forbidden') for k in log.events):
                        try: after_signals(ydl,info)
                        except Exception as exc: diag['visual_callback_error']=type(exc).__name__
                    else: diag['visual_callback_error']='provider_access_refused'
                blocked = bool(signals.get('access_error')) or bool(diag.get('visual_callback_error')) or any(k.split(':')[-1] in ('access_restricted','rate_limited','http_forbidden') for k in log.events)
                if not (skip_chat or refresh_captions or blocked):
                    interim = diag | dict(status='partial',stage='chat_pending',retrieved=yt.status(signals))
                    archive(out,vid,interim,signals,'_partial')
                    chat_result=yt.get_signals(ydl,info,vid,lang,work,notify,include_captions=False,strict_access=strict_access)
                    signals['chat']=chat_result['chat']; signals['warnings']+=chat_result['warnings']
                    if 'chat_collection' in chat_result: signals['chat_collection']=chat_result['chat_collection']
                    if chat_result.get('access_error'): signals['access_error']=chat_result['access_error']
                diag['retrieved'] = yt.status(signals)
                diag['warnings'] = signals['warnings']
                diag['status'] = 'success' if signals['heat'] or signals['chat'] or signals['words'] else 'metadata_only'
                if (skip_chat or diag['available']['replay_chat'] and not signals['chat'] or signals.get('chat_collection',{}).get('status') == 'partial'):diag['status']='partial'
                diag['quick_profile_complete'] = bool(skip_chat and not blocked and (signals['heat'] or signals['words'] or signals.get('alternative',{}).get('words')) and not signals.get('access_error'))
                if 'chat_collection' in signals: diag['chat_collection']=signals['chat_collection']
                diag['stage']='complete'
                if signals.get('access_error'):
                    diag['error_category']=signals['access_error'];diag['status']='partial'
    except KeyboardInterrupt:
        diag['status']='partial' if signals else 'failed';diag['error_category']='interrupted'
    except Exception as exc:
        category = classify(exc)
        if diag['stage']=='metadata':
            record_failure(log,exc,diag)
            diag['metadata_reason'] = category
            category = failure_category(category, log.events)
        diag['error_category'] = category
        diag['error_type'] = type(exc).__name__
        print('Collection stopped: ' + MESSAGES.get(category, category), flush=True)
    diag['provider_events'] = dict(log.events)
    suffix = '' if diag['status']=='success' else '_partial' if signals is not None else '_diagnostic'
    # Never overwrite a previous successful full collection with partial results.
    path = archive(out, vid, diag, signals, suffix)
    if suffix=='': (out/f'StreamCut_Signals_{vid}_partial.zip').unlink(missing_ok=True)
    print('Collection status: ' + diag['status'], flush=True)
    if signals is not None:
        print(f"Replay points: {len(signals['heat'])} | Caption tokens: {len(signals['words'])} | Chat bins: {len(signals['chat'])}", flush=True)
    print(f'Upload this file to ChatGPT:\n{path}', flush=True)
    return 0 if signals is not None else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('url', nargs='?')
    p.add_argument('--interactive', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--lang', default='', help='Optional two-letter original caption language')
    p.add_argument('--output', type=Path, default=ROOT / 'Results')
    p.add_argument('--skip-chat', action='store_true', help='Collect quick signals only; no chat download')
    p.add_argument('--refresh', action='store_true', help='Recollect rather than reuse a successful ZIP')
    p.add_argument('--refresh-captions', action='store_true', help='Refresh captions and retain chat from existing ZIP')
    p.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.url is None:
        args.url = (input('Paste a YouTube replay URL (Enter for the Bahamas test): ').strip() if args.interactive else '') or DEFAULT_URL
    if args.refresh_captions and args.skip_chat:
        p.error('--refresh-captions already skips downloading chat.')
    if not re.fullmatch(r'[a-z]{2}|', args.lang):
        p.error('Use a two-letter language code.')
    if args.worker:
        return collect(args.url, args.lang, args.output.resolve(), skip_chat=args.skip_chat, refresh=args.refresh, refresh_captions=args.refresh_captions)
    print('StreamCut replay signal collector. Only use recordings you have permission to analyse and share. No video/audio download or sign-in. Upload includes timed transcript text if available, plus aggregated chat and replay statistics.', flush=True)
    try:
        py = bootstrap()
    except (OSError, subprocess.CalledProcessError):
        print('Package setup failed. Send the visible setup error; no collection was attempted.', flush=True)
        return 1
    flags=[flag for value,flag in [(args.skip_chat,'--skip-chat'),(args.refresh,'--refresh'),(args.refresh_captions,'--refresh-captions')] if value]
    return subprocess.call([str(py), str(Path(__file__).resolve()), args.url, '--lang', args.lang, '--output', str(args.output.resolve()), '--worker', *flags])

if __name__ == '__main__':
    raise SystemExit(main())
