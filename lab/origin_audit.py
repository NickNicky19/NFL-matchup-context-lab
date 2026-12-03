"""Reopen frozen points from their exact Website board and first Lab Git record."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess

from . import sources
from .evaluate import instant
from .export_history import event_map, identify
from .store import CATEGORIES, finite

COLUMNS = ['event', 'sleeper_id', 'category', 'point', 'kickoff', 'scope']
NUMERIC = set(CATEGORIES) - {'anytime_td', 'fpts'}
HELD = 'UNVERIFIED_PREGAME_PERSISTENCE'
OBSERVED = 'OBSERVED_PREGAME'
ARCHIVE_FIELDS = {'schema_version','season','week','model','revision','board_blob','source_url',
                  'issued_at','first_captured_at','columns','points'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate field in frozen evidence')
        result[key] = value
    return result


def parse(raw):
    def invalid(value):
        raise ValueError('Non-finite number in frozen evidence')
    return json.loads(raw,object_pairs_hook=unique_fields,parse_constant=invalid)


def clock(value):
    require(isinstance(value,str),'Evidence clock must be an offset-qualified timestamp')
    return instant(value)


def git(root, *args):
    completed = subprocess.run(['git','-C',str(root),*args],capture_output=True)
    require(completed.returncode == 0,'Required first-parent Git origin evidence is unavailable')
    return completed.stdout


def check_full_history(root):
    require(git(root,'rev-parse','--is-shallow-repository').strip()==b'false',
            'Full Lab Git history required to verify the first origin')


def persisted_archives(root):
    """Include historical paths even if a later commit or worktree removed a file."""
    root = Path(root)
    check_full_history(root)
    lines = git(root,'log','--first-parent','--no-renames','--format=','--name-only','HEAD','--',
                ':(glob)releases/*/*/*/origin.json').decode().splitlines()
    paths = {root/line for line in lines if line}
    require(all(p.is_file() and not p.is_symlink() for p in paths), 'Missing persisted origin')
    return [p.parent for p in sorted(paths)]


def board_binding(proof, revision):
    require(proof['source_repository']==sources.REPO and proof['revision']==revision,
            'Source manifest repository or revision mismatch')
    sources.immutable_revision(proof['git_tree'])
    matches = [r for r in proof['files'] if r['path']==sources.BOARD_PATH]
    require(len(matches)==1,'Source manifest must bind exactly one numerical board')
    return matches[0]


def same_bytes(raw, desc):
    require(sha(raw)==desc['sha256'] and sources.git_blob(raw)==desc['git_blob']
            and len(raw)==desc['bytes'],'Source board bytes disagree with frozen manifest')


def tree_object(entries):
    """Git orders a subtree as its name followed by a slash."""
    contents = []
    for name, entry in entries:
        mode = entry['mode']
        require(mode in ('040000','100644','100755','120000','160000'),'Invalid upstream tree mode')
        object_id = bytes.fromhex(sources.immutable_revision(entry['sha']))
        key = name.encode()
        contents.append((key + (b'/' if mode=='040000' else b''),
                         mode.lstrip('0').encode()+b' '+key+b'\0'+object_id))
    data = b''.join(value for _, value in sorted(contents))
    return hashlib.sha1(f'tree {len(data)}\0'.encode()+data).hexdigest()


def verify_source_tree(tree, proof, binding):
    """Rebuild the Git tree objects on the actual board path up to the pinned root."""
    require(tree.get('truncated') is False and tree.get('sha')==proof['git_tree'],
            'Incomplete or inconsistent upstream Git tree')
    expected = {sources.BOARD_PATH, 'output/data', 'output', ''}
    children = {path: [] for path in expected if path!=sources.BOARD_PATH}
    objects = {}
    for entry in tree['tree']:
        path = entry['path']
        parent, _, name = path.rpartition('/')
        if parent in children:
            require(name and '/' not in name and '\0' not in name and path not in objects,
                    'Duplicate or invalid upstream tree entry')
            objects[path] = entry
            children[parent].append((name,entry))
    board = objects.get(sources.BOARD_PATH,{})
    require(board.get('type')=='blob' and board.get('mode') in ('100644','100755') and
            board.get('sha')==binding['git_blob'] and board.get('size')==binding['bytes'],
            'Board manifest conflicts with upstream Git tree')
    for path,entries in children.items():
        if path:
            require(objects.get(path,{}).get('mode')=='040000','Board ancestor is not a Git directory')
        expected_hash = objects[path]['sha'] if path else proof['git_tree']
        require(tree_object(entries)==expected_hash, 'Upstream board tree objects fail Git hash verification')


def source_lineage(cache, proof, producer, *, fetch=False):
    revision = sources.immutable_revision(proof['revision'])
    tree_id = sources.immutable_revision(proof['git_tree'])
    cache = Path(cache)/revision
    commit_file, tree_file = cache/'commit.json',cache/f'tree-{tree_id}.json'
    if not commit_file.is_file() and fetch:
        result = parse(sources.read_url(f'{sources.API_ROOT}/git/commits/{revision}'))
        require(result['sha']==revision and result['tree']['sha']==tree_id,'Upstream Git commit mismatch')
        sources.immutable_write(commit_file, json.dumps({'revision':revision,'tree':tree_id,
            'committed_at': result['committer']['date']},sort_keys=True).encode()+b'\n')
    identity = parse(commit_file.read_bytes())
    require(identity['revision']==revision and identity['tree']==tree_id and
            clock(identity['committed_at'])==clock(producer['source_commit_at']),
            'Producer clock or source manifest conflicts with observed upstream Git commit')
    if not tree_file.is_file() and fetch:
        raw = sources.read_url(f'{sources.API_ROOT}/git/trees/{tree_id}?recursive=1')
        verify_source_tree(parse(raw),proof,board_binding(proof,revision))
        sources.immutable_write(tree_file,raw)
    verify_source_tree(parse(tree_file.read_bytes()),proof,board_binding(proof,revision))


def canonical_points(board, collected):
    games = event_map(board['games'])
    model = board['execution_model']['model']
    require(isinstance(model,str) and model.strip(),'Missing model identity')
    rows, seen = [], set()
    for player in board['players']:
        require(type(player['id']) in (str,int) and
                (str(player['id']).isdecimal() or player.get('pos')=='DEF' and player['id']==player.get('team')),
                'Invalid provider player identity')
        record = identify(player,games,board['season'],board['week'])
        event, pid = record['event'], record['player_id']
        require((event,pid) not in seen,'Duplicate source player/event')
        seen.add((event,pid))
        game = games[event]
        categories = set()
        for prop in player.get('props',[]):
            category = prop['key']
            require(isinstance(category,str) and category in CATEGORIES and category not in categories,
                    'Unknown or duplicate source category')
            categories.add(category)
            if category not in NUMERIC or prop.get('adj') is None:
                continue
            require(player.get('reference_model')==model and game.get('reference_model')==model,
                    'Mixed player or event model attribution')
            require(finite(prop['adj']) and finite(prop.get('mf')),'Invalid numerical point or factor')
            kickoff = clock(game['kickoff'])
            early = collected < kickoff
            if early:
                require(game.get('state')=='pre' and game.get('completed') is False,
                        'Started or completed source event contradicts pregame observation')
            rows.append([event,pid,category,prop['adj'],game['kickoff'],OBSERVED if early else 'LATE'])
    require(bool(rows),'Empty source numerical cohort')
    return sorted(rows)


def verify(origin, archive, board_bytes, proof, producer, checked_at, persistence=None):
    revision = sources.immutable_revision(origin['revision'])
    binding = board_binding(proof,revision)
    same_bytes(board_bytes,binding)
    require(set(origin)==ARCHIVE_FIELDS and origin['schema_version']=='lab-observed-point-v1'
            and origin['columns']==COLUMNS,'Unexpected frozen point schema')
    board = parse(board_bytes)
    season, week = board['season'],board['week']
    require(type(season) is int and type(week) is int and season >= 2000 and 1<=week<=18,
            'Invalid board season or week')
    archive = Path(archive)
    require(tuple(archive.parts[-4:])==('releases',str(season),f'w{week:02}',revision),
            'Origin file path conflicts with source season, week or revision')
    source_url = f'https://github.com/{sources.REPO}/blob/{revision}/{sources.BOARD_PATH}'
    expected = dict(season=season,week=week,source_url=source_url,issued_at=board['generated_at'],
                    model=board['execution_model']['model'],board_blob=binding['git_blob'])
    for key, value in expected.items():
        require(encode(origin[key])==encode(value),'Source-bound origin field mismatch: '+key)
    require(producer['source_revision']==revision,'Producer revision mismatch')
    issued, committed, observed, now = map(clock,(origin['issued_at'],producer['source_commit_at'],
                                                  origin['first_captured_at'],checked_at))
    require(issued <= committed <= observed <= now,'Inconsistent source issuance/persistence/first capture clocks')
    require(committed <= clock(producer['upstream_run_at']) <= observed,'Inconsistent producer run clock')
    cutoff = (board.get('history_admission') or {}).get('forecast_cutoff_utc')
    if cutoff is not None:
        require(clock(cutoff)<=issued,'Source feature cutoff follows issuance')
    rows = canonical_points(board,observed)
    require(encode(origin['points'])==encode(rows),
            'Frozen point set, value, identity, kickoff or capture scope differs from source replay')
    anchor = clock(persistence['git_committed_at']) if persistence else None
    if anchor is not None:
        # Git stores whole seconds. An observed microsecond inside that second is consistent.
        require(observed < anchor+timedelta(seconds=1) and anchor <= now,
                'First Lab persistence contradicts observed clocks')
    grading, counts = [], Counter()
    for event,pid,category,point,kickoff,scope in rows:
        # A Git time is truncated to seconds. Only claim pregame if its entire second precedes kickoff.
        admitted = scope
        if scope==OBSERVED and (anchor is None or anchor+timedelta(seconds=1)>clock(kickoff)):
            admitted = HELD
        grading.append([event,pid,category,point,kickoff,admitted])
        counts[admitted] += 1
    receipt = dict(schema_version='lab-point-origin-audit-v1',source_repository=sources.REPO,
        revision=revision,source_url=source_url,source_tree=proof['git_tree'],model=origin['model'],
        board_blob=binding['git_blob'],board_sha256=binding['sha256'],board_bytes=len(board_bytes),
        season=season,week=week,forecast_cutoff=cutoff,issued_at=origin['issued_at'],
        source_committed_at=producer['source_commit_at'],first_captured_at=origin['first_captured_at'],
        first_lab_persistence=persistence,point_count=len(rows),event_count=len({r[0] for r in rows}),
        category_counts=dict(sorted(Counter(r[2] for r in rows).items())),
        recorded_scopes=dict(Counter(r[-1] for r in rows)),grading_scopes=dict(counts),
        canonical_points_sha256=sha(encode(rows)),grading_points_sha256=sha(encode(grading)),
        canonical_origin_sha256=sha(encode(origin)))
    return dict(origin,points=grading),receipt


def validate_new_origin(origin, *, archive, board_bytes, proof, producer, checked_at, cache_root):
    """Validate the new capture before publication; its first Git anchor is still unavailable."""
    require(origin['first_captured_at']==checked_at,'New origin must record the actual capture time')
    source_lineage(cache_root,proof,producer)
    return verify(origin,archive,board_bytes,proof,producer,checked_at)


def historic_bytes(root, rel):
    path = root/rel
    require(path.is_file() and not path.is_symlink(),'Missing immutable source receipt: '+rel)
    return path.read_bytes()


def first_evidence(root, archive):
    check_full_history(root)
    relative = archive.relative_to(root).as_posix()
    rel = relative+'/origin.json'
    commits = git(root,'log','--first-parent','--no-renames','--format=%H','HEAD','--',relative).decode().splitlines()
    require(bool(commits),'Origin lacks first Git persistence evidence')
    first = sources.immutable_revision(commits[-1])
    # Read the origin and its source receipts together at first publication.
    raw = {}
    for name in ('origin','sources','producer'):
        p = relative+'/'+name+'.json'
        initial = git(root,'show',first+':'+p)
        require(historic_bytes(root,p)==initial,'Stored historical '+name+' differs from first Git persistence')
        raw[name] = initial
    factor_name = relative+'/factor_input.json'
    if git(root,'ls-tree','--name-only',first,'--',factor_name).strip():
        raw['factor_input'] = git(root,'show',first+':'+factor_name)
        require(raw['factor_input']==historic_bytes(root,factor_name),
                'Stored historical factor input receipt differs from first Git persistence')
    elif (root/factor_name).exists():
        raise ValueError('Unverified factor receipt added after first Git persistence')
    if len(commits)>1:
        # A modified and reverted file is still an intervening historical mutation.
        for name in raw:
            p = relative+'/'+name+'.json'
            changes = git(root,'log','--first-parent','--no-renames','--format=%H',first+'..HEAD','--',p)
            require(not changes.strip(),'Historical '+name+' changed after first persistence')
    manifest_raw = git(root,'show',first+':site/data/research/manifest.json')
    status_raw = git(root,'show',first+':site/data/status.json')
    manifest, status = parse(manifest_raw),parse(status_raw)
    anchor = dict(commit=first,git_committed_at=git(root,'show','-s','--format=%cI',first).decode().strip(),
                  git_blob=sources.git_blob(raw['origin']),origin_bytes=len(raw['origin']),origin_sha256=sha(raw['origin']),
                  source_manifest_sha256=sha(raw['sources']),producer_sha256=sha(raw['producer']),
                  research_manifest_sha256=sha(manifest_raw),status_sha256=sha(status_raw))
    if 'factor_input' in raw:
        anchor['factor_input_sha256'] = sha(raw['factor_input'])
    factor = parse(raw['factor_input']) if 'factor_input' in raw else None
    return parse(raw['origin']),parse(raw['sources']),parse(raw['producer']),anchor,manifest,status,factor


def validate_archive(archive, *, root, cache_root, checked_at, fetch=True):
    """Return a derived grading view and independent evidence. The archive itself stays read-only."""
    root, archive, cache_root = Path(root).resolve(),Path(archive).resolve(),Path(cache_root)
    require(archive.is_relative_to(root/'releases') and len(archive.relative_to(root).parts)==4,
            'Origin outside Lab release structure')
    origin,proof,producer,anchor,manifest,status,factor = first_evidence(root,archive)
    revision = sources.immutable_revision(origin['revision'])
    require(not cache_root.resolve().is_relative_to(root),'Raw inputs require a private cache outside the Lab checkout')
    source_lineage(cache_root,proof,producer,fetch=fetch)
    ref = board_binding(proof,revision)
    file = cache_root/revision/sources.BOARD_PATH
    if file.is_file():
        board_bytes = file.read_bytes()
    else:
        if not fetch:
            raise FileNotFoundError('Original board absent from private cache: '+revision)
        require(not file.resolve().is_relative_to(root),'Raw boards require a private cache outside the Lab checkout')
        board_bytes = sources.read_url(f'{sources.RAW_ROOT}/{revision}/{sources.BOARD_PATH}')
        same_bytes(board_bytes,ref)
        sources.immutable_write(file,board_bytes)
    grading, receipt = verify(origin,archive,board_bytes,proof,producer,checked_at,anchor)
    binding = (parse(board_bytes).get('history_admission') or {}).get('feature_input')
    if binding is not None:
        require(isinstance(factor,dict) and
                all(factor.get(key)==binding[key] for key in ('path','sha256','bytes'))
                and re.fullmatch('[0-9a-f]{40}',factor.get('git_blob','')),
                'Stored history feature receipt conflicts with board input binding')
    else:
        require(factor is None,'Unexpected history feature receipt for an unbound board')
    checks = {'revision':revision,'source_tree':proof['git_tree'],'board_blob':ref['git_blob'],
              'season':origin['season'],'week':origin['week'],'as_of':origin['issued_at'],'source_url':origin['source_url']}
    require(all(manifest.get(k)==v for k,v in checks.items())
            and manifest['summary']['numerical_forecasts']==receipt['point_count']
            and manifest['summary'].get('forecast_cutoff_utc')==receipt['forecast_cutoff'],
            'First Git research manifest conflicts with source replay')
    statuses = [status]+status.get('history',[])
    require(any(s.get('checked_at')==origin['first_captured_at'] and s.get('source_revision')==revision
                and s.get('issued_at')==origin['issued_at'] and s.get('state') in ('Current','Stale')
                for s in statuses),'First capture lacks matching status evidence in first Git publication')
    return grading,receipt


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--fetch',action='store_true')
    opts = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat()
    receipts = [validate_archive(p,root=opts.root,cache_root=opts.cache,checked_at=now,fetch=opts.fetch)[1]
                for p in persisted_archives(opts.root)]
    print(json.dumps(dict(schema_version=1,origins=receipts),sort_keys=True,indent=2))
