"""Single-writer collection and atomic Git release preparation. Restricted caches stay off Pages."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlencode

from . import export, sources
from .evaluate import instant, numerical_scores
from .export_history import observed_stats, participation
from .store import native_actual
from .reproduce_rates import current_factors

ROOT = Path(__file__).resolve().parents[1]
API = sources.API_ROOT
BROWSE = 'https://github.com/' + sources.REPO


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)+'\n').encode()


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(encoded(value))
        temp = stream.name
    os.replace(temp, path)


def get_json(url):
    return json.loads(sources.read_url(url))


def producer(fetch=get_json):
    """Bind the file-changing commit to its producer run, accounting for the workflow's own output commit."""
    head = sources.immutable_revision(fetch(API+'/git/ref/heads/main')['object']['sha'])
    query = urlencode({'sha':head, 'path':sources.BOARD_PATH, 'per_page':1})
    commits = fetch(API+'/commits?'+query)
    commit = commits[0]
    revision = sources.immutable_revision(commit['sha'])
    runs = fetch(API+'/actions/workflows/hourly.yml/runs?branch=main&per_page=50')['workflow_runs']
    written = instant(commit['commit']['committer']['date'])
    parents = {v['sha'] for v in commit['parents']}
    completed = [r for r in runs if r['head_branch']=='main' and r['status']=='completed']
    if not completed or completed[0]['conclusion'] != 'success':
        raise ValueError('Latest completed Website production run has no successful conclusion')
    matching = [r for r in completed if r['conclusion']=='success' and r['head_sha'] in parents
                and instant(r['run_started_at']) <= written <= instant(r['updated_at'])]
    if not matching:
        raise ValueError('No successful Website producer run bound to the board revision')
    run = matching[0]
    artifacts = fetch(API+f"/actions/runs/{int(run['id'])}/artifacts")['artifacts']
    metadata = [{k:a.get(k) for k in ('id','name','created_at','digest','expired')}
                for a in artifacts if a['name']=='github-pages']
    return {'source_revision':revision,'upstream_head':head,'source_commit_at':commit['commit']['committer']['date'],
            'upstream_run_url':run['html_url'],'upstream_run_at':run['updated_at'],'upstream_run_id':run['id'],
            'upstream_head_at_run':run['head_sha'],'upstream_event':run['event'],'upstream_artifacts':metadata}


def validate_pack(path):
    manifest = json.loads(path.read_bytes())
    ids, paths = set(), set()
    for dataset in manifest['datasets']:
        dataset_id = dataset['id']
        if dataset_id in ids:
            raise ValueError('Duplicate dataset')
        ids.add(dataset_id)
        total = 0
        for part in dataset['partitions']:
            rel = Path(part['path'])
            if rel.is_absolute() or '..' in rel.parts or rel in paths:
                raise ValueError('Invalid partition path')
            paths.add(rel)
            raw = (path.parent/rel).read_bytes()
            if hashlib.sha256(raw).hexdigest() != part['sha256']:
                raise ValueError(f'Partition checksum failed: {rel}')
            rows = json.loads(raw)
            if not isinstance(rows,list) or len(rows) != part['rows']:
                raise ValueError('Partition cardinality mismatch')
            total += len(rows)
        if total != dataset.get('row_count',dataset.get('rows')):
            raise ValueError(f'Dataset cardinality mismatch: {dataset_id}')
    return manifest


@contextmanager
def single_writer(path):
    with path.open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise RuntimeError('Another research release writer is active') from e
        yield


def frozen_origin(path, manifest, board, source, checked_at):
    """Never move a first-capture timestamp forward or backward on retry."""
    prior = path/'origin.json'
    if prior.exists():
        existing = json.loads(prior.read_bytes())
        if (existing['revision'],existing['board_blob']) != (manifest['revision'],manifest['board_blob']):
            raise ValueError('Conflicting immutable board receipt')
        return existing
    games = {str(g['id']): g['kickoff'] for g in board['games']}
    issued = manifest['as_of']
    now = instant(checked_at)
    if not instant(issued) <= instant(source['source_commit_at']) <= now:
        raise ValueError('Inconsistent source issuance or persistence chronology')
    points = []
    for p in board['players']:
        for q in p.get('props', []):
            if q.get('adj') is None or q['key'] in ('anytime_td','fpts'):
                continue
            kickoff = games[str(p['game_id'])]
            points.append([str(p['game_id']),str(p['id']),q['key'],q['adj'],kickoff,
                           'OBSERVED_PREGAME' if now < instant(kickoff) else 'LATE'])
    if not points or len(points) != manifest['summary']['numerical_forecasts']:
        raise ValueError('Qualified point set mismatch')
    return {'schema_version':'lab-observed-point-v1','first_captured_at':checked_at,'issued_at':issued,
            'model':board['execution_model']['model'],'season':manifest['season'],'week':manifest['week'],
            'revision':manifest['revision'],'board_blob':manifest['board_blob'],
            'source_url':manifest['source_url'],'columns':['event','sleeper_id','category','point','kickoff','scope'],
            'points':sorted(points)}


