"""Grade frozen numerical cohorts against identified final weekly sources."""
from collections import defaultdict
import hashlib
import json

from .evaluate import instant, numerical_scores
from .export_history import observed_stats, participation
from .sources import git_blob, REPO
from .store import native_actual


def weekly_source(cache, season, week, source_revision, checked_at):
    relative = f'output/data/weeks/{season}_w{week:02}.json'
    path = cache / relative
    if not path.is_file():
        return {}, {}, {}
    body = path.read_bytes()
    batch = json.loads(body)
    if (batch['season'], batch['week']) != (season, week):
        raise ValueError('Mislabeled grading source')
    final = {}
    seen = set()
    for game in batch['games']:
        event = str(game['id'])
        if event in seen:
            raise ValueError('Repeated event in grading source')
        seen.add(event)
        if game['state'] == 'post':
            kickoff = instant(game['kickoff'])
            if kickoff >= checked_at:
                raise ValueError('Final score precedes the recorded kickoff')
            final[event] = kickoff
    stats = {}
    for player in batch['players']:
        event = str(player['game_id'])
        if event in final:
            key = event, str(player['id'])
            if key in stats:
                raise ValueError('Repeated player/event in grading source')
            stats[key] = observed_stats(player)
    evidence = {
        'outcome_source_revision': source_revision,
        'outcome_source_url': f'https://github.com/{REPO}/blob/{source_revision}/{relative}',
        'outcome_source_blob': git_blob(body),
        'outcome_source_sha256': hashlib.sha256(body).hexdigest(),
    }
    return final, stats, evidence


def grade_origins(origins, cache, revision, checked_at, previous_rows=()):
    earlier = {}
    for row in previous_rows:
        key = row['season'], row['week'], row['source_revision'], row['category']
        if key in earlier:
            raise ValueError('Repeated grade for a forecast origin and category')
        earlier[key] = row
    weekly, rows = {}, []
    for origin in sorted(origins, key=lambda o: (o['season'], o['week'], o['first_captured_at'])):
        season, week = origin['season'], origin['week']
        if (season, week) not in weekly:
            weekly[season, week] = weekly_source(cache, season, week, revision, instant(checked_at))
        final, stats, evidence = weekly[season, week]
        pairs, late = defaultdict(list), defaultdict(int)
        for event, player, category, point, kickoff, scope in origin['points']:
            if scope != 'OBSERVED_PREGAME':
                late[category] += 1
                continue
            # A changed game time needs explicit adjudication to bind the two origins.
            actual = None
            if final.get(event) == instant(kickoff):
                native = stats.get((event, player), {})
                actual, _ = native_actual(native, category, participation(native) == 'Positive appearance evidence')
            pairs[category].append((point, actual))
        for category in sorted(pairs.keys() | late.keys()):
            n = len(pairs[category])
            prior = earlier.get((season, week, origin['revision'], category))
            if prior and (prior['first_capture'], prior['issued_at'], prior['model'], prior['eligible'], prior['late']) != (
                origin['first_captured_at'], origin['issued_at'], origin['model'], n, late[category]
            ):
                raise ValueError('Prior grade disagrees with the frozen forecast cohort')
            if not evidence and prior and prior.get('outcome_source_blob'):
                rows.append({**prior, 'outcome_source_state': 'Previous verified weekly file retained'})
                continue
            scores = numerical_scores(pairs[category])
            rows.append({
                'season': season, 'week': week, 'category': category, 'model': origin['model'],
                'source_revision': origin['revision'], 'first_capture': origin['first_captured_at'],
                'issued_at': origin['issued_at'], 'eligible': n, 'known': scores['n'],
                'unknown': n - scores['n'], 'late': late[category], 'mae': scores['mae'],
                'rmse': scores['rmse'], 'signed_bias': scores['signed_bias'],
                'outcome_source_state': 'Verified weekly file' if evidence else 'Weekly file unavailable',
                'outcome_source_revision': evidence.get('outcome_source_revision'),
                'outcome_source_url': evidence.get('outcome_source_url'),
                'outcome_source_blob': evidence.get('outcome_source_blob'),
                'outcome_source_sha256': evidence.get('outcome_source_sha256'),
                'status': 'Observed outcomes' if scores['n'] else 'Awaiting known outcomes',
            })
    return rows
