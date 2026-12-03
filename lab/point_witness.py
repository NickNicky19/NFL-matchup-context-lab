"""Bind a first point origin to an independent GitHub availability clock on the Lab's main branch."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError

from . import origin_audit, selection_git, sources
from .evaluate import instant


def path_for(receipt):
    return Path('point-witness')/str(receipt['season'])/f"w{receipt['week']:02}"/(sources.immutable_revision(receipt['revision'])+'.json')


def verify_proof(proof, receipt, root=None):
    anchor = receipt['first_lab_persistence']
    if not anchor or any(proof.get(k)!=receipt[k] for k in ('revision','canonical_origin_sha256','first_captured_at')):
        raise ValueError('GitHub witness is bound to a different forecast')
    if proof['schema']!='lab-point-github-witness-v1' or proof['lab_commit']!=anchor['commit']:
        raise ValueError('GitHub witness disagrees with first Lab commit')
    observed=instant(proof['available_at'])
    if observed<instant(receipt['first_captured_at']) or observed<instant(anchor['git_committed_at']):
        raise ValueError('GitHub availability contradicts first capture or first commit')
    if proof['kind']=='GitHub push event observed on main':
        path=f"https://github.com/{selection_git.REPO}/actions/runs/"
        if not proof['evidence_url'].startswith(path) or not proof['evidence_url'][len(path):].isdecimal():
            raise ValueError('Invalid GitHub event witness')
    elif proof['kind']=='First Lab readback of commit reachable from GitHub main':
        if proof['evidence_url']!=f"https://github.com/{selection_git.REPO}/commit/{anchor['commit']}":
            raise ValueError('Wrong GitHub main readback evidence URL')
        head=sources.immutable_revision(proof['observed_main'])
        if root is not None:
            result=selection_git.git(root,'merge-base',anchor['commit'],head).decode().strip()
            if result!=anchor['commit']:
                raise ValueError('First Lab commit is outside the witnessed main history')
    else:
        raise ValueError('Unknown independent GitHub witness type')
    return proof


def obtain(root, receipt, now, *, fetch=selection_git.http_json):
    anchor=receipt['first_lab_persistence']
    if not anchor:
        return None
    relative=Path('releases')/path_for(receipt)
    existing=Path(root)/relative
    if existing.exists():
        # A previously published receipt can never be replaced, deleted and recreated, or backdated.
        if not selection_git.verified_history(root,relative):
            raise ValueError('Stored point witness lacks its own first Git record')
        return verify_proof(json.loads(existing.read_bytes()),receipt,root)
    if selection_git.git(root,'log','-1','--format=%H','--',str(relative)).strip():
        raise ValueError('Missing previously published GitHub witness')
    try:
        public=selection_git.observe_remote(root,anchor['commit'],now,fetch)
    except HTTPError as exc:
        if exc.code not in (404,409,422):
            raise
        public=None
    if not public:
        return None
    proof=dict(schema='lab-point-github-witness-v1',lab_commit=anchor['commit'],
               **{k:receipt[k] for k in ('revision','canonical_origin_sha256','first_captured_at')},**public)
    if instant(proof['available_at'])>instant(now):
        raise ValueError('GitHub witness follows the current check')
    return verify_proof(proof,receipt)


def apply(origin, receipt, witness):
    """A local Git date alone cannot admit a point before kickoff."""
    stamp=None
    if witness:
        verify_proof(witness,receipt)
        stamp=instant(witness['available_at'])
    points=[]
    for event,pid,cat,value,kickoff,scope in origin['points']:
        if scope==origin_audit.OBSERVED and (stamp is None or stamp>=instant(kickoff)):
            scope=origin_audit.HELD
        points.append([event,pid,cat,value,kickoff,scope])
    return dict(origin,points=points),dict(receipt,grading_scopes=dict(Counter(r[-1] for r in points)),
        grading_points_sha256=hashlib.sha256(origin_audit.encode(points)).hexdigest(),
        github_persistence_at=witness['available_at'] if witness else None,
        github_evidence_url=witness['evidence_url'] if witness else None)
