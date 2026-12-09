"""Verify W14 publication commitments and project Section 85 prospective evidence."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from .evaluate import instant


def load(path):
    return json.loads(path.read_bytes())


def digest(body):
    return sha256(body).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verified_archive(path, metadata):
    require(path.stat().st_size == metadata['size_in_bytes'] and
            'sha256:' + digest(path.read_bytes()) == metadata['digest'], 'Workflow archive receipt mismatch')
    with ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and archive.testzip() is None, 'Duplicate or corrupt archive')
        return {n: archive.read(n) for n in names}


def checked_files(files, prefix, bindings):
    for name, checksum in bindings.items():
        require(digest(files[prefix + name]) == checksum, 'Workflow component differs from its immutable receipt')


def issue_audit(private):
    doc = lambda name: load(private / (name + '.json'))
    website = doc('website-tree')['sha']
    lab = doc('lab-tree')['sha']
    play_art, run, proof = doc('week14-witness'), doc('week14-run'), doc('weekly-proof')
    require(run['event'] == proof['event'] == 'schedule' and
            play_art['workflow_run']['head_branch'] == run['head_branch'] == 'main' and
            run['head_sha'] == proof['head_sha'] == play_art['workflow_run']['head_sha'] and
            play_art['workflow_run']['id'] == run['id'] == proof['run_id'] and
            proof['artifact_id'] == play_art['id'], 'Invalid weekly-play event or revision binding')
    f = verified_archive(private / 'lab-artifact.zip', play_art)
    require(f['manifest.json'] == (private / 'weekly-manifest.json').read_bytes() and
            digest(f['manifest.json']) == proof['manifest_sha256'], 'Manifest does not match published witness')
    manifest = json.loads(f['manifest.json']); checked_files(f, '', manifest['packet_sha256'])
    require(manifest['week'] == 14 and manifest['season'] == 2026 and
            instant(manifest['issued_utc']) <= instant(proof['artifact_created_at']) < instant(manifest['expected_first_kickoff']),
            'Weekly witness outside forecast window')
    w_run = next(r for r in doc('website-runs')['workflow_runs'] if r['id'] == 48197648704)
    w_art = next(a for a in doc('website-artifacts')['artifacts'] if a['name'] == f"context-shadow-{w_run['id']}-1")
    f = verified_archive(private / 'website-artifact.zip', w_art)
    qb, receipt, comp_receipt = (json.loads(f[n]) for n in ['qb-shadow.json', 'RECEIPT.json', 'companions/RECEIPT.json'])
    checked_files(f, '', receipt['files']); checked_files(f, 'companions/', comp_receipt['files'])
    lists = json.loads(gzip.decompress(f['companions/selections.json.gz']))
    require(qb['week'] == 14 and qb['season'] == 2026 and qb['track'] == receipt['track'] == 'EARLY_SHADOW' and
            qb['source']['board_ref'] == manifest['source_board'] == website and
            qb['source']['board_sha256'] == manifest['board_sha256'] and lists['point_packet_sha256'] == digest(f['qb-shadow.json']) and
            instant(qb['issued_at']) <= instant(w_art['created_at']) < instant(qb['common_cutoff']) < instant(qb['deadline']),
            'Different Website board, population, clock or ranking packet')
    later = [r for r in doc('website-runs')['workflow_runs'] if r['name'] == 'Hourly update' and
             instant(qb['common_cutoff']) <= instant(r['run_started_at']) <= instant(qb['deadline'])]
    require(not later, 'Additional cutoff-window writer exists and requires investigation')
    point, sel = doc('weekly-origin'), doc('selection-freeze')
    require(point['board_blob'] == sel['board_blob'] == manifest['board_blob'] and
            point['revision'] == sel['source_revision'] == website and sel['board_sha256'] == manifest['board_sha256'],
            'Website point or selection edition mismatch')
    a = dict(website=website,lab_at_intake=lab, initial_observed_utc=doc('private-preflight')['prepared_at'],
             website_run=w_run['id'],website_artifact=w_art['id'],website_zip_sha256=w_art['digest'][7:],
             website_packet_sha256=receipt['files']['qb-shadow.json'],website_capture=qb['issued_at'],
             website_witness_at=w_art['created_at'],cutoff=qb['common_cutoff'],deadline=qb['deadline'],qb_rows=len(qb['points']),
             qb_supported=sum(r['point'] is not None for r in qb['points']),qb_games=len({r['g'] for r in qb['points']}),
             qb_attribution=comp_receipt['attribution'],companion_hashes=comp_receipt['files'],
             companion_sizes={m:{side:len(rows) for side,rows in orders['picks'].items()} for m,orders in lists['arms'].items()},
             lab_run=run['id'],lab_run_event=run['event'],lab_run_conclusion=run['conclusion'],lab_artifact=play_art['id'],
             play_archive_sha256=play_art['digest'][7:],play_issued_utc=manifest['issued_utc'],play_manifest_sha256=proof['manifest_sha256'],
             play_components=manifest['packet_sha256'],play_witness_at=proof['artifact_created_at'],play_supported=manifest['supported_players'],
             play_eligible=manifest['eligible_players'],play_teams=manifest['team_sides'],play_prior_games=manifest['prior_completed_games'],
             earliest=manifest['expected_first_kickoff'], point_origin=point['issued_at'], point_count=len(point['points']),
             point_sha256=digest((private/'weekly-origin.json').read_bytes()),selection_origin=sel['persisted_at'],
             selection_sha256=digest((private/'selection-freeze.json').read_bytes()),source_prop_rows=sel['source_prop_rows'],
             primary_offers=sel['primary_real_offers'],external_offers=sel['exact_real_offers'],
             source_memberships=[{k:r.get(k) for k in ('arm','policy','selector','side','selected','eligible','capacity','unfilled')}
                                 for r in sel['memberships']],private_preflight=doc('private-preflight'),s83_rolling_inputs=doc('s83-w14-prep-receipt'))
    return a


def status_rows(a):
    rows=[]
    def add(method,status,origin,source,eligible,issued,witness,reason,next_action):
        rows.append(dict(week=14,method=method,status=status,origin=origin,source=source,eligible=eligible,
                         issued=issued,witness=witness,reason=reason,next_action=next_action))
    art=f"GitHub artifact {a['website_artifact']} at {a['website_witness_at']}"
    add('Website O0/O1 QB and companion rankings','Early shadow verified',a['website_capture'],a['website'],a['qb_rows'],a['qb_supported'],art,
        'Separate early issue. 51 native O1 changes, one control fallback and three unavailable controls.', 'Grade this actual packet under its early origin.')
    add('Website O0/O1 Wednesday confirmation','Missed registered origin',a['cutoff'],a['website'],None,0,None,
        'The sole December 9 hourly writer produced EARLY_SHADOW; no observed packet during the 14:30–16:00 UTC interval. W13 alone has the late exception.',
        'W15 December 16 14:30 UTC cutoff and 16:00 UTC deadline, Website writer.')
    add('Website verified-history-v3 points','Source and pregame readback verified',a['point_origin'],a['point_sha256'],a['source_prop_rows'],a['point_count'],
        f"Website board {a['website']}; Lab capture in run {a['lab_run']}", 'Full-game numerical forecasts on the native board.', 'Grade original points after qualified finals.')
    for arm in ['original','none','half','full','probability']:
        subset=[r for r in a['source_memberships'] if r['arm']==arm and r['selector']=='first6']
        add('Website published lists' if arm=='original' else f'Lab native-board {arm} arm', 'Pregame memberships frozen',a['selection_origin'],
            a['selection_sha256'],a['primary_offers'],sum(r['selected'] for r in subset),f"Lab scheduled run {a['lab_run']}",
            'Filled slots across two first-six lists; the source commitment preserves both complete orders. Probability abstentions retained.',
            'Grade immutable memberships at the original lines.')
    for method, key in [('Team/player period and play distributions','team-player.json'),('Chart amendment','chart.json'),('Player opportunity allocation','allocation.json')]:
        add(method,'Independently witnessed',a['play_issued_utc'],a['play_components'][key],a['play_eligible'],None,
            f"Artifact {a['lab_artifact']} at {a['play_witness_at']}", 'Shared packet census: 447 supported of 727 eligible player records; 30 team sides and 193 earlier games.',
            'Use original component-specific grade contracts; first kickoff December 11 01:15 UTC.')
    add('S83 Sunday Sleeper board','Registered future clock','2026-12-13T04:18:00Z','Native Sleeper regular endpoint; one GET',None,0,None,
        'W14 quote origin is in the future. The witnessed S78 parent supplies 471 additional earlier residual donors; the canonical workflow cron does not execute at the required second.',
        'Owner-local original runner: prepare witnessed parent and context before Sunday, then one GET starting within five seconds and completing by 04:18:30 UTC. Retain missed status if unavailable.')
    add('S77, S82 editorial and publisher W13 issues','Original W13 cohorts closed','Original registered W13 origins','Separate statistical/observed-pool cohorts',None,0,None,
        'These W13 registrations specify their original cohort. Each is grade-only at this point.', 'Append original W13 grades.')
    return rows



def witnessed_confirmations(repo):
    """Authenticate each method's own original public commitment and pregame readback."""
    result = {}
    for section, name, prefix in [(78, 'mixtures', ''), (78, 'grid', 'grid-'), (79, 'residual', ''),
                                  (80, 'balanced', ''), (84, 'fitted', '')]:
        folder = repo / 'releases' / f'section{section}/forward/2026/w14'
        issue_path = folder / (prefix + 'issue.json')
        witness_path = folder / (prefix + 'witness.json')
        issue, witness = load(issue_path), load(witness_path)
        key = digest(issue_path.read_bytes())
        require(witness.get('public_sha256', witness.get('sha256')) == key and
                witness['private_packet_sha256'] == issue['private_packet_sha256'] and
                instant(issue['issued_at']) <= instant(witness['observed_at']) < instant(issue['cohort_first_kickoff']),
                'Issue identity, original body or pregame timing mismatch')
        result[name] = dict(section=section, issue_sha256=key, witness_sha256=digest(witness_path.read_bytes()),
                            commit=witness['commit'], issued=issue['issued_at'], witness=witness['observed_at'],
                            first_kickoff=issue['cohort_first_kickoff'])
        for field in ('case_count', 'eligible', 'athletes', 'game_count', 'distinct_games', 'distinct_players',
                      'games_with_cases', 'supported', 'pre_direction_eligible', 'private_packet_sha256',
                      'case_identity_sha256', 'ordered_membership_sha256', 'primary', 'filled', 'designs',
                      'common_expected_workload_designs', 'coverage', 'features_sha256', 'reception_eligible',
                      'reception_supported', 'ridge_jointly_supported', 'ridge_fallbacks', 'ridge_eligible'):
            if field in issue:
                result[name][field] = issue[field]
    ids = {r['case_identity_sha256'] for r in result.values()}
    require(len(ids)==1, 'The declared overlapping case sets differ')
    return result


