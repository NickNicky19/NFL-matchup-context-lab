"""Week 13 frozen team counts and a separate owner-card statistical reconciliation."""
import argparse
from collections import Counter
import csv
from decimal import Decimal
from fractions import Fraction
import gzip
from hashlib import sha256
from io import StringIO
import json
from math import sqrt
from pathlib import Path
import re
from statistics import mean
from subprocess import check_output
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from . import expanded_controls_issue as original
from .reproduce_rates import team_code
from .s81a_expanded import punter_rows, table
from .s84_punt import ORIGINAL_SHA, ROOT, digest, load, require
from .selection_policy import encoded

SUNDAY_SHA = '7a5c28b698328566b82c84773a11d8f3395d1a144f00a93904d0fb36726990e3'


def final_punts(book_text):
    # Scope to the explicit final team table. Halftime has a separate, similar line.
    after = book_text.split('Final Team Statistics')
    require(len(after) == 2, 'Missing or repeated final team table')
    line, = re.findall(r'^PUNTS Number and Average\s+([^\n]+)$', after[1], re.M)
    values = re.fullmatch(r'(\d+)-\d+(?:\.\d+)?\s+(\d+)-\d+(?:\.\d+)?\s*', line)
    require(values is not None, 'Malformed final punt row')
    return tuple(map(int, values.groups()))


def check_review(path):
    require(path.stat().st_size == 254148 and digest(path) == SUNDAY_SHA, 'Different Sunday archive')
    with ZipFile(path) as z:
        require(z.testzip() is None, 'Invalid private archive')
        for rec in json.loads(z.read('MANIFEST.json'))['files']:
            raw = z.read(rec['path'])
            require(len(raw) == rec['bytes'] and sha256(raw).hexdigest() == rec['sha256'], 'Sunday manifest failed')
        cards = list(csv.DictReader(StringIO(z.read('inputs/owner_punt_screenshot_lines.csv').decode())))
        sunday = list(csv.DictReader(StringIO(z.read('grades/sunday_punts.csv').decode())))
        return cards, sunday


def normalized_name(s):
    return re.sub('[^a-z0-9]', '', s.lower())


def card_state(credit, roster_status):
    if roster_status == 'INA':
        require(credit is None, 'Inactive athlete also has qualified punt credit')
        return 'inactive', None
    if credit is None or credit['state'] != 'known':
        return 'unknown', None
    require(isinstance(credit['value'], int) and credit['value'] >= 0, 'Invalid official count')
    return 'known', credit['value']


def relation(state, count, line):
    if state != 'known':
        return state
    threshold = Decimal(line)
    return 'above' if count > threshold else 'below' if count < threshold else 'equal'


def matching_rows(rows, **fields):
    return [r for r in rows if all(r[k] == v for k, v in fields.items())]


