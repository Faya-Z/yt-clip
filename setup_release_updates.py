"""Publish the committed RC5 source only to a dedicated fast-forward release branch."""
from pathlib import Path
import sys
from update_streamcut import ROOT, REMOTE, RELEASE_BRANCH, BRANCH, git, out, idle, validate_tree, UpdateError

TEST_BRANCH='streamcut-test-v90rc8'
TRANSLATION_BRANCH='streamcut-test-v90rc7'
DESCRIPTION_BRANCH='streamcut-test-v90rc6'
MAINTENANCE_BRANCH='streamcut-test-v90rc51'
PREVIOUS_TEST_BRANCH='streamcut-test-v90rc5'

def setup(root=ROOT,remote=REMOTE):
    root=Path(root).resolve()
    if not (root/'.git').is_dir() or Path(out(root,'rev-parse','--show-toplevel')).resolve()!=root:
        raise UpdateError('Run this from the installed StreamCut Git folder.')
    origin=out(root,'remote','get-url','origin')
    if not (origin==remote or (remote==REMOTE and origin.lower().removesuffix('.git')==remote.lower().removesuffix('.git'))):
        raise UpdateError('Unexpected origin. No files published.')
    with idle(root):
        branch=out(root,'branch','--show-current');head=out(root,'rev-parse','HEAD')
        if branch not in (TEST_BRANCH,TRANSLATION_BRANCH,DESCRIPTION_BRANCH,MAINTENANCE_BRANCH,PREVIOUS_TEST_BRANCH,RELEASE_BRANCH):raise UpdateError('Install RC5, RC5.1, RC6, RC7 or RC8 first; no files published.')
        if out(root,'status','--porcelain','--untracked-files=no'):
            raise UpdateError('Tracked changes exist. No files published.')
        if any((root/'.git'/name).exists() for name in ('MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD','rebase-merge','rebase-apply','sequencer')):
            raise UpdateError('Another Git operation is in progress.')
        # Check the committed source history since the original production checkout.
        base=out(root,'merge-base',BRANCH,head)
        for commit in [base,*out(root,'rev-list',base+'..'+head).splitlines()]:validate_tree(root,commit)
        ref='refs/heads/'+RELEASE_BRANCH
        existing=out(root,'ls-remote','--heads','origin',ref)
        if existing and existing.split()[0]!=head:
            raise UpdateError('A different release already exists on GitHub. No overwrite; ask for help.')
        local=git(root,'rev-parse','--verify',ref,check=False).stdout.strip()
        if local and local!=head:raise UpdateError('A different local release branch exists. No overwrite.')
        if not existing:
            # Publish only the verified committed ref, not any local working files.
            result=git(root,'push','origin','HEAD:'+ref,timeout=120,check=False)
            if result.returncode:raise UpdateError('GitHub push failed. Check GitHub sign-in/write permission. '+result.stderr[:350])
        if out(root,'ls-remote','--heads','origin',ref).split()[0]!=head:raise UpdateError('Remote release verification failed.')
        if branch!=RELEASE_BRANCH:
            git(root,'switch','--no-overwrite-ignore',RELEASE_BRANCH) if local else git(root,'switch','--no-overwrite-ignore','-c',RELEASE_BRANCH)
        git(root,'fetch','--no-tags','origin',ref+':refs/remotes/origin/'+RELEASE_BRANCH)
        git(root,'branch','--set-upstream-to=origin/'+RELEASE_BRANCH,RELEASE_BRANCH)
        print('Automatic release updates enabled: '+head[:10]+'. Start StreamCut normally. No runtime files published.')

if __name__=='__main__':
    try:setup()
    except (UpdateError,OSError,ValueError,IndexError) as exc:
        print('Setup stopped: '+str(exc));sys.exit(1)
