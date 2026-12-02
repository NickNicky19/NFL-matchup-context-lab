"""Compare source assertions and retain each row's exact lineage in the private import."""
from collections import Counter, defaultdict
from decimal import Decimal
import json
import math
import re

from .migrate_sources import meta_value, prior_revision, read_rows, row_projection
from .migrate_aggregates import compare_aggregates


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))


def provider_id(value):
    """Excel stores the same provider ID as text in one mirror and integral numbers in another."""
    if isinstance(value, str) and re.fullmatch('[0-9]+', value):
        return value
    if isinstance(value, (float, int)) and not isinstance(value, bool) and int(value) == value and value >= 0:
        return str(int(value))
    return None


def lookup_unique(rows, fields, value):
    grouped = defaultdict(set)
    for r in rows:
        grouped[tuple(str(r[f]) for f in fields)].add(r[value])
    return {k:next(iter(v)) for k,v in grouped.items() if len(v)==1}


RATE = {'primary':'exploratory-rate-candidate-v0','secondary':'OAR-DIAG-v1'}
KEY_FIELDS = {
    'current_classic': ['season','week','event_provider_id','player_provider_id','category',
                       'board_blob','issue_utc','model'],
    'current_rate': ['season','week','event_provider_id','player_provider_id','category',
                     'reference_board_blob','reference_issue_utc'],
    'historical_native': ['season','week','event_provider_id','player_provider_id','category','weekly_blob'],
    'archived_factor': ['season','week','event_provider_id','player_provider_id','category','archive_timestamp'],
    'defensive_index': ['season','week','defense','position','category'],
    'team_scoring': ['season','week','team'],
    'games': ['season','week','event_provider_id','away','home'],
    'injuries': ['season','week','event_provider_id','player_provider_id','board_blob','issue_utc'],
    'historical_rate': ['season','week','event_provider_id','player_provider_id','category','weekly_blob'],
    'weekly_coverage': ['season','week'],
    'category_current': ['season','week','category','board_blob'],
    'situational_splits': ['season','as_of_week','team','condition_definition'],
    'environment_studies': ['source_period','comparison_definition'],
    'reviewed_ablation': ['season','cohort','category','review_commit'],
    'selection_controls': ['season','cohort','product','strength','review_commit'],
    'factor_trace': ['target_binding_sha256','manifest_binding_sha256','player_provider_id','category'],
}
# A common target may legitimately carry two different products or incompletely linked vintages.
# Only these studies have a source revision and compatible field contract for an exact comparison.
EXACT_COHORTS = {'current_classic','historical_native','injuries','factor_trace',
                 'reviewed_ablation','selection_controls','category_current'}


class Reconciliation:
    def __init__(self, db):
        self.db = db
        self.index = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        self.unbound = defaultdict(Counter)
        self.rate_pairs = []
        self.db.executescript("""
        CREATE TABLE source_assertion (
            id INTEGER PRIMARY KEY, cohort TEXT NOT NULL, side TEXT NOT NULL,
            sheet_id INTEGER NOT NULL, row_number INTEGER NOT NULL, key_json TEXT NOT NULL,
            values_json TEXT NOT NULL, model TEXT, source_revision TEXT, origin TEXT,
            FOREIGN KEY(sheet_id,row_number) REFERENCES source_row(sheet_id,row_number)
        );
        CREATE TABLE reconciliation (
            cohort TEXT NOT NULL, key_json TEXT NOT NULL, disposition TEXT NOT NULL,
            primary_count INTEGER NOT NULL, comparison_count INTEGER NOT NULL, differing_fields TEXT NOT NULL,
            PRIMARY KEY(cohort,key_json)
        ) WITHOUT ROWID;
        """)

    def add(self, cohort, side, row, key, values, *, model=None, revision=None, origin=None):
        if len(key) != len(KEY_FIELDS[cohort]):
            raise ValueError(f'Shape error in {cohort} identity')
        self.db.execute('INSERT INTO source_assertion'
                        '(cohort,side,sheet_id,row_number,key_json,values_json,model,source_revision,origin) '
                        'VALUES (?,?,?,?,?,?,?,?,?)',
                        (cohort,side,row['_sheet_id'],row['_row'],encoded(key),encoded(values),
                         model,revision,origin))
        if any(part is None or part=='' for part in key):
            self.unbound[cohort][side] += 1
        else:
            self.index[cohort][tuple(key)][side].append(values)

    def summarize(self):
        summaries = {}
        for cohort, groups in self.index.items():
            counts = Counter()
            diff_counts = Counter()
            for key, sides in groups.items():
                a, b = sides['primary'], sides['comparison']
                diffs = []
                if len(a)>1 or len(b)>1:
                    state = 'ambiguous_repeated_key'
                elif not a or not b:
                    state = 'primary_only' if a else 'comparison_only'
                else:
                    x,y = a[0], b[0]
                    if x.keys() != y.keys():
                        raise ValueError(f'Projection fields differ in {cohort}')
                    diffs = sorted(k for k in x if x[k] != y[k])
                    diff_counts.update(diffs)
                    if cohort in EXACT_COHORTS:
                        state = 'field_conflict' if diffs else 'same_compared_fields'
                    else:
                        state = 'distinct_assertions_differ' if diffs else 'distinct_assertions_agree'
                    if cohort == 'current_rate':
                        self.rate_pairs.append((key[4],x,y))
                counts[state] += 1
                self.db.execute('INSERT INTO reconciliation VALUES (?,?,?,?,?,?)',
                                (cohort,encoded(key),state,len(a),len(b),encoded(diffs)))
            summaries[cohort] = dict(key_fields=KEY_FIELDS[cohort],counts=dict(counts),
                                     missing_key_rows=dict(self.unbound[cohort]),
                                     differing_field_counts=dict(diff_counts))
        return summaries