def prepare(evidence, output):
    sources = evidence/'section85/sources'
    review = sources/'NFL_SUNDAY_PRIVATE_GRADE_REVIEW_20261207.zip'
    cards, sunday = check_review(review)
    public = ROOT/original.REL
    require(digest(public) == ORIGINAL_SHA, 'Original issue changed')
    manifest = load(public)
    forecast_path = evidence/'audit4/expanded/w13-case-forecasts.ndjson.gz'
    points = [r for r in original.validate_file(forecast_path, manifest) if r['target'] == 'punts']
    require(len(points) == 28, 'Frozen forecast frame changed')
    outlook = load(ROOT/'reports/section84/punt-outlook.json')
    ranks = {r['team']:r['expected_fraction'] for r in outlook['remaining']+outlook['excluded']}
    source = load(sources/'full-week-source.json')
    prepared = load(sources/'prepared.json.gz')
    events = {g['event'] for g in manifest['games']}
    require(len(events) == 14 and events <= set(source['events']), 'Full-week finals missing')
    partial = dict(period_team_games=[r for r in prepared['period_team_games'] if r['event'] in events],
                   period_credit_plays=[r for r in prepared['period_credit_plays'] if r[0] in events])
    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        for name, spec in source['assets'].items():
            raw_path = sources/'asset-cache'/spec['sha256']/name
            require(digest(raw_path) == spec['sha256'], 'Unbound final asset')
            (temp/name).symlink_to(raw_path.resolve())
        credit, counts = punter_rows(partial, temp, 2026, {})
        roster = [r for r in table(temp/'roster_weekly_2026.csv.gz') if r['game_type']=='REG' and r['week']=='13']
        snaps = {(r['game_id'],team_code(r['team']),r['pfr_player_id']):int(r['st_snaps'])
                 for r in table(temp/'snap_counts_2026.csv.gz') if r['game_id'] in events and r['st_snaps']}
    require(counts['fully_punter_identity_matched_team_games']==28, 'Unresolved official play/punter identity')
    team_rows, named, receipts = [], [], []
    for game in manifest['games']:
        event, eid = game['event'], game['espn']
        gd = sources/'gamebooks'/event
        book = load(gd/'receipt.json')
        require(book['season']==2026 and book['week']==13 and book['event']==event and str(book['espn'])==eid
                and book['pdf']['sha256']==digest(gd/'gamebook.pdf'), 'Unbound NFL gamebook')
        # The pdftotext extraction is reproducible; verify the actual PDF projection.
        content = check_output(['pdftotext','-layout',str(gd/'gamebook.pdf'),'-']).decode()
        team_values = final_punts(content)
        espn_dir = evidence/'section85/punts/espn'/eid
        summary = load(espn_dir/'summary.json')
        ew = load(espn_dir/'receipt.json')
        head = summary['header']; comp, = head['competitions']
        require(head['id']==eid and head['week']==13 and head['season']['year']==2026 and head['season']['type']==2
                and comp['status']['type']['completed'] and comp['status']['type']['state']=='post'
                and digest(espn_dir/'summary.json')==ew['sha256'], 'Secondary event not final or unbound')
        away,home = event.split('_')[-2:]
        members = list(map(team_code,(away,home)))
        require(members == [team_code(book['away']),team_code(book['home'])], 'Final book side order changed')
        require({team_code(r['team']['abbreviation']) for r in comp['competitors']}==set(members)==set(game['teams']),
                'Final team mismatch')
        class_day = {'2026-12-03':'Thursday','2026-12-06':'Sunday','2026-12-07':'Monday'}[prepared['events'][event]['gameday']]
        receipts.append(dict(event=event,nfl_pdf=book['pdf']['sha256'],nfl_observed=book['pdf']['end'],
                             nfl_pdf_url=book['pdf']['url'],espn_summary=ew['sha256'],espn_observed=ew['observed_utc'],espn_url=ew['url']))
        for team,nfl_count in zip(members,team_values):
            row, = matching_rows(credit,event=event,team=team,target='team_punts')
            require(row['value']==nfl_count and row['state']=='known', 'Final NFL team table and GSIS credits disagree')
            old, = matching_rows(points,event=event,team=team)
            require(old['espn']==eid and old['role']=='team' and old['period']=='GAME' and old['latest_feature_week']==12,
                    'Frozen role, period, feature cutoff or event changed')
            predictions={k:v['point'] for k,v in old['forecasts'].items()}
            require(abs(float(Fraction(*ranks[team]))-predictions['offense_defense_mixture']) < 1e-12, 'Outlook mismatch')
            team_rows.append(dict(event=event,team=team,opponent=old['opponent'],day=class_day,actual=nfl_count,
                                  points=predictions,expected_fraction=ranks[team]))
            box, = [r for r in summary['boxscore']['players'] if team_code(r['team']['abbreviation'])==team]
            group, = matching_rows(box['statistics'],name='punting')
            observed={}
            for a in group['athletes']:
                pid = a['athlete']['id']
                require(pid not in observed,'Repeated punter in final box')
                observed[pid] = int(a['stats'][group['keys'].index('punts')])
            counted = matching_rows(credit,event=event,team=team,target='named_punts')
            for c in counted:
                rr, = [r for r in roster if r['gsis_id']==c['person'] and team_code(r['team'])==team]
                require(c['state']=='known' and (observed.get(rr['espn_id']) == c['value'] if c['value'] else nfl_count==0 or observed.get(rr['espn_id'],0)==0),
                        'Individual credit disagrees with final secondary box')
            require(sum(observed.values())==nfl_count,'Secondary box totals disagree with final NFL team table')
            if class_day=='Thursday':
                continue
            card, = [r for r in cards if r['team_normalized']==team]
            rr, = [r for r in roster if team_code(r['team'])==team and r['position']=='P'
                   and normalized_name(r['full_name'])==normalized_name(card['punter_display_name'])]
            require(old['opponent']==team_code(card['opponent_display']),'Card opponent mismatch')
            named_credit = matching_rows(counted,person=rr['gsis_id'])
            require(len(named_credit)<=1 and card['visible_sides'] in ('Less / More','More'),'Card qualification failed')
            state,val = card_state(next(iter(named_credit),None),rr['status'])
            record=dict(event=event,team=team,opponent=old['opponent'],day=class_day,athlete=card['punter_display_name'],
                        gsis_id=rr['gsis_id'],espn_id=rr['espn_id'],threshold=card['line'],period_context='Scheduled game card; no explicit period field in transcription',
                        venue='PrizePicks',sides=card['visible_sides'].split(' / '),tier=card['variant_display'],capture=card['source_occurrences'],
                        quote_observation_utc=None,roster_status=rr['status'],st_snaps=snaps.get((event,team,rr['pfr_id'])),
                        statistical_state=state,statistical_count=val,comparison=relation(state,val,card['line']),team_count=nfl_count,
                        chosen_side=None,applicable_action_rules=None,venue_settlement=None,financial_return=None)
            if class_day=='Sunday':
                independent, = matching_rows(sunday,team=team)
                require(int(independent['team_punts'])==nfl_count and independent['statistical_threshold_result']==record['comparison'],
                        'Recipient Sunday team/threshold mismatch')
            named.append(record)
    require(len(named)==len(cards)==26 and len({r['gsis_id'] for r in named})==26,'Owner card frame changed')
    capsule=dict(schema='section85-punt-closeout-input/1',original_sha256=ORIGINAL_SHA,original_cases_sha256=manifest['case_ndjson_sha256'],
                 original_issue_utc=manifest['issued_utc'],prior_outlook_sha256=digest(ROOT/'reports/section84/punt-outlook.json'),
                 source_revision=source['revision'],source_observed=source['observed'],source_sha256=digest(sources/'full-week-source.json'),
                 review_sha256=SUNDAY_SHA,imports=receipts,credit_checks=counts,
                 rows=sorted(team_rows,key=lambda r:(r['event'],r['team'])),cards=sorted(named,key=lambda r:(r['event'],r['team'])))
    output.write_bytes(gzip.compress(encoded(capsule),mtime=0))


