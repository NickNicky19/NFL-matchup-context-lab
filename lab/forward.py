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
    """Fixed-input v1 historical replay. The release writer uses grade_verified on anchored origins."""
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
        seen = set()
        for event, player, category, point, kickoff, scope in origin['points']:
            key = event,player,category
            if key in seen:
                raise ValueError('Repeated forecast identity')
            seen.add(key)
            if scope=='OBSERVED_PREGAME' and max(instant(origin['issued_at']),instant(origin['first_captured_at']))>=instant(kickoff):
                raise ValueError('Claimed pregame origin follows kickoff')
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


def grade_verified(origins, book):
    """Grade only the source- and Git-replayed points, with per-case outcome revision retention."""
    from collections import Counter
    from .origin_audit import HELD, OBSERVED
    rows = []
    for origin in sorted(origins,key=lambda o:(o['season'],o['week'],o['issued_at'],o['revision'])):
        pairs = defaultdict(list)
        counts, evidence = defaultdict(Counter), defaultdict(set)
        chain = book.receipts(origin['season'],origin['week'])
        latest = chain[-1] if chain else {}
        file = next((r for r in reversed(chain) if r['state']=='FILE_PRESENT'),{})
        known_keys = set()
        for event,player,cat,point,kickoff,scope in origin['points']:
            key = (event,player,cat)
            if key in known_keys:
                raise ValueError('Repeated identity in verified grading origin')
            known_keys.add(key)
            if scope not in (OBSERVED,HELD,'LATE'):
                raise ValueError('Invalid point scope')
            if scope==OBSERVED and max(instant(origin['issued_at']),instant(origin['first_captured_at']))>=instant(kickoff):
                raise ValueError('Pregame scope disagrees with original clocks')
            if scope!=OBSERVED:
                counts[cat]['held' if scope==HELD else 'late']+=1
                continue
            value = book.lookup(origin['season'],origin['week'],event,player,cat,kickoff)
            if value['final']:
                counts[cat]['final']+=1
            counts[cat][value['state']]+=1
            counts[cat]['appearance_'+value['appearance']]+=1
            actual = value['actual'] if value['state']=='KNOWN' else None
            if actual is not None:
                counts[cat]['retained']+=int(value['retained'])
                evidence[cat].add(value['source_revision'])
            pairs[cat].append((point,actual))
        for cat,tally in sorted(counts.items()):
            scores = numerical_scores(pairs[cat])
            n = len(pairs[cat])
            state = 'Never observed' if not file else ('Previous verified file retained' if latest['state']=='FILE_ABSENT' else 'Weekly file verified')
            rows.append(dict(season=origin['season'],week=origin['week'],category=cat,model=origin['model'],
                source_revision=origin['revision'],first_capture=origin['first_captured_at'],issued_at=origin['issued_at'],
                eligible=n,forecast_available=n,known=scores['n'],unknown=n-scores['n'],final_game_points=tally['final'],
                positive_appearance=tally['appearance_PLAYED'],statistical_dnp=tally['DNP'],late=tally['late'],
                pending_first_git_persistence=tally['held'],retained_prior_values=tally['retained'],
                kickoff_conflicts=tally['KICKOFF_CONFLICT'],source_identity_conflicts=tally['SOURCE_IDENTITY_CONFLICT'],
                cancelled_games_points=tally['GAME_CANCELLED'],interrupted_game_points=tally['GAME_INTERRUPTED'],
                mae=scores['mae'],rmse=scores['rmse'],signed_bias=scores['signed_bias'],outcome_source_state=state,
                outcome_source_revision=file.get('file_revision'),outcome_source_blob=file.get('git_blob'),
                outcome_source_sha256=file.get('sha256'),value_source_revisions=','.join(sorted(evidence[cat])) or None,
                outcome_source_url=(f"https://github.com/{REPO}/blob/{file['file_revision']}/{file['path']}" if file else None),
                outcome_first_observed_at=latest.get('first_observed_at'),outcome_source_committed_at=file.get('source_committed_at'),
                status='Observed statistical outcomes' if scores['n'] else 'Awaiting qualified outcomes'))
    return rows
