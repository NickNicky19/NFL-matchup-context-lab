"""Authenticate first Git persistence and detect removal, amendments, or post-deadline seals."""
from __future__ import annotations

from datetime import timedelta
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.error import HTTPError

from . import sources
from .evaluate import instant
from .selection_freeze import LAB, REG_PATH, REG_SHA, REGISTERED_COMMIT, encoded, load, utc

REPO='NickNicky19/NFL-matchup-context-lab'
API='https://api.github.com/repos/'+REPO


def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args])


def verified_history(root,rel):
    """A deletion followed by restoration also violates the immutability contract."""
    rel=Path(rel).as_posix()
    commits=git(root,'log','--reverse','--full-history','--format=%H','--',rel).decode().split()
    if not commits:
        return None
    blob=None
    for commit in commits:
        entry=git(root,'ls-tree',commit,'--',rel).split()
        if not entry or entry[1]!=b'blob':
            raise ValueError(f'Removed immutable Git evidence: {rel}')
        current=entry[2].decode()
        if blob and current!=blob:
            raise ValueError(f'Immutable Git evidence changed: {rel}')
        blob=current
    file=Path(root)/rel
    if not file.is_file() or sources.git_blob(file.read_bytes())!=blob:
        raise ValueError(f'Working copy disagrees with immutable Git evidence: {rel}')
    at=git(root,'show','-s','--format=%cI',commits[0]).decode().strip()
    return {'commit':commits[0],'committed_at':at,'blob':blob}


def check_ledger(root):
    if git(root,'rev-parse','--is-shallow-repository').strip()==b'true':
        raise ValueError('Complete Git history is required to authenticate first selection persistence')
    reg=verified_history(root,REG_PATH)
    if not reg or reg['commit']!=REGISTERED_COMMIT or hashlib.sha256(git(root,'show',REGISTERED_COMMIT+':'+REG_PATH)).hexdigest()!=REG_SHA:
        raise ValueError('Registration has no authentic immutable Git history')
    # Read the append-only path history once, including every grade clock. A delete/restore
    # sequence would otherwise be indistinguishable from an unchanged HEAD blob.
    changed=git(root,'log','--full-history','--no-renames','--diff-filter=DMT','--format=','--name-only','--','releases/selections').decode().split()
    if changed:
        raise ValueError(f'Previously committed selection evidence was removed or changed: {changed[0]}')
    for entry in git(root,'ls-tree','-r','HEAD','--','releases/selections').decode().splitlines():
        fields,name=entry.split('\t',1)
        mode,kind,blob=fields.split()
        file=root/name
        if kind!='blob' or mode!='100644' or not file.is_file() or sources.git_blob(file.read_bytes())!=blob:
            raise ValueError(f'Working copy disagrees with immutable selection evidence: {name}')
    return reg


def http_json(url):
    return json.loads(sources.read_url(url))


def observe_remote(root,sha,now,fetch=http_json):
    """GitHub-created push-run times can independently establish availability before a later audit."""
    runs=fetch(f'{API}/actions/runs?head_sha={sha}&event=push&per_page=100')['workflow_runs']
    candidates=[r for r in runs if r['head_sha']==sha and r['event']=='push' and r['head_branch']=='main' and
                r.get('repository',{}).get('full_name')==REPO]
    if candidates:
        run=min(candidates,key=lambda r:instant(r['created_at']))
        return {'kind':'GitHub push event observed on main','available_at':run['created_at'],
                'evidence_url':run['html_url'],'run_id':run['id']}
    head=fetch(f'{API}/git/ref/heads/main')['object']['sha']
    if head!=sha:
        compare=fetch(f'{API}/compare/{sha}...{head}?per_page=1')
        if compare.get('merge_base_commit',{}).get('sha')!=sha or compare.get('status') not in ('ahead','identical'):
            return None
    return {'kind':'First Lab readback of commit reachable from GitHub main','available_at':now,
            'evidence_url':f'{LAB}/commit/{sha}','observed_main':head}


def witness(root,folder,write_folder,seal,registration,*,fetch=http_json,clock=utc):
    """Return a grade gate. Pending, late or uncorroborated Git origins cannot enter statistical grading."""
    first=verified_history(root,folder.relative_to(root)/'freeze.json')
    original=Path('releases')/str(seal['season'])/f"w{seal['week']:02}"/seal['source_revision']/'origin.json'
    board=verified_history(root,original)
    if not first or not board:
        return {'state':'PENDING_FIRST_GIT','first_git_at':None}
    board_receipt=load(root/original)
    expected=(seal['source_revision'],seal['board_blob'],seal['source_issued_at'],seal['first_lab_board_observation'])
    actual=tuple(board_receipt[k] for k in ('revision','board_blob','issued_at','first_captured_at'))
    if actual!=expected:
        raise ValueError('Selection seal conflicts with the authenticated first board observation')
    if instant(registration['committed_at'])>instant(seal['created_at']):
        raise ValueError('Public registration occurred after selection creation')
    # Git commit clocks have integral-second precision.
    if instant(first['committed_at'])+timedelta(seconds=1)<=instant(seal['persisted_at']):
        raise ValueError('First selection Git commit predates stated local persistence')
    if instant(board['committed_at'])+timedelta(seconds=1)<=instant(seal['first_lab_board_observation']):
        raise ValueError('Original board Git commit predates its observation')
    path=folder/'first_git.json'
    writing=write_folder/'first_git.json'
    stored=next((p for p in (path,writing) if p.is_file()),None)
    proof=load(stored) if stored else None
    if proof:
        if (proof.get('freeze_git'),proof.get('board_git'),proof.get('registration_git'))!=(first,board,registration):
            raise ValueError('Stored persistence corroboration conflicts with Git history')
    else:
        try:
            public=observe_remote(root,first['commit'],clock(),fetch)
        except HTTPError as e:
            if e.code not in (404,409,422):
                raise
            public=None
        if public is None:
            return {'state':'PENDING_GITHUB_AVAILABILITY','first_git_at':first['committed_at']}
        proof={'schema':'selection-first-git-v1','freeze_git':first,'board_git':board,'registration_git':registration,
               'public_persistence':public,'witnessed_at':clock()}
        sources.immutable_write(writing,encoded(proof))
    available=instant(proof['public_persistence']['available_at'])
    if available+timedelta(seconds=1)<=instant(first['committed_at']) or available>instant(proof['witnessed_at']):
        raise ValueError('GitHub witness clock disagrees with Git or collection')
    persisted=max(instant(first['committed_at']),instant(board['committed_at']),instant(proof['public_persistence']['available_at']))
    return {'state':'VERIFIED_PRE_SLATE' if persisted<instant(seal['slate_deadline']) else 'LATE_GIT_EVIDENCE',
            'first_git_at':first['committed_at'],'first_git_commit':first['commit'],
            'public_persistence_at':proof['public_persistence']['available_at'],
            'persistence_evidence_url':proof['public_persistence']['evidence_url']}
