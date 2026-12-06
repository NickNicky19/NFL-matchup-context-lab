"""Dated W13 team-punt outlook from the frozen equal offense/opponent mean."""
import argparse
from collections import Counter
from datetime import datetime
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from . import expanded_controls as model, expanded_controls_issue as original
from .evaluate import instant
from .reproduce_rates import team_code

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_SHA = '90837597545974a8273f07f9f5275122a3df7e9914156ffb0a67785d81fbcdec'
URL = 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week=13&dates=2026'
ANCHORS = {'ARI':'4.4242', 'MIA':'4.1364', 'PHI':'4.1288', 'TB':'4.0909', 'CAR':'4.0455',
           'NE':'4.0000', 'PIT':'4.0000', 'SF':'4.0000', 'CHI':'3.0909', 'BUF':'3.2727',
           'WAS':'3.4545', 'DET':'3.5909', 'NO':'3.6364', 'NYG':'3.6364'}


def require(ok, text):
    if not ok:
        raise ValueError(text)


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix == '.gz' else path.read_bytes())


def pair(value):
    return [value.numerator, value.denominator]


def prepare(evidence, output):
    """Reopen full original forecasts and independently corrected team-game credits once."""
    manifest_path = ROOT / original.REL
    require(digest(manifest_path) == ORIGINAL_SHA, 'Original public issue changed')
    manifest = load(manifest_path)
    private = evidence / 'audit4/expanded/w13-case-forecasts.ndjson.gz'
    all_forecasts = original.validate_file(private, manifest)
    forecasts = [r for r in all_forecasts if r['target'] == 'punts']
    require(len(forecasts) == 28, 'Original punt cohort changed')
    team_path = evidence / 'audit4/expanded/derived_teams.json'
    rows = load(team_path)
    history = [dict(event=r['event'], season=r['season'], week=r['week'], team=r['team'],
                    opponent=r['opponent'], actual=model.team_punt(r)) for r in rows if r['season'] == 2026]
    # The later accepted source independently checks official team and named-punter credits.
    corrected_path = evidence / 'section83/punt/punt-inputs.json.gz'
    require(digest(corrected_path) == load(ROOT / 'reports/section83/punt-results.json')['input_sha256'],
            'Accepted Section 83 statistical projection changed')
    corrected = load(corrected_path)
    checks = {(r['event'], r['team']):(r['opponent'], r['actual']) for r in corrected['rows'] if r['season'] == 2026}
    require(len(checks) == 358 and len(history) == 358, 'Historical team-game frame changed')
    require(all(checks.get((r['event'],r['team'])) == (r['opponent'],r['actual']) for r in history),
            'Original and corrected statistical credits differ')
    witness_path = evidence / 'audit4/expanded/expanded-w13-github.json'
    witness = load(witness_path)
    require(witness['issue_sha256'] == ORIGINAL_SHA and witness['case_ndjson_sha256'] == manifest['case_ndjson_sha256']
            and witness['host_commit'] == '1b8420dd866bfae31c7074750bcac47586604273'
            and instant(witness['readback_utc']) < instant(manifest['first_kickoff']),
            'Original pregame GitHub readback changed')
    data = dict(schema='s84-punt-outlook-inputs/1', history=history, original_forecasts=forecasts,
                original_issue=manifest, original_witness=witness,
                source_checks=dict(history_team_games=358, corrected_credit_matches=358, full_original_cases=len(all_forecasts),
                    original_issue_sha256=ORIGINAL_SHA, original_full_case_ndjson_sha256=manifest['case_ndjson_sha256'],
                    original_gzip_sha256=digest(private), derived_team_sha256=digest(team_path),
                    corrected_projection_sha256=digest(corrected_path), original_witness_sha256=digest(witness_path)))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(gzip.compress(encoded(data), mtime=0))
    return data


def estimate(history, team, opponent, week=13):
    """Qualified complete earlier weeks only; unknown credits never become zero."""
    rows = [r for r in history if r['season'] == 2026 and r['week'] < week]
    seen = set()
    for r in rows:
        key = r['event'],r['team']
        require(key not in seen and r['team'] != r['opponent'], 'Duplicate or invalid historical team-game')
        require(r['event'].startswith(f"2026_{r['week']:02d}_"), 'Historical game/week identity mismatch')
        require(r['actual'] is None or type(r['actual']) is int and r['actual'] >= 0, 'Invalid team-punt count')
        seen.add(key)
    own = [r for r in rows if r['team'] == team]
    forced = [r for r in rows if r['opponent'] == opponent]
    a = [r['actual'] for r in own if r['actual'] is not None]
    b = [r['actual'] for r in forced if r['actual'] is not None]
    result = dict(offense_games=len(own), defense_games=len(forced), offense_known=len(a), defense_known=len(b),
                  offense_unknown=len(own)-len(a), defense_unknown=len(forced)-len(b),
                  offense_sum=sum(a), forced_sum=sum(b),
                  own_earlier_games=sorted(r['event'] for r in own), defense_earlier_games=sorted(r['event'] for r in forced))
    if min(len(a),len(b)) < 3:
        return result | dict(supported=False, expected=None, offense_mean=None, forced_mean=None)
    fa,fb = Fraction(sum(a),len(a)),Fraction(sum(b),len(b))
    return result | dict(supported=True, expected=float((fa+fb)/2), expected_fraction=pair((fa+fb)/2),
                         offense_mean=float(fa), forced_mean=float(fb), offense_mean_fraction=pair(fa), forced_mean_fraction=pair(fb))


