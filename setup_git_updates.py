"""Publish only a prebuilt source Git bundle, never the user's working files."""
from pathlib import Path
import subprocess, sys
from update_streamcut import ROOT, REMOTE, BRANCH, REF, TRACK, git, out, idle, validate_tree, UpdateError

BUNDLE='StreamCut_Source_Seed.bundle'

def setup(root=ROOT,remote=REMOTE):
    root=Path(root).resolve();bundle=root/BUNDLE
    if not bundle.is_file():raise UpdateError('Missing source seed bundle. Extract the complete setup ZIP.')
    with idle(root):
        # Read the exact commit already built from the source-only staging directory.
        heads=out(root,'bundle','list-heads',str(bundle),REF).splitlines()
        if len(heads)!=1 or heads[0].split()[-1]!=REF:raise UpdateError('Invalid seed branch.')
        seed=heads[0].split()[0]
        if not (root/'.git').exists():
            # Refuse nesting in an unrelated parent repository.
            if git(root,'rev-parse','--show-toplevel',check=False).returncode==0:raise UpdateError('This folder is already inside another Git repository. Use a separate app folder.')
            git(root,'init','-b','streamcut-bootstrap')
            git(root,'config','core.autocrlf','false');git(root,'config','core.filemode','false')
            git(root,'fetch',str(bundle),REF+':'+REF)
            git(root,'symbolic-ref','HEAD',REF)
            # Index only: never use --hard or clean, never overwrite runtime files.
            git(root,'reset','--mixed',seed)
            git(root,'remote','add','origin',remote)
        if not (root/'.git').is_dir() or Path(out(root,'rev-parse','--show-toplevel')).resolve()!=root or out(root,'branch','--show-current')!=BRANCH or out(root,'remote','get-url','origin')!=remote or out(root,'rev-parse','HEAD')!=seed:
            raise UpdateError('Existing Git checkout does not match the supplied seed. Nothing will be pushed.')
        validate_tree(root,seed)
        if out(root,'status','--porcelain','--untracked-files=no'):
            raise UpdateError('Installed source differs from the seed. No push. Check local changes first.')
        # No git add here. Only the prebuilt immutable commit can be sent.
        existing=out(root,'ls-remote','--heads','origin',REF)
        if existing and existing.split()[0]!=seed:raise UpdateError('Remote branch already contains another version. No overwrite.')
        print('Publishing source-only commit '+seed[:12]+'; authenticate using GitHub/Git Credential Manager if prompted.',flush=True)
        # Interactive credentials are permitted for the explicit one-time push only.
        p=subprocess.run(['git','-C',str(root),'push','-u','origin',REF+':'+REF],timeout=300)
        if p.returncode:raise UpdateError('GitHub push failed. Check GitHub authentication and rerun setup.')
        print('Git updates enabled. Start_StreamCut.bat will check for new source commits before launch.')
        return seed

if __name__=='__main__':
    try:setup()
    except (UpdateError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        print('Setup stopped: '+str(exc));sys.exit(1)