def forward_rows(actual, funnel):
    rows = []
    def add(key, method, eligible, issued, reason, next_action):
        issue = actual[key]
        rows.append(dict(week=14, method=method, status='Independently witnessed pregame',
                         origin=issue['issued'], source=issue['issue_sha256'], eligible=eligible,
                         issued=issued, witness=issue['commit']+' at '+issue['witness'],
                         reason=reason, next_action=next_action))
    mixture = actual['mixtures']
    add('mixtures','S78 fixed player/defense mixtures',mixture['case_count'],mixture['case_count'],
        '513 full-game half-point offers, 161 players and 15 games. Supported forecasts: player 509, 75/25 and 50/50 mixtures 488 each, raw provider 502 and neutral 513. All 72 ordered lists retained.',
        'Grade original cases and memberships, with abstentions and unfilled slots.')
    grid = actual['grid']
    add('grid','S78 exploratory history grid',grid['designs'],grid['common_expected_workload_designs'],
        'Counts are history designs; 238 of 459 have common expected-workload support on the witnessed 513 offers. This shares the parent observations.',
        'Continue registered development comparisons. Preserve unsupported windows.')
    residual = actual['residual']
    strict = (f"{funnel['exact_match']} exact native term matches. {funnel['updated_after_website_forecast']} "
              f"were updated after the Website forecast. The other {funnel['timely']} failed native selection gates.")
    add('residual','S79 exact-line Brier and fixed Under ranking',residual['case_count'],residual['supported'],
        f"502 contracted probability forecasts. Both fixed-side Under lists filled zero of six. {strict}",
        'Grade Brier and both six-slot lists at their separate registered evidence gates.')
    balanced = actual['balanced']
    add('balanced','S80 four complete-policy comparisons',balanced['case_count'],balanced['pre_direction_eligible'],
        f"Available zero-fill slate: each arm retains all six requested slots for each of four comparisons. {strict}",
        'Preserve full denominators and the registered joint look. Zero filled slots supply zero contributing selected games.')
    fitted = actual['fitted']
    add('fitted','S84 receiving-yard ridge',fitted['ridge_eligible'],fitted['ridge_eligible'],
        f"{fitted['ridge_jointly_supported']} jointly supported ridge forecasts and {fitted['ridge_fallbacks']} unchanged raw-provider fallbacks. No additional fitting. Receiving-yard MAE is primary; no probabilities from this point model.",
        'Grade the first witnessed fitted issue after authenticated final participation and official credit.')
    rows[-1]['supported'] = fitted['ridge_jointly_supported']
    rows[-1]['fallbacks'] = fitted['ridge_fallbacks']
    add('fitted','S84 reception calibration',fitted['reception_eligible'],fitted['reception_supported'],
        'Unchanged coefficients. All 125 eligible reception probabilities supported; five original Over choices become Under. All 32 cross-method first-six lists across the fitted issue filled six.',
        'Grade binary probabilities and Over/Under memberships separately. First kickoff December 11 01:15 UTC.')
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('private',type=Path)
    parser.add_argument('report',type=Path)
    args = parser.parse_args()
    data = issue_audit(args.private)
    actual = witnessed_confirmations(args.report.resolve().parents[1])
    data['witnessed_W14'] = actual
    data['observed_utc'] = max((r['witness'] for r in actual.values()), key=instant)
    data['strict_selection_funnel'] = load(args.private / 's80-strict-funnel.json')
    grades = args.report.resolve().parents[1] / 'releases/section80/forward/2026/w14/grades'
    for grade_path in sorted(grades.glob('*.json')):
        grade = load(grade_path)
        if grade.get('previous_grade_sha256') is None and grade.get('forecast_issue_sha256') == actual['balanced']['issue_sha256']:
            data['s80_initial_grade'] = {k: grade[k] for k in ('observed_at', 'eligible', 'known', 'frozen_games',
                                                'fully_observed_week', 'qualified_final_games', 'source_revision')}
            data['s80_initial_grade']['grade_sha256'] = digest(grade_path.read_bytes())
            data['observed_utc'] = max(data['observed_utc'], grade['observed_at'], key=instant)
            break
    rows = status_rows(data) + forward_rows(actual, data['strict_selection_funnel'])
    for name, obj in [('forward-receipt.json',data),('forward-site.json',rows)]:
        (args.report/name).write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':
    main()