def latest_factors(board, cache, revision):
    week, season = board['week'], board['season']
    weeks = {w:json.loads((cache/f'output/data/weeks/{season}_w{w:02}.json').read_bytes()) for w in range(1,week)}
    binding = board.get('history_admission',{}).get('feature_input')
    raw, provenance = None, None
    if binding:
        digest = binding['sha256']
        rel = f'data/history-admission-v1/inputs/{digest}.json'
        if not re.fullmatch(r'[a-f0-9]{64}',digest) or binding['path'] != rel:
            raise ValueError('Unknown history feature binding')
        target = cache/rel
        raw = target.read_bytes() if target.exists() else sources.read_url(f'{sources.RAW_ROOT}/{revision}/{rel}')
        if hashlib.sha256(raw).hexdigest()!=digest or len(raw)!=binding['bytes']:
            raise ValueError('History feature manifest checksum mismatch')
        sources.immutable_write(target,raw)
        provenance = {'path':rel,'sha256':digest,'bytes':len(raw),'git_blob':sources.git_blob(raw)}
    return current_factors(board,weeks,raw),provenance


def staged_monitoring(out, manifest, cache, origins, factors):
    out.mkdir(parents=True,exist_ok=True)
    datasets = []
    def add(key, title, desc, rows):
        raw = encoded(rows)
        (out/(key+'.json')).write_bytes(raw)
        columns = list(rows[0]) if rows else []
        datasets.append({'id':key,'title':title,'description':desc,'status':'Research','row_count':len(rows),
                         'source_url':manifest['source_url'],'columns':[{'key':k,'label':k.replace('_',' ').capitalize()} for k in columns],
                         'partitions':[{'path':key+'.json','rows':len(rows),'sha256':hashlib.sha256(raw).hexdigest()}]})
    add('live_factors','Current opportunity diagnostics','Recomputed for the source issuance from strictly earlier weeks. V0 can use the board-bound verified history manifest. OAR numerical pilot is restricted to passing yards. Inputs have later-retained research provenance.', factors['rows'])
    grades, saved = [], {}
    for origin in sorted(origins,key=lambda o:(o['season'],o['week'],o['first_captured_at'])):
        season, week = origin['season'], origin['week']
        if (season,week) not in saved:
            file = cache / f'output/data/weeks/{season}_w{week:02}.json'
            saved[(season,week)] = {}
            if file.is_file():
                batch = json.loads(file.read_bytes())
                if (batch['season'],batch['week']) != (season,week):
                    raise ValueError('Mislabeled grading source')
                final = {str(g['id']) for g in batch['games'] if g.get('state')=='post'}
                for p in batch['players']:
                    event = str(p['game_id'])
                    if event in final:
                        k = event,str(p['id'])
                        if k in saved[(season,week)]:
                            raise ValueError('Duplicate grading source identity')
                        saved[(season,week)][k] = observed_stats(p)
        group = {}
        for event,pid,category,point,kickoff,scope in origin['points']:
            s = group.setdefault(category,{'pairs':[], 'late':0})
            if scope!='OBSERVED_PREGAME':
                s['late'] += 1
                continue
            st = saved[(season,week)].get((event,pid),{})
            y,_ = native_actual(st,category,participation(st)=='Positive appearance evidence')
            s['pairs'].append((point,y))
        for cat,s in sorted(group.items()):
            result = numerical_scores(s['pairs'])
            grades.append({'season':season,'week':week,'category':cat,'model':origin['model'],
                           'source_revision':origin['revision'],'first_capture':origin['first_captured_at'],
                           'issued_at':origin['issued_at'],'eligible':len(s['pairs']),'known':result['n'],
                           'unknown':len(s['pairs'])-result['n'],'late':s['late'],'mae':result['mae'],
                           'rmse':result['rmse'],'signed_bias':result['signed_bias'],
                           'status':'Observed outcomes' if result['n'] else 'Awaiting known outcomes'})
    add('forward_grading','Observed pregame boards','Each source issuance is a separate cohort. Only points captured by the Lab before kickoff can be graded. The Wednesday study has a different origin.',grades)
    summary = manifest['summary']
    p = [{'season':manifest['season'],'week':manifest['week'],'model':'exact-offer-probability-01',
          'source_reported_offers':summary['current_offers'],'calibrated':summary['qualified_probabilities'],
          'eligible_for_new_fit':0,'status':'Unqualified for probability publication',
          'reason':'Exact quote times, complete action and settlement rules, and calibrated model delivery remain unqualified.'}]
    add('probability_research','Exact-offer admission','Offer count uses exact book, player, event, line and period. Marginal probabilities require qualified model, calibration and settlement evidence.',p)
    put(out/'index.json',{'schema_version':1,'as_of':manifest['as_of'],'datasets':datasets})


