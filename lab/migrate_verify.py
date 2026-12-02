"""Independently align private workbook mirrors with Git blob-verified checkpoint inputs."""
import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha1, sha256
import json
from pathlib import Path
import sqlite3

from .migrate_reconcile import provider_id, read_rows

COMMIT = '6894e30222fd6523c31a4bcc726deadd91375fb3'
CHECKPOINT_TREE = '6f6c9a49d399914446b1753aff59e76fbbfceb43'
BOARD_BLOB = '58414b695b8937d78ff6dcf582da21b23889bb3f'


def git_blob(body):
    return sha1(b'blob ' + str(len(body)).encode() + b'\0' + body).hexdigest()


def checked_json(directory, entries, path):
    body = (directory / path).read_bytes()
    sha = git_blob(body)
    if sha != entries[path] or (path == 'output/data/week.json' and sha != BOARD_BLOB):
        raise ValueError(f'Git blob mismatch at {path}')
    return json.loads(body), dict(path=path, git_blob=sha, sha256=sha256(body).hexdigest())


def unique_insert(mapping, key, value):
    if any(s is None for s in key):
        raise ValueError(f'Missing source identity {key}')
    if key in mapping:
        raise ValueError(f'Nonunique source identity {key}')
    mapping[key] = value


def board_evidence(db, board, blob):
    source = {}
    for p in board['players']:
        for prop in p['props']:
            if prop['adj'] is None or prop.get('factor_binding_sha256') is None:
                continue
            key = (board['season'],board['week'],provider_id(p['game_id']),provider_id(p['id']),prop['key'],
                   blob,board['generated_at'],board['execution_model']['model'])
            fields = dict(base=prop['forecast_base'],factor=prop['mf'],forecast=prop['adj'],
                          team=p['team'],opponent=p['opp'],position=p['pos'],base_type=prop['forecast_base_source'],
                          peer_entries=prop['mf_n'])
            unique_insert(source,key,fields)
    results = {}
    for side in ('primary','comparison'):
        diffs = Counter()
        magnitude = Counter()
        missing = 0
        seen = set()
        for key, fields in db.execute('SELECT key_json, values_json FROM source_assertion '
                                     "WHERE cohort='current_classic' AND side=?",(side,)):
            key, fields = tuple(json.loads(key)), json.loads(fields)
            if key in seen:
                raise ValueError('Duplicated workbook current forecast identity')
            seen.add(key)
            if key not in source:
                missing += 1
                continue
            for field, witness in source[key].items():
                if fields[field] != witness:
                    diffs[field] += 1
                    if isinstance(witness,(int,float)) and isinstance(fields[field],(int,float)):
                        magnitude[field] = max(magnitude[field],abs(fields[field]-witness))
        results['primary' if side=='primary' else 'secondary'] = dict(
            matched_targets=len(seen)-missing,unmatched_mirror=missing,missing_mirror=len(set(source)-seen),
            differing_field_counts=dict(diffs),largest_absolute_numeric_differences=dict(magnitude))
    return results


def archived_evidence(db, directory, entries, inputs):
    records = list(read_rows(db,'secondary','Saved Factors'))
    weeks = sorted({int(r['Week']) for r in records})
    index = {}
    for week in weeks:
        archive,item = checked_json(directory,entries,f'output/data/archive/2026_w{week:02}.json')
        inputs.append(item)
        for p in archive['players']:
            for prop in p.get('props',[]):
                if prop.get('mf') is None:
                    continue
                identity = (archive['season'],archive['week'],provider_id(p['game_id']),provider_id(p['id']),
                            prop['key'],archive['saved_at'],item['git_blob'])
                evidence = dict(factor=prop['mf'],adjusted=prop['adj'],base=prop.get('proj'),
                                line=prop.get('line'),line_from=prop.get('line_from'))
                unique_insert(index,identity,evidence)
    seen = set()
    counts,diffs = Counter(),Counter()
    for r in records:
        identity = (2026,int(r['Week']),provider_id(r['Event ID']),provider_id(r['Player ID']),r['Category'],
                    r['Archive timestamp'],r['Archive Git blob'])
        if identity in seen:
            raise ValueError('Duplicated workbook archive identity')
        seen.add(identity)
        if identity not in index:
            counts['unmatched_mirror'] += 1
            continue
        vals = dict(factor=r['Saved factor'],base=r['Exact base (where retained)'],adjusted=r['Adjusted forecast'],
                    line=r['Saved line'],line_from=r['Line source'])
        counts['matched_targets'] += 1
        for field, witness in index[identity].items():
            if vals[field] != witness:
                diffs[field] += 1
    counts['source_factor_records_outside_mirror'] = len(set(index)-seen)
    outside = Counter(key[4] for key in set(index)-seen)
    return dict(counts=dict(counts),differing_fields=dict(diffs),outside_by_category=dict(outside),weeks=weeks)


