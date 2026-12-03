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

from . import export, sources, origin_audit, outcome_feed, selections, point_witness
from .evaluate import instant
from .forward import grade_verified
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


def staged_monitoring(out, manifest, factors, grades, origin_receipts, outcome_book):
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
    add('forward_grading','Observed pregame boards','Each source issuance is a separate cohort. Only points captured by the Lab before kickoff can be graded. The Wednesday study has a different origin.',grades)
    add('origin_verification','Original point evidence',
        'Each point is replayed from its source and checked against first Git persistence. Points lacking an independent pregame persistence clock are held out of evaluation.', [
        {**{key:row[key] for key in ('season','week','revision','issued_at','first_captured_at','forecast_cutoff',
              'board_blob','board_sha256','canonical_origin_sha256','point_count','event_count','grading_scopes')},
         'first_git_commit':(row['first_lab_persistence'] or {}).get('commit'),
         'first_git_clock':(row['first_lab_persistence'] or {}).get('git_committed_at'),
         'github_persistence_at':row['github_persistence_at'],'github_evidence_url':row['github_evidence_url'],
         'status':'Source and GitHub persistence verified' if row['github_persistence_at'] else 'Awaiting independent GitHub persistence'}
        for row in origin_receipts])
    add('outcome_revisions','Weekly outcome revisions',
        'Independent weekly-file observations, including verified absence. Each correction has its own file, upstream revision, first observation and predecessor.',[
            dict(record,source_url=(f"{BROWSE}/blob/{record['file_revision']}/{record['path']}" if record['file_revision'] else
                                     f"{BROWSE}/tree/{record['observed_head']}/output/data/weeks"))
            for s,w in sorted(outcome_book.weeks) for record in outcome_book.receipts(s,w)])
    summary = manifest['summary']
    p = [{'season':manifest['season'],'week':manifest['week'],'model':'exact-offer-probability-01',
          'source_reported_offers':summary['current_offers'],'calibrated':summary['qualified_probabilities'],
          'eligible_for_new_fit':0,'status':'Unqualified for probability publication',
          'reason':'Exact quote times, complete action and settlement rules, and calibrated model delivery remain unqualified.'}]
    add('probability_research','Exact-offer admission','Offer count uses exact book, player, event, line and period. Marginal probabilities require qualified model, calibration and settlement evidence.',p)
    put(out/'index.json',{'schema_version':1,'as_of':manifest['as_of'],'datasets':datasets})