def append_status(previous, status):
    history = list(previous.get('history', []))
    if not history or history[-1] != status:
        history.append(status)
    return {**status,'history':history[-180:]}


def rejection(previous, manifest):
    if previous and (instant(manifest['as_of']) < instant(previous['issued_at']) or
                     (manifest['season'],manifest['week']) < (previous.get('season',0),previous.get('week',0))):
        raise ValueError('Source would regress an existing release')


def refresh(root, cache_root, checked_at=None):
    root, cache_root = Path(root), Path(cache_root)
    data = root/'site/data'
    status_file = data/'status.json'
    with single_writer(root/'.git'/'release.lock'):
        previous = json.loads(status_file.read_bytes()) if status_file.exists() else {}
        try:
            src = producer()
            revision = src['source_revision']
            proof = sources.collect(cache_root,revision)
            cache = cache_root/revision
            board = json.loads((cache/sources.BOARD_PATH).read_bytes())
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                stage = Path(tmp)
                export.build(cache_root,revision,stage/'research')
                manifest = validate_pack(stage/'research/manifest.json')
                rejection(previous,manifest)
                # Stamp after successful collection, even when replaying older cached source bytes.
                now = checked_at or datetime.now(timezone.utc).isoformat()
                season,week = manifest['season'],manifest['week']
                archive = root/'releases'/str(season)/f'w{week:02}'/revision
                origin = frozen_origin(archive,manifest,board,src,now)
                others = [json.loads(p.read_bytes()) for p in (root/'releases').glob('*/*/*/origin.json') if p.parent!=archive]
                factors, factor_source = latest_factors(board,cache,revision)
                staged_monitoring(stage/'monitoring',manifest,cache,others+[origin],factors)
                validate_pack(stage/'monitoring/index.json')
                if archive.exists() and (archive/'sources.json').read_bytes()!=encoded(proof):
                    raise ValueError('Conflicting immutable source manifest')
                replacements = []
                try:
                    for name in ('research', 'monitoring'):
                        target, backup = data/name, stage/('previous-'+name)
                        if target.exists():
                            target.rename(backup)
                        replacements.append((target,backup))
                        (stage/name).rename(target)
                    if not archive.exists():
                        dest = stage/'frozen'
                        dest.mkdir()
                        for name, value in [('origin',origin),('sources',proof),('producer',src),('factor_input',factor_source)]:
                            put(dest/(name+'.json'),value)
                        archive.parent.mkdir(parents=True,exist_ok=True)
                        dest.rename(archive)
                except Exception:
                    for target, backup in reversed(replacements):
                        if target.exists():
                            shutil.rmtree(target)
                        if backup.exists():
                            backup.rename(target)
                    raise
                state = 'Stale' if instant(now) - instant(manifest['as_of']) > timedelta(hours=36) else 'Current'
                status = {**src,'state':state,'checked_at':now,'issued_at':manifest['as_of'],'season':season,'week':week,
                          'source_url':manifest['source_url'],'detail':'Verified Website source commit, producer run and all public research partitions.'}
        except Exception as exc:
            # Workflow publishes status only after re-verifying a sound last-good data release.
            if not previous:
                raise
            validate_pack(data/'research/manifest.json')
            status = {k:v for k,v in previous.items() if k!='history'}
            status.update(state='Degraded',checked_at=checked_at or datetime.now(timezone.utc).isoformat(),
                          detail=f'Source refresh failed ({type(exc).__name__}). Showing the previous qualified release. See the workflow log.')
            put(status_file,append_status(previous,status))
            print(f'Source refresh failed: {type(exc).__name__}: {exc}')
            return False
        put(status_file,append_status(previous,status))
        print(f"{state}: {revision} / {manifest['summary']['numerical_forecasts']} point forecasts")
        return True


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--cache',type=Path,required=True)
    args = parser.parse_args()
    raise SystemExit(0 if refresh(args.root,args.cache) else 2)
