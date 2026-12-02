"""Build the private append-only event and player warehouse from a verified source cache."""
import argparse
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .export_history import observed_stats

ROOT = Path(__file__).resolve().parents[1]
MODEL = 'sleeper-matchup-classic-verified-history-v3'
CATEGORIES = {
    'pass_yd': ('Passing yards', 'yardage'), 'pass_td': ('Passing touchdowns', 'count'),
    'pass_cmp': ('Completions', 'count'), 'pass_att': ('Pass attempts', 'count'),
    'pass_int': ('Interceptions', 'count'), 'rush_yd': ('Rushing yards', 'yardage'),
    'rush_att': ('Rushing attempts', 'count'), 'rec': ('Receptions', 'count'),
    'rec_yd': ('Receiving yards', 'yardage'), 'rush_rec_yd': ('Rush + receiving yards', 'yardage'),
    'anytime_td': ('Anytime touchdown', 'event'), 'fpts': ('Inherited chart-PPR', 'scoring_contract'),
}
TEAMS = set('ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS'.split())
ALIASES = {'JAC': 'JAX', 'WSH': 'WAS', 'LA': 'LAR'}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def open_store(path):
    db = sqlite3.connect(path)
    db.executescript((ROOT / 'schemas/history.sql').read_text())
    # Each revision is inserted once in a single transaction. Original observations are write-once.
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for operation in ('UPDATE', 'DELETE'):
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS freeze_{table}_{operation} BEFORE {operation} ON "{table}"
                        BEGIN SELECT RAISE(ABORT, 'append-only evidence'); END''')
    with db:
        db.executemany('INSERT OR IGNORE INTO category VALUES(?,?,?)', ((k, *v) for k, v in CATEGORIES.items()))
        db.execute('INSERT OR IGNORE INTO model VALUES(?,?,?)', (MODEL, 'Website', 'published point'))
        db.executemany('INSERT OR IGNORE INTO team VALUES(?)', ((t,) for t in sorted(TEAMS)))
        reg = ROOT / 'registry/experiments.json'
        if reg.is_file():
            for item in json.loads(reg.read_bytes())['experiments']:
                db.execute('INSERT OR IGNORE INTO experiment VALUES(?,?,?)',
                           (item['id'], json.dumps(item, sort_keys=True), item['state']))
    return db


def clock(db, source, locator, scope, kickoff, persisted, cutoff=None, issued=None, collected=None):
    # The local first persistence clock proves only availability here, from this instant.
    return db.execute('''INSERT INTO evidence_clock
        (source_id,locator,scope,event_time,collected_at,cutoff,issued_at,persisted_at)
        VALUES(?,?,?,?,?,?,?,?)''', (source, locator, scope, kickoff, collected, cutoff, issued, persisted)).lastrowid


def native_actual(stats, category, played):
    if not played:
        return None, 'PARTICIPATION_UNVERIFIED'
    if category in ('anytime_td', 'fpts'):
        return None, 'CONTRACT_UNRESOLVED'
    value = stats.get(category)
    if category == 'rush_rec_yd':
        yards = [stats.get(k) for k in ('rush_yd', 'rec_yd')]
        value = sum(yards) if all(map(finite, yards)) else None
    return (value, 'NATIVE_KNOWN') if finite(value) else (None, 'FIELD_UNREPORTED')


def write_board(db, data, source, persisted, current, collected=None):
    season, week = int(data['season']), int(data['week'])
    scope = 'PUBLISHED_SOURCE_REVISION' if current else 'LATER_RETAINED_WEEK'
    issued = data.get('generated_at') if current else None
    cutoff = data.get('history_admission', {}).get('forecast_cutoff_utc') if current else None
    if current and data['execution_model']['model'] != MODEL:
        raise ValueError('unregistered point model')
    for raw in sorted(TEAMS | set(ALIASES)):
        db.execute('INSERT OR IGNORE INTO franchise_map VALUES(?,?,?,?)',
                   ('website', raw, season, ALIASES.get(raw, raw)))
    games = {}
    for i, game in enumerate(data['games']):
        gid = str(game['id'])
        if gid in games or not gid.isdecimal():
            raise ValueError('missing or duplicate event identity')
        home, away = (ALIASES.get(game[k], game[k]) for k in ('home','away'))
        key, ko = 'espn:'+gid, game.get('kickoff')
        games[gid] = key, home, away, ko
        db.execute('INSERT OR IGNORE INTO event VALUES(?,?,?)', (key,'espn',gid))
        venue = game.get('venue') or None
        stadium = 'website-name:'+venue if venue else None
        if stadium:
            db.execute('INSERT OR IGNORE INTO stadium VALUES(?,?)', (stadium,venue))
        ev = clock(db, source, f'/games/{i}', scope, ko, persisted, cutoff, issued, collected)
        db.execute('INSERT INTO schedule VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                   (key,season,week,home,away,ko,stadium,game.get('home_score'),game.get('away_score'),game.get('state'),ev))
    seen = set()
    for i, player in enumerate(data['players']):
        locator = f'/players/{i}'
        game = games.get(str(player.get('game_id')))
        pid = str(player.get('id') or '')
        team, opp = (ALIASES.get(player.get(k), player.get(k)) for k in ('team','opp'))
        if not pid or not game or {team,opp} != set(game[1:3]) or (isinstance(player.get('home'), bool) and player['home'] != (team == game[1])):
            db.execute('INSERT INTO quality_finding VALUES(?,?,?)', (source,locator,'unresolved event membership'))
            continue
        identity = game[0], pid
        if identity in seen:
            raise ValueError(f'duplicate player-event in {scope}')
        seen.add(identity)
        key = 'sleeper:'+pid
        db.execute('INSERT OR IGNORE INTO player VALUES(?)', (key,))
        ev = clock(db, source, locator, scope, game[3], persisted, cutoff, issued, collected)
        db.execute('INSERT INTO player_identity VALUES(?,?,?,?)', ('sleeper',pid,key,ev))
        if player.get('espn_id'):
            db.execute('INSERT INTO player_identity VALUES(?,?,?,?)', ('espn',str(player['espn_id']),key,ev))
        db.execute('INSERT INTO membership VALUES(?,?,?,?,?,?,?)', (game[0],key,team,opp,player.get('pos'),player.get('name'),ev))
        if not current:
            stats = observed_stats(player)
            played = any(finite(stats.get(k)) and stats[k] > 0 for k in ('gp','off_snp'))
            vals = [stats.get(k) if finite(stats.get(k)) else None for k in ('off_snp','tm_off_snp','routes','rush_att','rec_tgt','pass_att')]
            db.execute('INSERT INTO participation VALUES(?,?,?,?,?,?,?,?,?)', (ev,'PLAYED_EVIDENCE' if played else 'UNKNOWN',*vals,'UNKNOWN'))
            db.executemany('INSERT INTO actual VALUES(?,?,?,?)', ((ev,c,*native_actual(stats,c,played)) for c in CATEGORIES))
            continue
        report = player.get('inj_report') or {}
        if report or player.get('injury'):
            db.execute('INSERT INTO injury VALUES(?,?,?,?,?,?)', (ev,report.get('date'),report.get('status'),player.get('injury'),None,'BOARD_SUBJECT'))
        for j, prop in enumerate(player.get('props') or []):
            cat = prop['key']
            if cat not in CATEGORIES:
                raise ValueError('unregistered category')
            if finite(prop.get('adj')) and cat not in ('anytime_td','fpts'):
                db.execute('INSERT INTO forecast VALUES(?,?,?,?,?,?,?,?,?)',
                           (ev,cat,MODEL,prop.get('forecast_base_source'),prop.get('forecast_base'),prop['adj'],
                            prop.get('mf'),prop.get('factor_binding_sha256'),'Website issued board'))
                db.execute('INSERT INTO player_factor VALUES(?,?,?,?,?,?,?)',
                           (ev,cat,MODEL,prop.get('mf'),prop.get('mf_n'),prop.get('factor_binding_sha256'),'PUBLISHED'))
            # Keep the exact selected book separate from the separate nested venue quotation.
            nested = prop.get('sleeper') or {}
            sightings = [(prop.get('line_from'), prop.get('line'), 'line'), ('sleeper', nested.get('line'), 'sleeper')]
            bound = {}
            for book, line, field in sightings:
                if book not in ('dk', 'sleeper') or not finite(line):
                    continue
                token = book, format(Decimal(str(line)).normalize(), 'f')
                if token not in bound:
                    priced = book == 'sleeper' and nested.get('line') == line
                    bound[token] = db.execute(
                        '''INSERT INTO offer(subject,category_id,book,line,period,settlement,price_over,price_under)
                           VALUES(?,?,?,?,?,?,?,?)''', (ev, cat, *token, 'full_game', 'UNVERIFIED',
                           nested.get('over') if priced else None, nested.get('under') if priced else None)
                    ).lastrowid
                db.execute('INSERT INTO offer_observation VALUES(?,?)', (bound[token], f'{locator}/props/{j}/{field}'))


def build(db, cache_revision, persisted=None):
    persisted = persisted or datetime.now(timezone.utc).isoformat()
    manifest = json.loads((cache_revision / 'sources.json').read_bytes())
    with db:
        for item in manifest['files']:
            path = item['path']
            data = (cache_revision / path).read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            blob = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
            if (blob,digest,len(data)) != (item['git_blob'],item['sha256'],item['bytes']):
                raise ValueError(f'changed cache entry {path}')
            key = manifest['source_repository'],manifest['revision'],path
            known = db.execute('SELECT sha256 FROM source_file WHERE repository=? AND revision=? AND path=?', key).fetchone()
            if known:
                if known[0] != digest:
                    raise ValueError('immutable source revision conflict')
                continue
            source = db.execute('INSERT INTO source_file(repository,revision,path,blob,sha256,bytes) VALUES(?,?,?,?,?,?)',
                                (*key,blob,digest,len(data))).lastrowid
            if path == 'output/data/week.json' or path.startswith('output/data/weeks/'):
                stamp = cache_revision/'capture'/(hashlib.sha256(path.encode()).hexdigest()+'.json')
                capture = json.loads(stamp.read_bytes()) if stamp.exists() else {}
                if capture and (capture.get('git_blob'),capture.get('path')) != (blob,path):
                    raise ValueError('collection receipt does not bind input')
                write_board(db,json.loads(data),source,persisted,path=='output/data/week.json',capture.get('collected_at'))
    return {t: db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in
            ('source_file','event','schedule','team','player','membership','participation','actual','forecast','player_factor','offer','injury','quality_finding')}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', type=Path,required=True)
    p.add_argument('--cache-revision',type=Path,required=True)
    a = p.parse_args()
    db = open_store(a.database)
    try:
        print(json.dumps(build(db,a.cache_revision),indent=2))
    finally:
        db.close()


if __name__ == '__main__':
    main()