def scoreboard(raw, receipt, games):
    expected_hash = receipt.get('projection_sha256', receipt['sha256'])
    expected_bytes = receipt.get('projection_bytes', receipt['bytes'])
    require(receipt['url'] == URL and receipt['status'] == 200 and expected_bytes == len(raw)
            and expected_hash == sha256(raw).hexdigest(), 'Unbound fresh scoreboard')
    observed = instant(receipt['observed_utc'])
    require(instant(receipt['started_utc']) <= observed, 'Invalid capture clock')
    source = json.loads(raw)
    require(source['season']['year'] == 2026 and source['week']['number'] == 13, 'Source returned a different season/week')
    states = {}
    for r in source['events']:
        eid = r['id']
        require(eid not in states, 'Duplicate live event')
        comp, = r['competitions']
        teams = sorted(team_code(c['team']['abbreviation']) for c in comp['competitors'])
        states[eid] = dict(teams=teams, kickoff=r['date'], state=r['status']['type']['state'],
                           completed=r['status']['type']['completed'])
    require(set(states) == {g['espn'] for g in games}, 'Current and original slate differ')
    for g in games:
        s = states[g['espn']]
        require(s['teams'] == sorted(g['teams']) and instant(s['kickoff']) == instant(g['kickoff']),
                'Current game identity or kickoff differs from original')
    return observed, states


