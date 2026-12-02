"""Attest a completed Lab refresh from its run, immutable commits and Pages build."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from .check_operations import get
from .evaluate import instant
from .pages import API, PUBLIC, REPO
from .sources import immutable_revision, read_url

RAW = f'https://raw.githubusercontent.com/{REPO}/'
STEPS = (
    'Refresh from the verified producer and preserve the first capture',
    'Check each dataset, Pages subpath, mobile widths and browser interactions',
    'Verify publication and persist only research outputs',
    'Publish the site-only branch and verify GitHub Pages',
)


def require_run(run):
    if (run['repository']['full_name'] != REPO or run['head_branch'] != 'main'
            or run['path'] != '.github/workflows/research.yml'
            or run['event'] not in ('schedule', 'workflow_dispatch')
            or (run['status'], run['conclusion']) != ('completed', 'success')):
        raise ValueError('The selected run is not a successful main-branch Lab refresh')


def verify(run_id):
    run = get(f'{API}/actions/runs/{run_id}')
    require_run(run)
    jobs = get(f"{API}/actions/runs/{run_id}/attempts/{run['run_attempt']}/jobs")['jobs']
    job, = (j for j in jobs if j['name'] == 'build' and j['conclusion'] == 'success')
    completed = {s['name'] for s in job['steps'] if s['conclusion'] == 'success'}
    if not set(STEPS) <= completed:
        raise ValueError('Source, test, persistence or deployment evidence is missing')

    def commits(branch, path=None):
        query = {'sha': branch, 'since': run['run_started_at'], 'until': run['updated_at'], 'per_page': 100}
        if path:
            query['path'] = path
        result = get(API+'/commits?'+urlencode(query))
        if len(result) == 100:
            raise ValueError('Commit window requires pagination')
        return result

    bindings = []
    for candidate in commits('main', 'site/data/status.json'):
        revision = immutable_revision(candidate['sha'])
        status = get(RAW+revision+'/site/data/status.json')
        if status.get('lab_run_url') == run['html_url'] and status.get('lab_trigger') == run['event']:
            if not instant(run['run_started_at']) <= instant(status['checked_at']) <= instant(run['updated_at']):
                raise ValueError('Recorded collection falls outside the successful run')
            bindings.append((revision, status))
    if len(bindings) != 1:
        raise ValueError('No unique status commit bound to this run')
    published, status = bindings[0]
    source_tree = get(API+'/git/trees/'+published)['tree']
    site, = (entry['sha'] for entry in source_tree if entry['path'] == 'site' and entry['type'] == 'tree')
    deployment, = (c['sha'] for c in commits('gh-pages') if c['commit']['tree']['sha'] == site)
    native = get(API+'/pages/builds?per_page=100')
    build = next((b for b in native if b['commit'] == deployment and b['status'] == 'built'), None)
    if not build:
        raise ValueError('Matching successful native Pages build unavailable')

    producer = immutable_revision(status['source_revision'])
    origin_path = f"releases/{status['season']}/w{status['week']:02}/{producer}/origin.json"
    raw_origin = read_url(RAW+published+'/'+origin_path)
    origin = json.loads(raw_origin)
    if (origin['revision'], origin['issued_at']) != (producer, status['issued_at']):
        raise ValueError('Frozen origin disagrees with the run-bound release')
    if run['event'] == 'schedule' and not status.get('lab_schedule'):
        raise ValueError('The scheduled origin lacks its actual cron expression')
    return {
        'verified_at': datetime.now(timezone.utc).isoformat(), 'repository': REPO,
        'event': run['event'], 'schedule': status.get('lab_schedule'), 'run': run['html_url'],
        'attempt': run['run_attempt'], 'started_at': run['run_started_at'], 'finished_at': run['updated_at'],
        'trigger_commit': run['head_sha'], 'persisted_commit': published,
        'pages_commit': deployment, 'site_tree': site, 'native_build_url': build['url'],
        'website': PUBLIC, 'source_checked_at': status['checked_at'], 'source_state': status['state'],
        'producer_revision': producer, 'producer_run': status['upstream_run_url'],
        'producer_artifacts': status['upstream_artifacts'],
        'season': origin['season'], 'week': origin['week'], 'original_points': len(origin['points']),
        'origin_first_captured_at': origin['first_captured_at'],
        'origin_sha256': hashlib.sha256(raw_origin).hexdigest(),
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_id', type=int)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--summary', type=Path)
    args = parser.parse_args()
    evidence = verify(args.run_id)
    raw = json.dumps(evidence, indent=2)+'\n'
    if args.out:
        args.out.write_text(raw)
    if args.summary:
        args.summary.write_text(f"### Verified {evidence['event']} refresh\n\n"
                                f"GitHub completed [this run]({evidence['run']}) at {evidence['finished_at']}. "
                                f"The source and deployed Pages trees match. The frozen origin contains "
                                f"{evidence['original_points']:,} forecasts.\n\n"
                                f"~~~json\n{raw}~~~\n")
    print(raw, end='')