def collect_current(db, comp, role, board, season):
    is_p = role=='primary'
    side = 'primary' if is_p else 'comparison'
    title = 'Current players' if is_p else 'Current Players'
    links = lookup_unique(read_rows(db,'primary','Factor links'),
                          ('Player ID','Game ID','Category'),'Reference model') if is_p else {}
    for row in read_rows(db,role,title):
        event = provider_id(row['Game ID'])
        player = provider_id(row['Player ID'])
        stat = row['Stat' if is_p else 'Category']
        key = (season,int(row['Week']),event,player,stat)
        model = links.get((player,event,stat)) if is_p else row['Source version']
        blob = row['Source blob'] if is_p else board
        issue = row['Source board time' if is_p else 'Forecast issue UTC']
        base_headers = ['Exact base','Classic factor','Classic forecast','Base type'] if is_p else [
            'Base','Classic factor','Classic forecast','Base source']
        fields = ['base','factor','forecast','base_type','team','opponent','position','peer_entries']
        base_headers += ['Team','Opponent','Position', 'Peer player-games' if is_p else 'Classic peers']
        comp.add('current_classic',side,row,(*key,blob,issue,model),row_projection(row,base_headers,fields),
                 model=model,revision=blob,origin=issue)
        rate_headers = (['Research factor','Research forecast','Research distinct games','Target rate games']
                        if is_p else ['Rate factor (shadow)','Shadow forecast','Rate peer games','Target rate games'])
        vals = row_projection(row,rate_headers,['factor','forecast','peer_games','target_history'])
        comp.add('current_rate',side,row,(*key,blob,issue),vals,model=RATE[role],revision=blob)


def collect_history(db, comp, role, season):
    is_p = role=='primary'
    side = 'primary' if is_p else 'comparison'
    title = 'Player week history' if is_p else 'Player Factor History'
    current_weeks = {int(r['Week']) for r in read_rows(db,role,'Current Players')} if not is_p else set()
    for row in read_rows(db,role,title):
        blob = prior_revision(row['Weekly source blob' if is_p else 'Research provenance'])
        event, player = provider_id(row['Game ID']),provider_id(row['Player ID'])
        key = (season,int(row['Week']),event,player,row['Stat' if is_p else 'Category'])
        if not is_p and int(row['Week']) in current_weeks:
            continue  # Current reference forecasts cannot have postgame native outcomes here.
        # Primary historic view also contains rows with no retained weekly witness.
        values = row_projection(row,['Known actual','Position','Team','Opponent'],
                                ['actual','position','team','opponent'])
        comp.add('historical_native',side,row,(*key,blob),values,revision=blob)
        if is_p and row['Saved factor'] is not None:
            hit = re.search(r'Retained archive ([^;]+);',row['Saved origin scope'] or '')
            origin = hit[1] if hit else None
            vals = row_projection(row,['Saved factor','Saved base','Saved adjusted'],
                                  ['factor','base','adjusted'])
            comp.add('archived_factor',side,row,(*key,origin),vals,
                     model=row['Saved model tag'],origin=origin)
        if not is_p:
            vals = row_projection(row,['Rate factor (shadow)','Peer distinct games','Target rate games'],
                                  ['factor','peer_games','target_history'])
            comp.add('historical_rate',side,row,(*key,blob),vals,model=RATE[role],revision=blob)

    if is_p:
        # Bind this target to a retained native row only when it has exactly one weekly revision.
        weekly = lookup_unique(read_rows(db,role,title),
                               ('Week','Game ID','Player ID','Stat'),'Weekly source blob')
        for row in read_rows(db,role,'Research player history'):
            key = (season,int(row['Week']),provider_id(row['Game ID']),provider_id(row['Player ID']),row['Category'])
            lookup = tuple(str(row[f]) for f in ('Week','Game ID','Player ID','Category'))
            blob = prior_revision(weekly.get(lookup))
            vals = row_projection(row,['Research rate factor','Distinct peer games','Target prior games'],
                                  ['factor','peer_games','target_history'])
            comp.add('historical_rate',side,row,(*key,blob),vals,model=RATE[role],revision=blob)
    else:
        for row in read_rows(db,role,'Saved Factors'):
            key = (season,int(row['Week']),provider_id(row['Event ID']),provider_id(row['Player ID']),
                   row['Category'],row['Archive timestamp'])
            vals = row_projection(row,['Saved factor','Exact base (where retained)','Adjusted forecast'],
                                  ['factor','base','adjusted'])
            comp.add('archived_factor',side,row,key,vals,revision=row['Archive Git blob'],
                     origin=row['Archive timestamp'],model=row['Model attribution'])


