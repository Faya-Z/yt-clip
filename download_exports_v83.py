"""Local, verified delivery of finished MP4s. Job archives remain authoritative."""
from pathlib import Path
import os, re, shutil, tempfile, subprocess, unicodedata
import review_v73 as review

NAME = re.compile(r'[A-Za-z0-9_-]{11}(?:-[A-Za-z0-9_-]{1,40})?_page_[0-9]{3,4}_c[0-9]{3,6}_(?:720|1080)p_([a-f0-9]{12})\.mp4\Z')

def default_folder():
    # Respect redirected Windows Downloads (including OneDrive) rather than guessing.
    if os.name == 'nt':
        import ctypes, uuid
        from ctypes import wintypes
        guid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID('374DE290-123F-4565-9164-39C4925E467B').bytes_le)
        ptr = ctypes.c_wchar_p()
        try:
            fn = ctypes.windll.shell32.SHGetKnownFolderPath
            fn.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            fn.restype = ctypes.c_long
            if fn(ctypes.byref(guid), 0, None, ctypes.byref(ptr)) == 0 and ptr.value:
                return Path(ptr.value) / 'StreamCut'
        except (OSError,AttributeError): pass
        finally:
            if ptr: ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(ptr, ctypes.c_void_p))
    return Path.home() / 'Downloads' / 'StreamCut'

def preference_file(root):
    return Path(root) / 'Web_Runtime' / 'download_preferences.json'

def folder(root):
    try:
        data = review.read(preference_file(root))
        if data.get('schema') == 1 and isinstance(data.get('folder'),str):
            p = Path(data['folder'])
            if p.is_absolute(): return p
    except (OSError,ValueError,TypeError,AttributeError): pass
    return default_folder()

def set_folder(root, value):
    if not isinstance(value,str) or len(value)>2048: raise ValueError('Choose an absolute local folder path.')
    value = value.strip().strip('"')
    p = Path(value).expanduser() if value else default_folder()
    if not p.is_absolute(): raise ValueError('Choose an absolute local folder path.')
    # Explicit custom choice must already exist. Default may be created on export.
    if value and not p.is_dir(): raise ValueError('Create the destination folder first, then enter its full path.')
    review.cloud.atomic_json(preference_file(root),dict(schema=1,folder=str(p) if value else None))
    return str(p)

def short_stem(title):
    # Event description, not a sensational headline. No emoji or internal IDs.
    text=unicodedata.normalize('NFKD',str(title)).encode('ascii','ignore').decode().lower()
    text=re.sub(r"\bspider[- ]man\b","spiderman",text)
    text=re.sub(r"\bspeed['’]s\b","speed",text)
    text=re.sub(r"['’]",'',text)
    words=re.findall(r'[a-z0-9]+',text)
    words=[w for w in words if w not in {'a','an','the','and','with','of','at','on','in','to','for','fuck','fucking','shit','bitch','cunt','asshole'}]
    stem='_'.join(words[:6])[:75].rstrip('_') or 'streamcut_clip'
    if stem.upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}:stem='clip_'+stem
    return stem

def event_stem(source):
    match=re.search(r'_(page_[0-9]{3,4})_(c[0-9]{3,6})_(?:720|1080)p_',source.name)
    try:
        _,_,clip=review.lookup(source.parent.parent,*match.groups())
        return short_stem(clip.get('title') or 'streamcut_clip')
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return 'streamcut_clip'

def check_copy(path,digest,size):
    # Reopen after all write handles have closed; no second encode.
    if path.is_symlink() or not path.is_file() or path.stat().st_size!=size or review.batch.sha(path)!=digest:
        raise ValueError('Delivered copy failed verification.')
    return path

def save(root, source, digest, *, destination=None):
    source = Path(source)
    if not NAME.fullmatch(source.name) or not digest.startswith(NAME.fullmatch(source.name)[1]): raise ValueError('Invalid archived export name.')
    if source.is_symlink() or not source.is_file() or review.batch.sha(source)!=digest: raise ValueError('Archived export failed verification.')
    out = Path(destination) if destination is not None else folder(root)
    out.mkdir(parents=True,exist_ok=True)
    size=source.stat().st_size
    # Preserve any identical previous-version Downloads copy instead of duplicating it.
    legacy=out/source.name
    if legacy.is_file() and not legacy.is_symlink() and review.batch.sha(legacy)==digest:return check_copy(legacy,digest,size)
    stem=event_stem(source)
    for n in range(1000):
        target=out/(stem+('' if n==0 else f'_{n+1}')+'.mp4')
        if target.exists() or target.is_symlink():
            if not target.is_symlink() and target.is_file() and review.batch.sha(target)==digest:return check_copy(target,digest,size)
            continue
        fd,tmp=tempfile.mkstemp(prefix='.streamcut-',suffix='.tmp',dir=out)
        try:
            with os.fdopen(fd,'wb') as f,source.open('rb') as inp:
                shutil.copyfileobj(inp,f,1024*1024);f.flush();os.fsync(f.fileno())
            check_copy(Path(tmp),digest,size)
            try:
                if os.name=='nt':review.cloud.retry_file_lock(os.rename,tmp,target)
                else:os.link(tmp,target)
            except FileExistsError:continue
            return review.cloud.retry_file_lock(check_copy,target,digest,size)
        finally:
            try:review.cloud.retry_file_lock(Path(tmp).unlink,missing_ok=True)
            except OSError:pass
    raise ValueError('Too many files with the same export name.')

def archived(job, name):
    if not isinstance(name,str) or not NAME.fullmatch(name) or not name.startswith(Path(job).name+'_page_'): raise ValueError('Unknown archived export.')
    path=Path(job)/'Exports'/name
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(Path(job).resolve()): raise ValueError('Archived export unavailable.')
    digest=review.batch.sha(path)
    if not digest.startswith(NAME.fullmatch(name)[1]): raise ValueError('Archived export no longer matches its recorded name.')
    return path,digest

def open_folder(root):
    p=folder(root);p.mkdir(parents=True,exist_ok=True)
    if os.name=='nt':os.startfile(str(p))
    else:subprocess.Popen(['xdg-open',str(p)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return str(p)