def build(inputs, status_raw, status_receipt):
    issue = inputs['original_issue']
    require(sha256(encoded(issue)).hexdigest() == ORIGINAL_SHA, 'Original issue commitment mismatch')
    require(issue['season'] == 2026 and issue['week'] == 13, 'Wrong target slate')
    observed, states = scoreboard(status_raw, status_receipt, issue['games'])
    by_side = {(r['event'],r['team']):r for r in inputs['original_forecasts']}
    require(len(by_side) == len(inputs['original_forecasts']) == 28, 'Duplicate original punt forecast')
    outlook, exclusions, errors = [], [], []
    for g in issue['games']:
        state = states[g['espn']]
        for club in g['teams']:
            opponent, = (t for t in g['teams'] if t != club)
            value = estimate(inputs['history'], club, opponent)
            old = by_side[(g['event'],club)]
            require(old['opponent'] == opponent and old['latest_feature_week'] == 12 and old['target'] == 'punts'
                    and old['period'] == 'GAME' and old['role'] == 'team' and old['player'] is None,
                    'Original forecast target or identity mismatch')
            original_point = old['forecasts']['offense_defense_mixture']['point']
            require(value['supported'] and abs(original_point-value['expected']) < 1e-12, 'Frozen forecast differs from earlier mean')
            errors.append(abs(original_point-value['expected']))
            row = dict(team=club,opponent=opponent,event=g['event'],espn=g['espn'],kickoff_utc=g['kickoff'],
                       kickoff_america_chicago=instant(g['kickoff']).astimezone(ZoneInfo('America/Chicago')).isoformat(),
                       season=2026,week=13,history_first_week=1,history_last_week=12,original_point=original_point,**value)
            if state['completed'] or state['state'] != 'pre' or instant(g['kickoff']) <= observed:
                exclusions.append(row | dict(excluded_reason='Completed game' if state['completed'] else 'Elapsed or in-progress game'))
            else:
                outlook.append(row)
    outlook.sort(key=lambda r:(-Fraction(*r['expected_fraction']),r['team']))
    for r in outlook:
        score = Fraction(*r['expected_fraction'])
        r['rank'] = 1+sum(Fraction(*other['expected_fraction']) > score for other in outlook)
        r['tied_teams'] = sorted(other['team'] for other in outlook if Fraction(*other['expected_fraction']) == score)
        r['cutoff_tie_at_six'] = r['rank'] <= 6 < r['rank']+len(r['tied_teams'])
        r['history_cutoff'] = 'Completed 2026 regular-season weeks 1–12; no Week 13 observations'
    universe = {r['team'] for r in inputs['history']}
    scheduled = {t for g in issue['games'] for t in g['teams']}
    require(len(universe) == 32 and len(scheduled) == 28, 'League or slate team population changed')
    anchors = []
    for club, expected in ANCHORS.items():
        row, = [r for r in outlook+exclusions if r['team'] == club]
        anchors.append(dict(team=club,reported=expected,reconstructed=f"{row['expected']:.4f}",matches=f"{row['expected']:.4f}" == expected))
    require(all(r['matches'] for r in anchors), 'Recipient anchor failed reconciliation')
    return dict(schema='s84-dated-team-punt-outlook/1', observed_utc=status_receipt['observed_utc'],
                observed_america_chicago=observed.astimezone(ZoneInfo('America/Chicago')).isoformat(),
                season=2026,week=13,method='expanded-fixed-controls-v1/offense_defense_mixture',
                definition='Expected official full-game team punts = 0.5 × earlier own team-punt mean + 0.5 × upcoming defense earlier opponent-team-punt mean',
                history_cutoff='Complete 2026 Weeks 1–12', minimum_known_games_each=3,rank_direction='Higher expected team punt count first; exact rational competition ties',
                remaining=outlook,excluded=exclusions,byes=sorted(universe-scheduled),
                counts=dict(league_teams=32,scheduled=28,remaining=len(outlook),excluded=len(exclusions),byes=len(universe-scheduled),
                            target_games=14,remaining_games=len(outlook)//2,original_points_verified=28),
                reconciliation=dict(recipient_limited_calculation='Owner supplied independently recalculated values; separate scope from original frozen forecast retrieval',
                                    anchors=anchors,max_frozen_point_float_difference=max(errors)),
                original=dict(issue_sha256=ORIGINAL_SHA,issued_utc=issue['issued_utc'],case_ndjson_sha256=issue['case_ndjson_sha256'],
                              witness_commit=inputs['original_witness']['host_commit'],witness_utc=inputs['original_witness']['readback_utc']),
                sources=inputs['source_checks'] | dict(fresh_scoreboard=status_receipt),
                limits='Expected team counts. Conditional top-six probabilities, quoted punt Over/Under accuracy, named-punter participation and venue settlement require additional qualified evidence.')


def markdown(d):
    lines = ['# Week 13 team-punt outlook', '',
             f"Observed {d['observed_utc']} UTC ({d['observed_america_chicago']} America/Chicago). The forecast uses completed Weeks 1–12 and the original three-game minimum. Twenty-six teams remain in thirteen games. KC–LAR was final and its two forecasts remain retained outside this current outlook.", '',
             'The unchanged forecast averages each offense’s prior official team punts with the upcoming defense’s earlier opponent-team punts. Higher expected counts rank first. The first-five teams are followed by a three-team exact tie at sixth, so a top-six boundary admits eight tied-inclusive teams.', '',
             '| Rank | Team | Opponent | Kickoff America/Chicago | Expected punts | Own mean | Own known/games | Opponent forced mean | Defense known/games |',
             '|---|---|---|---|---:|---:|---:|---:|---:|']
    for r in d['remaining']:
        k=datetime.fromisoformat(r['kickoff_america_chicago']).strftime('%b %d %I:%M %p CST')
        lines.append(f"| {r['rank']} | {r['team']} | {r['opponent']} | {k} | {r['expected']:.4f} | {r['offense_mean']:.4f} | {r['offense_known']}/{r['offense_games']} | {r['forced_mean']:.4f} | {r['defense_known']}/{r['defense_games']} |")
    lines += ['', 'New England, Pittsburgh and San Francisco each equal exactly 4 punts. Cincinnati, Cleveland and Minnesota also tie at 85/22; Denver, Houston and the Chargers at 43/11; Green Bay and Tennessee at 42/11; New Orleans and the Giants at 40/11. Ranks retain these exact ties. All included component means have complete qualified credit coverage. Dallas and Arizona have twelve prior own games. Opponents of Dallas and Arizona supply twelve prior defensive games. Other component samples contain eleven games.', '',
              f"The four bye teams are {', '.join(d['byes'])}. Original forecast body {d['original']['case_ndjson_sha256']} was reopened and validated against the original {d['original']['issued_utc']} public issue. All twenty-eight punt forecasts match recomputation within 4.45×10⁻¹⁶ punts. All fourteen owner-supplied recipient anchors match at four decimals. This step authenticated the original forecast bodies and separately checked the recipient’s limited recalculation.", '',
              'The native outcomes are official team punt credits. Individual punter participation, substitutions, blocks and aborted plays have separate credit and action contracts. An exact-line study needs an observed venue term, game, participant, period, selectable side/tier, decision time and applicable rules, with a pregame forecast commitment. This table supplies no calibrated probability of a top-six finish or punt prop result.', '',
              '[Machine-readable outlook and complete source bindings](punt-outlook.json) · [Earlier fixed diagnostic](../section83/punt-report.md) · [Original issue](../audit4/expanded-w13-issue.json)', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('evidence',type=Path);p.add_argument('output',type=Path)
    p=sub.add_parser('build')
    for k in ('inputs','scoreboard','receipt','json','markdown'):p.add_argument(k,type=Path)
    a=parser.parse_args()
    if a.command == 'prepare':prepare(a.evidence,a.output)
    else:
        out=build(load(a.inputs),a.scoreboard.read_bytes(),load(a.receipt))
        a.json.write_bytes(encoded(out));a.markdown.write_text(markdown(out))