def collect_teams(db, comp, role, board, season):
    is_p = role=='primary'
    side = 'primary' if is_p else 'comparison'
    title = 'Defense ranks' if is_p else 'Defense Rankings'
    for r in read_rows(db,role,title):
        headers = (['Rate index','Raw ratio','Rank (1 toughest)','Peer observations','Distinct games','Denominator']
                   if is_p else ['Conditional rate index','Raw ratio','Rank (1 toughest)','Peer player-games',
                                 'Distinct games','Opportunity measure'])
        vals = row_projection(r,headers,['index','ratio','rank','peer_entries','games','denominator'])
        key = (season,int(r['As-of week' if is_p else 'Forecast week']),r['Opponent' if is_p else 'Defense'],
               r['Position'],r['Stat' if is_p else 'Category'])
        comp.add('defensive_index',side,r,key,vals,model=RATE[role])
    title = 'Team score ranks' if is_p else 'Team Rankings'
    for r in read_rows(db,role,title):
        key = (season,int(r['As-of week' if is_p else 'As-of forecast week']),r['Team'])
        headers = (['Defense rank (1 toughest)','Offense rank (1 strongest)','Defense points index',
                    'Offense points index','Prior mean points allowed','Prior mean points scored','Completed prior games']
                   if is_p else ['Defense rank','Offense rank','Defense points ratio','Offense points ratio',
                                 'Raw points allowed/game','Raw points scored/game','Completed games'])
        vals = row_projection(r,headers,['defense_rank','offense_rank','defense_index','offense_index','pa','pf','games'])
        comp.add('team_scoring',side,r,key,vals)
    title = 'Game context' if is_p else 'Game Context'
    for r in read_rows(db,role,title):
        key = (r['Season'],r['Week'],provider_id(r['Game ID' if is_p else 'Event ID']),r['Away'],r['Home'])
        headers = ['Venue','Location','Roof source' if is_p else 'Roof code',
                   'Observed temperature F' if is_p else 'Observed temperature °F',
                   'Observed wind mph','Away points','Home points']
        comp.add('games',side,r,key,row_projection(r,headers,['venue','location','roof_code','temp_f','wind_mph','away_pts','home_pts']))
    title = 'Injury feed' if is_p else 'Injury Watch'
    for r in read_rows(db,role,title):
        blob = r['Source blob'] if is_p else board
        issue = r['Source board time' if is_p else 'Board issue UTC']
        key = (season,int(r['Week']),provider_id(r['Game ID' if is_p else 'Event ID']),provider_id(r['Player ID']),blob,issue)
        headers = ['Board injury status','Source report status' if is_p else 'Report status',
                   'Source report timestamp' if is_p else 'Report date','Depth','Reported snap share','Team','Opponent']
        vals = row_projection(r,headers,['board_status','report_status','report_time','depth','snap_share','team','opponent'])
        # Keep the source observations untouched. Align only this explicit absent-flag representation.
        for field in ('board_status','report_status'):
            if vals[field] == 'NOT_REPORTED':
                vals[field] = None
        comp.add('injuries',side,r,key,vals,revision=blob,origin=issue)