def point_score(rows, method):
    errors = [r['points'][method]-r['actual'] for r in rows]
    return dict(games=len({r['event'] for r in rows}),teams=len(rows),known=len(errors),
                mae=mean(map(abs,errors)),rmse=sqrt(mean(e*e for e in errors)),bias=mean(errors))


def score(capsule):
    rows, cards = capsule['rows'],capsule['cards']
    require(len(rows)==len({(r['event'],r['team']) for r in rows})==28,'Invalid full-week frame')
    sunday = [r for r in rows if r['day']=='Sunday']
    ordered = sorted(sunday,key=lambda r:Fraction(*r['expected_fraction']))
    high = [r for r in ordered if Fraction(*r['expected_fraction'])>=Fraction(*ordered[-6]['expected_fraction'])]
    low = [r for r in ordered if Fraction(*r['expected_fraction'])<=Fraction(*ordered[5]['expected_fraction'])]
    intervals = ('Thursday','Sunday','Monday','Full week')
    metrics = {day:{k:point_score([r for r in rows if day=='Full week' or r['day']==day],k)
                    for k in ('offense_defense_mixture','team_history','league_history')} for day in intervals}
    return dict(schema='section85-punt-closeout/1',bindings={k:capsule[k] for k in (
                    'original_sha256','original_cases_sha256','original_issue_utc','prior_outlook_sha256',
                    'source_revision','source_observed','source_sha256','review_sha256')},
                metrics=metrics,team_punts=sum(r['actual'] for r in rows),credit_checks=capsule['credit_checks'],
                sunday_high=dict(teams=len(high),mean_actual=mean(r['actual'] for r in high)),
                sunday_low=dict(teams=len(low),mean_actual=mean(r['actual'] for r in low)),
                cards={day:dict(Counter(r['comparison'] for r in cards if day=='Full week' or r['day']==day))
                       for day in ('Sunday','Monday','Full week')},
                unique_cards=len(cards),more_only=sum(r['sides']==['More'] for r in cards),
                authentic_quote_clocks=0,confirmed_native_settlements=0,confirmed_chosen_sides=0,confirmed_entries=0,
                games=capsule['imports'])


def site_rows(capsule):
    aggregate = score(capsule)
    output = []
    for stage, methods in aggregate['metrics'].items():
        group = [r for r in capsule['rows'] if stage == 'Full week' or r['day'] == stage]
        for method, metrics in methods.items():
            output.append(dict(stage=stage, method=method, games=metrics['games'], cases=metrics['known'],
                               mae=metrics['mae'], mean_expected=mean(r['points'][method] for r in group),
                               mean_actual=mean(r['actual'] for r in group), unknown=0))
    ordered = sorted((r for r in capsule['rows'] if r['day']=='Sunday'),
                     key=lambda r:Fraction(*r['expected_fraction']))
    at_six_low = Fraction(*ordered[5]['expected_fraction'])
    at_six_high = Fraction(*ordered[-6]['expected_fraction'])
    high = [r for r in ordered if Fraction(*r['expected_fraction']) >= at_six_high]
    low = [r for r in ordered if Fraction(*r['expected_fraction']) <= at_six_low]
    for stage, group in [('Sunday high, ties included',high),('Sunday low, ties included',low)]:
        method = 'offense_defense_mixture'
        result = point_score(group, method)
        output.append(dict(stage=stage, method=method, games=result['games'], cases=len(group),
                           mae=result['mae'], mean_expected=mean(r['points'][method] for r in group),
                           mean_actual=mean(r['actual'] for r in group), unknown=0))
    for stage, counts in aggregate['cards'].items():
        cards = [r for r in capsule['cards'] if stage == 'Full week' or r['day'] == stage]
        output.append(dict(stage=stage, method='Observed named-punter cards', games=len({r['event'] for r in cards}),
                           cases=len(cards), above=counts.get('above',0), below=counts.get('below',0),
                           equal=counts.get('equal',0), dnp=counts.get('inactive',0), unknown=counts.get('unknown',0)))
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    for mode in ('prepare','score','site'):
        p=sub.add_parser(mode);p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.action=='prepare':
        prepare(args.input,args.output)
    else:
        result = score if args.action=='score' else site_rows
        args.output.write_bytes(encoded(result(load(args.input))))
