"""Validate later-sourced event candidates for the pinned W13 Classic peer history."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import gzip
import io
import json
from pathlib import Path
from zipfile import ZipFile

from .environment_io import REGISTRY, obtain, sealed
from .handoff_replay import EVIDENCE, PACKAGE
from .reviewed import BOARD, BOARD_SHA, SUCCESSOR, checked_repo_file, digest, encode

IDENTITIES = {
    'playerids.csv': dict(bytes=2643804, sha256='e511ecb282c1e5a42d27c4d4398c6be45355d8f4ea29371bf329283d668d3dcd',
                          git_blob='2ad09669fc90bac3ac170111feb00421d2f3c257',
                          url='https://raw.githubusercontent.com/dynastyprocess/data/a606ce394a06ff2fe65e708a074388a0e1aaa3a6/files/db_playerids.csv'),
    'players.csv.gz': dict(bytes=2628992, sha256='b9769e24682296eee80c8309b61540c851003246e82e161c354e250ab2cd588b',
                          url='https://github.com/nflverse/nflverse-data/releases/download/players/players.csv.gz',
                          asset_id=820818088,updated_at='2026-12-02T05:46:19Z')
}
STATS = {'pass_cmp':('completions',),'pass_att':('attempts',),'pass_yd':('passing_yards',),
         'pass_td':('passing_tds',),'pass_int':('passing_interceptions',),'rush_yd':('rushing_yards',),
         'rush_att':('carries',),'rec':('receptions',),'rec_yd':('receiving_yards',),
         'rush_rec_yd':('rushing_yards','receiving_yards')}


def csv_rows(raw, zipped=False):
    return csv.DictReader(io.StringIO((gzip.decompress(raw) if zipped else raw).decode('utf-8-sig')))


def team(label):
    return {'LAR':'LA','JAC':'JAX','WSH':'WAS'}.get(label,label)


def present(value):
    return value not in (None, '', 'NA', 'N/A')


def unique_player(map_a, map_b):
    """Admit only a single distinct candidate across reported links."""
    candidates = map_a | map_b
    if len(candidates) != 1:
        return None, 'Conflicting player IDs' if candidates else 'Missing player ID'
    return next(iter(candidates)), 'Both ID paths' if map_a and map_b else 'One ID path'


def run(repo, cache, fetch, private_path=None):
    lock = json.loads(REGISTRY.read_bytes())
    schedule = lock['schedule_blobs']['checkpoint']
    stats = lock['releases']['stats_player_week_2026.csv.gz']
    inputs = dict(IDENTITIES, **{schedule['git_blob']+'.csv':schedule, 'stats_player_week_2026.csv.gz':stats})
    raw = {key:obtain(cache/key, spec, fetch) for key,spec in inputs.items()}
    package = checked_repo_file(repo,SUCCESSOR,EVIDENCE+'nfl_matchup_context_package_20261202.zip',PACKAGE)
    with ZipFile(io.BytesIO(package)) as z:
        peers = z.read('nfl_matchup_context_20261202/raw_results/unique_included_peer_diagnostics.csv')
    if digest(peers) != 'b8df6c6e2280f316ea6f749b22ce2abb0614c4f710451906a454360dc889cc47':
        raise ValueError('Peer history digest disagrees')
    board = json.loads(checked_repo_file(repo,BOARD,'output/data/week.json',BOARD_SHA))
    target_espn = {str(p['id']):p.get('espn_id') for p in board['players']}
    gsis_for_sleeper, gsis_for_espn = defaultdict(set), defaultdict(set)
    for r in csv_rows(raw['playerids.csv']):
        if present(r['sleeper_id']) and present(r['gsis_id']):
            gsis_for_sleeper[r['sleeper_id']].add(r['gsis_id'])
    for r in csv_rows(raw['players.csv.gz'],True):
        if present(r['espn_id']) and present(r['gsis_id']):
            gsis_for_espn[r['espn_id']].add(r['gsis_id'])
    games, boxes = defaultdict(list), defaultdict(list)
    for r in csv_rows(raw[schedule['git_blob']+'.csv']):
        if r['game_type']=='REG':
            for local, remote in [('home_team','away_team'),('away_team','home_team')]:
                games[(r['season'],r['week'],team(r[local]),team(r[remote]))].append(r)
    for r in csv_rows(raw['stats_player_week_2026.csv.gz'],True):
        if r['season_type']=='REG':
            boxes[(r['player_id'],r['season'],r['week'],r['game_id'],team(r['team']),team(r['opponent_team']))].append(r)
    results = []
    for peer in csv_rows(peers):
        key = (peer['season'],peer['week'],team(peer['team']),team(peer['opponent']))
        candidate = games[key][0] if len(games[key]) == 1 else None
        native_id = peer['event_id'] or None
        gsis, method = unique_player(gsis_for_sleeper[peer['player_id']],gsis_for_espn[target_espn.get(peer['player_id'])])
        gsis_game = candidate['game_id'] if candidate else None
        espn = candidate['espn'] if candidate and present(candidate['espn']) else None
        event_state = 'No unique schedule match'
        if espn:
            if native_id is None:
                event_state = 'Later schedule candidate'
            else:
                event_state = 'Agrees with original' if espn == native_id else 'Original ID conflict'
        outcome = None
        box = boxes[(gsis, *key[:2],gsis_game,*key[2:])] if gsis and candidate else []
        status = 'No unique player-game row'
        if len(box)==1:
            row = box[0]
            cols = STATS[peer['category']]
            if not all(present(row[c]) for c in cols):
                status = 'Component unavailable'
            else:
                outcome = sum(Decimal(row[c]) for c in cols)
                status = 'Statistic agrees' if Decimal(peer['actual']) == outcome else 'Statistic differs'
            if row['position'] != peer['position']:
                status = 'Role differs'
        results.append(dict(player_id=peer['player_id'],season=int(peer['season']),week=int(peer['week']),
                            team=peer['team'],opponent=peer['opponent'],category=peer['category'],
                            native_event=native_id,candidate_game=gsis_game,candidate_espn=espn,
                            event_state=event_state,player_key_state=method,gsis=gsis,
                            box_state=status,recorded_actual=peer['actual'],
                            comparison_actual=str(outcome) if outcome is not None else None))
    strata = {}
    for group, population in (('explicit_event',[r for r in results if r['native_event']]),
                              ('missing_event',[r for r in results if r['native_event'] is None])):
        strata[group] = dict(peer_category_rows=len(population),
            distinct_candidate_games=len({r['candidate_game'] for r in population if r['candidate_game']}),
            distinct_players=len({r['player_id'] for r in population}),
            event_states=Counter(r['event_state'] for r in population),
            box_states=Counter(r['box_state'] for r in population),
            player_key_states=Counter(r['player_key_state'] for r in population))
    detail = encode(results) + b'\n'
    if private_path:
        sealed(private_path,detail)
    return dict(schema_version=1, study='w13-peer-event-crosswalk-v1',season=2026,forecast_week=13,
                state='LATER_RECONCILIATION_ONLY',strata=strata,comparison_detail_sha256=digest(detail),
                native_peer_sha256=digest(peers), board_commit=BOARD, inputs=inputs)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--private-rows',type=Path)
    p.add_argument('--fetch',action='store_true')
    a = p.parse_args()
    print(json.dumps(run(a.repo,a.cache,a.fetch,a.private_rows),sort_keys=True,indent=2))