def collect_traces(db, comp):
    for role,title,manifest in [('primary','Factor links','Input manifest binding'),
                                ('audit','Player factors','Feature manifest SHA256')]:
        for r in read_rows(db,role,title):
            key = (r['Target binding SHA256'],r[manifest],provider_id(r['Player ID']),r['Category'])
            vals = row_projection(r,['Team','Opponent','Position'],['team','opponent','position'])
            side = 'primary' if role=='primary' else 'comparison'
            comp.add('factor_trace',side,r,key,vals,revision=r[manifest])


def support_summary(pairs):
    counts = defaultdict(Counter)
    for category, a, b in pairs:
        status = (a['factor'] is not None,b['factor'] is not None)
        key = {(True,True):'both',(True,False):'primary_only',(False,True):'secondary_only',
               (False,False):'neither'}[status]
        for group in (category,'ALL'):
            c = counts[group]
            c['targets'] += 1
            c[key] += 1
            c['same_supported_factor'] += int(all(status) and a['factor']==b['factor'])
            c['primary_numerical_challenger'] += int(a['forecast'] is not None)
            c['secondary_numerical_challenger'] += int(b['forecast'] is not None)
    return {k:dict(v) for k,v in sorted(counts.items())}


def pilot_evidence(db):
    fields = ['Alpha 0','Alpha .5','Alpha 1','Pilot forecast']
    gross = Counter()
    errors = defaultdict(list)
    games = set()
    strict_raw_errors = []
    for row in read_rows(db,'secondary','Pilot Evaluation'):
        gross['opportunities'] += 1
        if row['Base state'] != 'ok':
            continue
        gross['literal_pairs'] += 1
        if row['Known outcome'] is None:
            continue
        gross['known_literal_outcomes'] += 1
        if 9 <= row['Week'] <= 12 and row['Alpha 0'] is not None:
            strict_raw_errors.append(abs(Decimal(str(row['Alpha 0'])) - Decimal(str(row['Known outcome']))))
        if any(row[f] is None for f in fields):
            continue
        gross['matched_supported_known'] += 1
        games.add((int(row['Week']), provider_id(row['Event ID'])))
        for f in fields:
            errors[f].append(row[f]-row['Known outcome'])
    measures = {}
    for f, es in errors.items():
        measures[f] = dict(mae=round(sum(abs(x) for x in es)/len(es),6),
                           rmse=round(math.sqrt(sum(x*x for x in es)/len(es)),6),
                           signed_bias=round(sum(es)/len(es),6))
    strict_mae = str(sum(strict_raw_errors) / len(strict_raw_errors)) if strict_raw_errors else None
    return dict(counts=dict(gross),distinct_matched_games=len(games),scores=measures,
                w9_w12_all_known_literal_raw=dict(n=len(strict_raw_errors),mae_decimal=strict_mae),
                population='Matched W6–12 literal passing-yard pairs with a known outcome and four saved point values.')


def reconcile(db):
    comp = Reconciliation(db)
    primary_blob = meta_value(db,'primary','Read me','Source board Git blob')
    secondary_blob = meta_value(db,'secondary','Overview','Current board source')
    for role, board in [('primary',primary_blob),('secondary',secondary_blob)]:
        context = 'Game context' if role=='primary' else 'Game Context'
        seasons = {int(r['Season']) for r in read_rows(db,role,context)}
        if len(seasons)!=1:
            raise ValueError(f'A single-season mirror is required for unlabelled {role} rows')
        season, = seasons
        collect_current(db,comp,role,board,season)
        collect_history(db,comp,role,season)
        collect_teams(db,comp,role,board,season)
        compare_aggregates(db,comp,role,season,board)
    collect_traces(db,comp)
    summaries = comp.summarize()
    db.executescript("""
    CREATE INDEX by_assertion_identity ON source_assertion(cohort,key_json,side);
    CREATE INDEX by_assertion_row ON source_assertion(sheet_id,row_number);
    CREATE VIEW canonical_checkpoint_forecast AS
        SELECT a.key_json,a.values_json,a.model,a.source_revision,a.origin,
               a.sheet_id,a.row_number
        FROM source_assertion a JOIN reconciliation r USING(cohort,key_json)
        WHERE a.cohort='current_classic' AND a.side='primary'
          AND r.disposition='same_compared_fields';
    """)
    return dict(comparisons=summaries,current_rate_support=support_summary(comp.rate_pairs),
                saved_pilot_evaluation=pilot_evidence(db))