def native_conflicts(db, directory, entries, inputs):
    conflicts = db.execute("""
        SELECT p.key_json,p.values_json,s.values_json
        FROM reconciliation r JOIN source_assertion p USING(cohort,key_json)
        JOIN source_assertion s USING(cohort,key_json)
        WHERE r.cohort='historical_native' AND p.side='primary' AND s.side='comparison'
        AND r.disposition='field_conflict'
    """)
    by_week = {}
    results = Counter()
    affected = set()
    for key, a, b in conflicts:
        season,week,event,player,category,blob = json.loads(key)
        if week not in by_week:
            weekly,item = checked_json(directory,entries,f'output/data/weeks/{season}_w{week:02}.json')
            inputs.append(item)
            index = {}
            for p in weekly['players']:
                unique_insert(index,(str(p['id']),str(p['game_id']),p['team'],p['opp']),p.get('st') or {})
            by_week[week] = (item['git_blob'],index)
        expected,index = by_week[week]
        if blob!=expected:
            raise ValueError('Workbook and pinned weekly revisions differ')
        a,b = json.loads(a),json.loads(b)
        stats = index[player,event,a['team'],a['opponent']]
        affected.add((event,player))
        results['conflict_rows'] += 1
        results['primary_value_null'] += int(a['actual'] is None)
        results['secondary_matches_literal_stat'] += int(category in stats and b['actual']==stats[category])
        results['offensive_snap_count_absent'] += int(stats.get('off_snp') is None)
    return dict(counts=dict(results),distinct_event_player_pairs=len(affected))


def player_game_evidence(db, directory, entries, inputs):
    columns = {
        'Off snaps':'off_snp','Team snaps':'tm_off_snp','Pass attempts':'pass_att',
        'Completions':'pass_cmp','Pass yards':'pass_yd','Pass TD':'pass_td','INT':'pass_int',
        'Rush attempts':'rush_att','Rush yards':'rush_yd','Targets':'rec_tgt',
        'Receptions':'rec','Rec yards':'rec_yd','Rush TD':'rush_td','Rec TD':'rec_td',
    }
    records = list(read_rows(db,'secondary','Player Game History'))
    index = {}
    for week in sorted({int(r['Week']) for r in records}):
        weekly,item = checked_json(directory,entries,f'output/data/weeks/2026_w{week:02}.json')
        inputs.append(item)
        games = {str(g['id']):{g['home'],g['away']} for g in weekly['games']}
        for p in weekly['players']:
            if p['pos'] not in ('QB','RB','WR','TE'):
                continue
            if games.get(str(p['game_id']))!={p['team'],p['opp']}:
                continue
            key = (weekly['week'],item['git_blob'],provider_id(p['game_id']),provider_id(p['id']),p['team'],p['opp'],p['pos'])
            unique_insert(index,key,p.get('st') or {})
    outcomes = Counter()
    seen = set()
    diffs = Counter()
    for r in records:
        key = (int(r['Week']),r['Weekly source blob'],provider_id(r['Game ID']),provider_id(r['Player ID']),
               r['Team'],r['Opponent'],r['Position'])
        if key in seen:
            raise ValueError('Duplicate workbook player-game key')
        seen.add(key)
        if key not in index:
            outcomes['unmatched_workbook'] += 1
            continue
        outcomes['matched_player_games'] += 1
        st = index[key]
        for field, native in columns.items():
            if r[field]!=st.get(native):
                diffs[native] += 1
            outcomes['literal_numeric_cells' if native in st and st[native] is not None else 'absent_or_null_cells'] += 1
        yds = (st['rec_yd']+st['rush_yd']) if st.get('rec_yd') is not None and st.get('rush_yd') is not None else None
        if r['Combined yards if complete']!=yds:
            diffs['combined_yards_complete'] += 1
        if r['Provider actual PPR'] is not None:
            actual_ppr = ((st.get('_presence') or {}).get('original_row') or {}).get('stats',{}).get('pts_ppr')
            if r['Provider actual PPR']!=actual_ppr:
                diffs['source_provider_ppr'] += 1
            outcomes['nonempty_provider_ppr_cells'] += 1
    outcomes['source_skill_rows_outside_mirror'] = len(set(index)-seen)
    return dict(counts=dict(outcomes),differing_fields=dict(diffs))