def lab_execution(environ):
    """Attach the public run that actually performed this check, when available."""
    repo = 'NickNicky19/NFL-matchup-context-lab'
    run = environ.get('GITHUB_RUN_ID', '')
    event = environ.get('GITHUB_EVENT_NAME', '')
    if (environ.get('GITHUB_REPOSITORY', '').casefold() == repo.casefold()
            and run.isascii() and run.isdecimal() and event in ('workflow_dispatch', 'schedule')):
        expression = environ.get('LAB_SCHEDULE_EXPRESSION', '')
        cron = expression if event == 'schedule' and re.fullmatch(r'(?:[0-9*,/\-]+ ){4}[0-9*,/\-]+', expression) else None
        attempt=environ.get('GITHUB_RUN_ATTEMPT','')
        checkout=environ.get('LAB_CHECKOUT_SHA','')
        return {'lab_trigger': event, 'lab_schedule': cron, 'lab_run_url': f'https://github.com/{repo}/actions/runs/{run}',
                'lab_run_attempt':int(attempt) if attempt.isascii() and attempt.isdecimal() else None,
                'lab_checkout_sha':checkout if re.fullmatch(r'[0-9a-f]{40}',checkout) else None}
    return {'lab_trigger': None, 'lab_schedule': None, 'lab_run_url': None}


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
                origins, receipts = [], []
                persisted = origin_audit.persisted_archives(root)
                files_on_disk = {p.parent for p in (root/'releases').glob('[0-9]*/*/*/origin.json')}
                if files_on_disk!=set(persisted):
                    raise ValueError('Forecast archive lacks first Git evidence')
                for path in persisted:
                    verified, receipt = origin_audit.validate_archive(path,root=root,cache_root=cache_root,checked_at=now)
                    origins.append(verified)
                    receipts.append(receipt)
                if archive in persisted:
                    origin = json.loads((archive/'origin.json').read_bytes())
                else:
                    origin = frozen_origin(archive,manifest,board,src,now)
                    verified, receipt = origin_audit.validate_new_origin(origin,archive=archive,cache_root=cache_root,
                        board_bytes=(cache/sources.BOARD_PATH).read_bytes(),proof=proof,producer=src,checked_at=now)
                    origins.append(verified)
                    receipts.append(receipt)
                factors, factor_source = latest_factors(board,cache,revision)
                book, ledger = outcome_feed.collect(root/'releases',cache_root,src['upstream_head'],
                    [(o['season'],o['week']) for o in origins])
                for i,(o,r) in enumerate(zip(origins,receipts)):
                    witness = point_witness.obtain(root,r,now)
                    origins[i],receipts[i] = point_witness.apply(o,r,witness)
                    if witness:
                        ledger[point_witness.path_for(r)] = encoded(witness)
                grades = grade_verified(origins,book)
                for o in origins:
                    subset = [r for r in grades if r['source_revision']==o['revision']]
                    path,raw = outcome_feed.grade_snapshot(o,book,subset,private_cache=cache_root)
                    ledger[path] = raw
                staged_monitoring(stage/'monitoring',manifest,factors,grades,receipts,book)
                validate_pack(stage/'monitoring/index.json')
                selections.update(root,cache_root,revision,origin,private_root=cache_root/'selection-private',
                                  output=stage/'selections',outcomes=book,ledger_stage=stage/'ledger')
                validate_pack(stage/'selections/index.json')
                for path,raw in ledger.items():
                    sources.immutable_write(stage/'ledger'/path,raw)
                if archive.exists() and (archive/'sources.json').read_bytes()!=encoded(proof):
                    raise ValueError('Conflicting immutable source manifest')
                replacements, installed = [], []
                try:
                    for name in ('research', 'monitoring', 'selections'):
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
                        installed.append(archive)
                    for evidence in sorted((stage/'ledger').rglob('*.json')):
                        target = root/'releases'/evidence.relative_to(stage/'ledger')
                        exists = target.exists()
                        sources.immutable_write(target,evidence.read_bytes())
                        if not exists:
                            installed.append(target)
                except Exception:
                    for path in reversed(installed):
                        if path.is_dir():
                            shutil.rmtree(path)
                        else:
                            path.unlink()
                    for target, backup in reversed(replacements):
                        if target.exists():
                            shutil.rmtree(target)
                        if backup.exists():
                            backup.rename(target)
                    raise
                state = 'Stale' if instant(now) - instant(manifest['as_of']) > timedelta(hours=36) else 'Current'
                weekly_receipts = {f'{s}-w{w:02}': outcome_feed.digest(outcome_feed.encode(book.receipts(s,w)[-1]))
                                   for s,w in sorted(book.weeks)}
                status = {**src,'origin_admission_version':'public-github-witness-v1','outcome_checked_head':src['upstream_head'],'outcome_receipts':weekly_receipts,
                          'point_origin_receipts':{r['revision']:r['canonical_origin_sha256'] for r in receipts},
                          'selection_manifest_sha256':hashlib.sha256((data/'selections/index.json').read_bytes()).hexdigest(),
                          **lab_execution(os.environ),'state':state,'checked_at':now,'issued_at':manifest['as_of'],'season':season,'week':week,
                          'source_url':manifest['source_url'],'detail':'Verified Website source commit, producer run and all public research partitions.'}
        except Exception as exc:
            # Workflow publishes status only after re-verifying a sound last-good data release.
            if not previous:
                raise
            validate_pack(data/'research/manifest.json')
            status = {k:v for k,v in previous.items() if k!='history'}
            status.update(**lab_execution(os.environ),state='Degraded',checked_at=checked_at or datetime.now(timezone.utc).isoformat(),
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
