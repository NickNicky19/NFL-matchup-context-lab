"""Issue or independently reproduce the registered W13 fixed-threshold statistical cohort."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from .environment_refresh import view
from .evaluate import instant
from .release import ROOT, encoded, validate_pack
from .selection_git import verified_history
from .sources import immutable_write
from .workload_study import PLAYER_P, ROLE_P, SeasonState, series
from .workload_study_run import DB_SHA, file_hash, source_by_week, thresholds, validate_db


STUDY = 'w13-statistical-threshold-shadow-v1'
REG = 'docs/registrations/'+STUDY+'.json'
REG_COMMIT = '91b9d3d88f853038d82ec18892fb56d5dd4922f5'
REG_SHA = '1e01409dbe464d84d81dec0e52cdaafb031d8199724bb2bf64f9370e595ae624'
FREEZE = Path('releases/statistical-thresholds/2026/w13/freeze.json')
MODELS = (ROLE_P, PLAYER_P, 'neutral-0.5-on-supported-frame')
SOURCE = f'https://github.com/NickNicky19/NFL-matchup-context-lab/blob/{REG_COMMIT}/{REG}'


def require(test, message):
    if not test:
        raise ValueError(message)


def check_registration():
    evidence = verified_history(ROOT, REG)
    require(evidence and evidence['commit'] == REG_COMMIT and file_hash(ROOT/REG) == REG_SHA,
            'Unsupported prospective registration revision')
    return evidence


def make_cases(db):
    state = SeasonState(2026, thresholds())
    historical, rows, _ = source_by_week(db, 2026)
    require(set(historical) == set(range(1,13)), 'Earlier schedule blocks are incomplete')
    for week in sorted(historical):
        state.learn(week, historical[week], rows[week])
    games = [dict(r) for r in db.execute(
        'SELECT game_id,season,week,home,away,kickoff FROM games WHERE season=2026 AND week=13 ORDER BY game_id')]
    mapping = {}
    for r in db.execute('SELECT DISTINCT game_id,espn,kickoff_utc,identity FROM website_event WHERE season=2026 AND week=13'):
        require(r['game_id'] not in mapping and r['identity']=='Matched ID, teams, week and kickoff', 'Ambiguous target event')
        mapping[r['game_id']] = (r['espn'],instant(r['kickoff_utc']))
    require(len(mapping) == len(games) == len({r['game_id'] for r in games}) == len({v[0] for v in mapping.values()}) == 14,
            'Independent event coverage differs')
    event = {}
    for game in games:
        gid = game['game_id']
        espn, kickoff = mapping[gid]
        require(instant(game['kickoff']) == kickoff, 'NFL/Website kickoff mismatch')
        event[gid] = dict(game, espn=espn)
    result = []
    for p in state.forecast_week(13, games):
        if p['threshold'] is None:
            continue
        g = event[p['event']]
        role, cat = p['role'], p['category']
        probs = p['probabilities']
        sample = series(state.players[p['player'],p['team'],role],cat)
        role_over, role_n = state.prevalence[role,cat]
        supported = len(sample) >= 3
        require(set(probs) == (set(MODELS[:2]) if supported else set()), 'Original support mask changed')
        result.append(dict(season=2026, week=13, game=p['event'], espn=g['espn'], kickoff=g['kickoff'],
                           player=p['player'], team=p['team'], opponent=p['opponent'], position=role, category=cat,
                           threshold=p['threshold'], player_sample=len(sample), role_sample=role_n, role_over=role_over,
                           player_over=sum(v>p['threshold'] for v in sample), prior_games=p['prior_games'],
                           over={**probs,MODELS[2]:.5} if supported else {}, status='Issued' if supported else 'Insufficient prior support'))
    result.sort(key=lambda r:(r['game'],r['player'],r['position'],r['category']))
    require(len({(r['game'],r['player'],r['category']) for r in result}) == len(result), 'Duplicate target')
    require({(r['position'],r['category']) for r in result} == set(state.thresholds), 'Missing registered thresholds')
    return result, list(event.values())


def commitment(rows, games, issued_at, registration):
    kickoffs = [instant(g['kickoff']) for g in games]
    require(instant(registration['committed_at']) < instant(issued_at) < min(kickoffs),
            'This origin falls outside the registered pregame window')
    groups = defaultdict(list)
    for row in rows:
        groups[row['position'],row['category'],row['threshold']].append(row)
    summaries = []
    for (role,cat,threshold), group in sorted(groups.items()):
        active = [r for r in group if r['over']]
        summaries.append(dict(season=2026,week=13,position=role,category=cat,statistical_threshold=threshold,
                              attempted=len(group),issued=len(active),support_abstentions=len(group)-len(active),
                              games=len({r['game'] for r in group}),supported_games=len({r['game'] for r in active}),
                              status='Frozen statistical controls',origin=issued_at))
    return dict(schema=STUDY, registration_commit=REG_COMMIT,registration_sha256=REG_SHA,
                source_database_sha256=DB_SHA, feature_weeks=[1,12], models=list(MODELS), issued_at=issued_at,
                exact_private_case_sha256=sha256(encoded(rows)).hexdigest(), matched_game_schedule_sha256=sha256(encoded(games)).hexdigest(),
                first_kickoff=min(kickoffs).isoformat(),last_kickoff=max(kickoffs).isoformat(), games=len(games),
                attempted=len(rows),supported=sum(bool(r['over']) for r in rows),players=len({r['player'] for r in rows}),
                supported_players=len({r['player'] for r in rows if r['over']}), summaries=summaries,
                conditioning='Verified positive offensive use and observed category statistic',
                origin='Independent Lab late-weekday research capture',settlement='No market or venue contract',
                calibration='Uncalibrated empirical controls',new_fits=0)


def project(seal, out):
    rows = seal['summaries']
    meta, data = view('prospective_statistical_controls', 'Prospective statistical thresholds',
                      'Pregame, fixed statistical thresholds conditional on observed offensive use. Each supported target has a player, position and neutral control. Individual estimates remain in the sealed research cohort. The table reports issuance capacity.',
                      SOURCE,list(rows[0]),rows,'capacity.json',2026,13)
    meta['status']='Frozen prospective research'
    manifest=dict(schema_version=1,as_of=seal['issued_at'],revision=seal['exact_private_case_sha256'],datasets=[meta])
    immutable_write(out/'capacity.json',data)
    immutable_write(out/'index.json',encoded(manifest))
    validate_pack(out/'index.json')


def run(database, private, public, *, replay=None):
    require(not private.resolve().is_relative_to(ROOT), 'Private cases must be stored outside the public repository')
    original = ROOT/FREEZE
    if replay is None:
        require(not original.exists(), 'This cohort was already issued. Reopen the original in replay mode.')
    registration = check_registration()
    require(file_hash(database)==DB_SHA, 'Historical data differs from the publicly registered database')
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory = sqlite3.Row
        validate_db(db)
        rows,games = make_cases(db)
    if replay is not None:
        if original.exists():
            require(replay.read_bytes()==original.read_bytes(), 'Replay disagrees with the original public commitment')
        known=json.loads(replay.read_bytes())
        issued_at=known['issued_at']
    else:
        issued_at=datetime.now(timezone.utc).isoformat()
    seal=commitment(rows,games,issued_at,registration)
    if replay is not None:
        require(encoded(seal)==replay.read_bytes(), 'Original source, case values, frame or issuance changed')
    immutable_write(private/'statistical-controls.json',encoded(rows))
    project(seal,public)
    if replay is None:
        immutable_write(original,encoded(seal))
    return seal


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('database','private','public'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--replay',type=Path,help='Rebuild an existing frozen commitment without issuing a forecast.')
    a=parser.parse_args()
    print(json.dumps(run(a.database,a.private,a.public,replay=a.replay),indent=2))
