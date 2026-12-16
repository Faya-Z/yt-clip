"""Fast-forward source updater with local-only backups of tracked changes."""
from __future__ import annotations
import argparse, contextlib, os, subprocess, sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
REMOTE = 'https://github.com/Faya-Z/yt-clip.git'
BRANCH = 'streamcut-web'
RELEASE_BRANCH = 'streamcut-release'
REF = 'refs/heads/' + BRANCH
TRACK = 'refs/remotes/origin/' + BRANCH

class UpdateError(Exception): pass
class Busy(UpdateError): pass

def git(root, *args, timeout=45, check=True):
    # Never inherit a caller's alternate repository/index/worktree.
    env = os.environ.copy()
    for k in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_COMMON_DIR','GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES'):
        env.pop(k, None)
    env['GIT_TERMINAL_PROMPT'] = '0'
    try:
        p = subprocess.run(['git','-C',str(root),*args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError('Git unavailable or operation timed out.') from exc
    if check and p.returncode:
        raise UpdateError('Git command failed: ' + args[0])
    return p

def out(root,*args): return git(root,*args).stdout.strip()

@contextlib.contextmanager
def idle(root):
    # Same lock file/protocol as the web server. Never update a running server.
    runtime=root/'Web_Runtime';runtime.mkdir(exist_ok=True)
    with (runtime/'.job.lock').open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0: f.write(b'0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc: raise Busy('StreamCut is already running. Stop it from the dashboard before updating.') from exc
        try: yield
        finally:
            f.seek(0)
            if os.name=='nt': msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(f,fcntl.LOCK_UN)

def source_path(s):
    p=PurePosixPath(s)
    if p.is_absolute() or '\\' in s or any(x in ('.','..') or ':' in x for x in p.parts):return False
    if len(p.parts)==1:
        return s in ('.gitignore','.gitattributes','README.md','requirements-web.txt','StreamCut-editorial-specification.md','StreamCut-development-checkpoint.md','StreamCut-v7.9-Halloween-benchmark.json') or p.suffix in ('.py','.bat')
    return len(p.parts)==2 and p.parts[0] in ('Collector_V4','StreamCut','web') and p.suffix in ('.py','.in','.html','.js','.css')

def validate_tree(root,ref):
    raw=git(root,'ls-tree','-rz','--full-tree',ref).stdout
    seen=set()
    for entry in raw.split('\0'):
        if not entry:continue
        meta,path=entry.split('\t',1)
        if meta.split()[0] not in ('100644','100755') or not source_path(path) or path.casefold() in seen:
            raise UpdateError('Remote contains an unexpected or unsafe source path. Update refused.')
        seen.add(path.casefold())
    for required in ('web_app.py','launch_streamcut_local.bat','start_streamcut.bat','update_streamcut.py'):
        if required not in seen:raise UpdateError('Remote missing required application source.')

def paths(root,*args):
    return {s for s in git(root,*args).stdout.split('\0') if s}


def backup_changes(root,old,target,*,repair=False):
    """Stash tracked source edits only. Never stash or clean runtime files."""
    if not out(root,'status','--porcelain','--untracked-files=no'):return None
    old_paths=paths(root,'ls-tree','-r','--name-only','-z',old)
    target_paths=paths(root,'ls-tree','-r','--name-only','-z',target)
    index_paths=paths(root,'ls-files','-z')
    if not index_paths <= old_paths|target_paths or any(not source_path(p) for p in index_paths):
        raise UpdateError('Unexpected staged files. Review git status; no files backed up or overwritten.')
    if out(root,'ls-files','-u') or any((root/'.git'/name).exists() for name in ('MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD','rebase-merge','rebase-apply','sequencer')):
        raise UpdateError('Another Git operation is in progress. No files overwritten.')
    changed=paths(root,'diff','--name-only','--no-renames','-z',old)|paths(root,'diff','--cached','--name-only','--no-renames','-z',old)
    if not changed <= old_paths|target_paths:raise UpdateError('Unexpected local changes. No files overwritten.')
    if not repair and any(p.casefold()=='start_streamcut.bat' for p in changed):
        raise UpdateError('The running startup batch file has local changes. Use the one-time standalone updater repair; no files overwritten.')
    # A stash can restore a staged deletion. Refuse collisions even if ignored.
    check=old_paths|target_paths
    conflicts=[p for p in check-index_paths if (root/p).exists() or (root/p).is_symlink()]
    if conflicts:raise UpdateError('Untracked file conflicts with an application source path: '+sorted(conflicts)[0]+'. No files overwritten.')
    previous=git(root,'rev-parse','--verify','refs/stash',check=False).stdout.strip()
    print('Backing up local tracked source changes (local Git stash only): '+', '.join(sorted(changed)),flush=True)
    git(root,'-c','user.name=StreamCut updater','-c','user.email=streamcut@localhost','stash','push','-m','StreamCut automatic source backup before '+target[:10])
    saved=out(root,'rev-parse','--verify','refs/stash')
    if not saved or saved==previous or out(root,'status','--porcelain','--untracked-files=no'):
        raise UpdateError('Source backup could not be verified. Update stopped; inspect git status and git stash list.')
    print('Local source backup saved: '+saved+' (git stash list). Not reapplied automatically.',flush=True)
    return saved


def update(root=ROOT, remote=REMOTE,*,repair=False):
    root=Path(root).resolve()
    if not (root/'.git').is_dir():
        print('Git updates not set up; starting installed version. Run Setup_Git_Updates.bat once.')
        return 0
    with idle(root):
        branch=out(root,'branch','--show-current')
        origin=out(root,'remote','get-url','origin')
        remote_ok=origin==remote or (remote==REMOTE and origin.lower().removesuffix('.git')==remote.lower().removesuffix('.git'))
        if Path(out(root,'rev-parse','--show-toplevel')).resolve()!=root or branch not in (BRANCH,RELEASE_BRANCH) or not remote_ok:
            print('Update skipped: unexpected repository, branch or remote. Starting installed version.')
            return 0
        old=out(root,'rev-parse','HEAD')
        ref='refs/heads/'+branch;track='refs/remotes/origin/'+branch
        try: git(root,'fetch','--no-tags','origin',ref+':'+track)
        except UpdateError:
            print('Update check unavailable (offline, GitHub unavailable, or branch not published). Starting installed version.')
            return 0
        target=out(root,'rev-parse',track)
        if old==target:
            print('StreamCut is up to date ('+old[:10]+').');return 0
        if git(root,'merge-base','--is-ancestor',old,target,check=False).returncode:
            print('Update skipped: non-fast-forward history. No reset or forced update.');return 0
        try:
            validate_tree(root,old)
            validate_tree(root,target)
            changes=git(root,'diff','--name-only','-z','--no-renames',old,target).stdout.split('\0')
            if not repair and any(p.casefold()=='start_streamcut.bat' for p in changes):
                raise UpdateError('Launcher changes require a manual update; existing launcher is running.')
            if any(not source_path(p) for p in changes if p):raise UpdateError('Unexpected changed path. Update refused.')
        except UpdateError as exc:
            print(str(exc));return 0
        backup=backup_changes(root,old,target,repair=repair)
        try:git(root,'merge','--ff-only','--no-edit','--no-overwrite-ignore',track)
        except UpdateError:
            if out(root,'rev-parse','HEAD')==old and not out(root,'status','--porcelain','--untracked-files=no'):
                print('Update could not be applied. Starting installed version.'+(' Local source edits are backed up in Git.' if backup else ''));return 0
            raise UpdateError('Update interrupted; source state needs inspection. Not launching.')
        if out(root,'rev-parse','HEAD')!=target:raise UpdateError('Update verification failed. Not launching.')
        print('StreamCut updated: '+old[:10]+' -> '+target[:10]);return 0

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--repair-root',type=Path,help='Run standalone with StreamCut closed; permits replacing the startup batch file.');args=ap.parse_args()
    try:sys.exit(update(args.repair_root or ROOT,repair=args.repair_root is not None))
    except (UpdateError,OSError,ValueError) as exc:
        print('Update stopped: '+str(exc));sys.exit(1)