def quote_number(value):
    if value is None:
        return None
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError('Nonfinite offer term')
    return number


def offer_evidence(db, board):
    offers = {}
    for p in board['players']:
        for prop in p.get('props',[]):
            # Mirror preserves published DK primary lines and separate stored Sleeper lines.
            # Other line origins on the site can include the producer's own research reference.
            products = []
            if prop.get('line_from')=='dk' and prop.get('line') is not None:
                products.append(('dk',prop['line'],None,None))
            sleeper = prop.get('sleeper')
            if sleeper and sleeper.get('line') is not None:
                products.append(('sleeper',sleeper['line'],sleeper.get('over'),sleeper.get('under')))
            for book,line,over,under in products:
                key = (board['season'],board['week'],str(p['game_id']),str(p['id']),prop['key'],book,quote_number(line),'full_game',
                       board['generated_at'],board['history_admission']['forecast_cutoff_utc'])
                unique_insert(offers,key,(quote_number(over),quote_number(under)))
    seen = set()
    counts = Counter()
    for r in db.execute('SELECT * FROM checkpoint_offer'):
        key = (r['season'],r['week'],r['event_id'],r['player_id'],r['category'],r['book'],
               quote_number(r['threshold']),r['period'],r['board_issue_utc'],r['forecast_cutoff_utc'])
        if key in seen:
            raise ValueError('Repeated exact offer in workbook')
        seen.add(key)
        if key not in offers:
            counts['workbook_only'] += 1
            continue
        counts['matched_reported_offers'] += 1
        counts['price_pair_differences'] += int((quote_number(r['over_price']),quote_number(r['under_price']))!=offers[key])
        counts['missing_quote_time'] += int(r['quote_time_utc'] is None)
        counts['missing_venue_rule_revision'] += int(r['venue_rules_revision'] is None)
    counts['source_scope_outside_mirror'] = len(set(offers)-seen)
    return dict(counts=dict(counts))


def run(database, source_dir, tree_path):
    tree = json.loads(tree_path.read_bytes())
    # GitHub's commit-addressed tree response and the direct Git tree name both
    # occur in the retained caches. This exact tree is the pinned commit's root.
    if tree.get('sha') not in (COMMIT, CHECKPOINT_TREE) or tree.get('truncated') is not False:
        raise ValueError('A complete tree from the checkpoint revision is required')
    entries = {i['path']:i['sha'] for i in tree['tree'] if i['type']=='blob'}
    if entries.get('output/data/week.json') != BOARD_BLOB:
        raise ValueError('Board pin mismatch')
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory = sqlite3.Row
        board,item = checked_json(source_dir,entries,'output/data/week.json')
        inputs = [item]
        result = dict(commit=COMMIT,current_board=board_evidence(db,board,item['git_blob']),
                      player_games=player_game_evidence(db,source_dir,entries,inputs),offers=offer_evidence(db,board),
                      archived=archived_evidence(db,source_dir,entries,inputs),
                      conflicting_native_outcomes=native_conflicts(db,source_dir,entries,inputs))
    result['inputs'] = sorted({i['path']:i for i in inputs}.values(),key=lambda i:i['path'])
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database',type=Path,required=True)
    p.add_argument('--source-dir',type=Path,required=True)
    p.add_argument('--tree',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    args = p.parse_args()
    out = run(args.database,args.source_dir,args.tree)
    args.report.write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')


if __name__=='__main__':
    main()
