"""Replay six-leg independence benchmarks and bounds on frozen, development-exposed lists."""
import argparse
from collections import Counter, defaultdict
from math import comb, fsum, inf, isfinite, log, prod
from pathlib import Path
from statistics import mean

from .environment_refresh import view
from .evaluate import ActionLaw, independence_benchmark, ticket_status
from .export import encoded
from .law_evidence import Evidence
from .probability_audit import CAPTURE, LOCK, unpack, verify_scope
from .probability_audit_selectors import bind_outcomes, prepare_cases, verify_frozen_lists
from .release import validate_pack

PROTOCOL = 'cc3ed0fb17f6ef2ed649f544bb0fe66ff020e2c1'
NEUTRAL = .5 ** 6
DESCRIPTIONS = {
    'first_six_benchmarks': ('Six-leg dependence benchmarks',
        'Frozen first-six tickets in four exposed weeks. The product assumes independent legs and transfer of each marginal to the all-participating population. Game bounds assume independence between games. Full bounds allow arbitrary dependence. Venue settlement is unverified.'),
    'first_six_benchmark_scores': ('Six-leg benchmark accuracy',
        'Independent saved-marginal and independent fair-leg benchmarks scored on identical fully decided tickets. Leave-one-week-out extremes measure sensitivity. A ticket can already have a losing leg while its other outcomes remain unknown.')
}


def intersection_bounds(p):
    return max(0., fsum(p) - (len(p) - 1)), min(p)


def dependence(groups):
    """Each game contains the saved marginal probabilities of its selected legs."""
    probabilities = [p for game in groups.values() for p in game]
    product = independence_benchmark(probabilities)['probability']
    lower, upper = intersection_bounds(probabilities)
    near = [intersection_bounds(p) for p in groups.values()]
    return dict(independent_product=product, across_games_lower=prod(lo for lo, _ in near),
                across_games_upper=prod(hi for _, hi in near), arbitrary_lower=lower, arbitrary_upper=upper)


def ticket_forecast(cases, selection):
    week, model, side = selection['week'], selection['method'], selection['side']
    strength = '1' if model == 'website' else model.removesuffix('_rank_only')
    if side not in ('over', 'under') or strength not in ('0', '0.5', '1'):
        raise ValueError('Unregistered selector or side')
    ids = selection['ids'][:6]
    legs = [cases[i] for i in ids]
    if (any(r['id'] != i or r['week'] != week or not r['g'] or not r['p'] for i,r in zip(ids, legs))
            or len(set(ids)) != len(ids) or len({r['p'] for r in legs}) != len(legs)):
        raise ValueError('Frozen ticket identity mismatch')
    games = Counter(r['g'] for r in legs)
    groups = defaultdict(list)
    for row in legs:
        p = row['probs'].get(strength + '_cal')
        if p is not None:
            under, push, over = p
            law = ActionLaw(over, under, push)
            if law.push != 0:
                raise ValueError('H1 requires a half-point zero-push forecast')
            groups[row['g']].append(law.over if side == 'over' else law.under)
    available = sum(map(len, groups.values()))
    estimates = dependence(groups) if available == 6 else dict.fromkeys(
        ('independent_product', 'across_games_lower', 'across_games_upper', 'arbitrary_lower', 'arbitrary_upper'))
    return dict(season=2026, week=week, model=model, side=side, selected=len(ids),
                unfilled=6-len(ids), available_leg_forecasts=available, games=len(games),
                same_game_pairs=sum(comb(n,2) for n in games.values()),
                distinct_player_pairs=comb(len(legs),2), **estimates, uniform_product=NEUTRAL if len(ids)==6 else None,
                source_marginals=strength+'_cal', qualified_joint_probability=None)


def statistical_grade(cases, selection):
    ids, side = selection['ids'][:6], selection['side'].upper()
    states = []
    for i in ids:
        actual = cases[i]['verdict']
        disposition = ('WIN' if actual == side else 'LOSS') if actual in ('OVER', 'UNDER') else actual
        states.append((i, disposition))
    counts = Counter(s for _,s in states)
    known = counts['WIN'] + counts['LOSS']
    state = ticket_status(states) if len(states) == 6 else 'UNFILLED'
    return dict(statistical_state=state, fully_decided=known==6, leg_wins=counts['WIN'], leg_losses=counts['LOSS'],
                leg_unknown=counts['UNKNOWN'], leg_dnp=counts['DNP'], leg_push=counts['PUSH'],
                venue_settlement='Unverified', unconditional_settlement_probability=None)


def log_score(p, hit):
    realized = p if hit else 1-p
    return -log(realized) if realized else inf


def score_group(group, games_by_week):
    first = group[0]
    if len({r['week'] for r in group}) != len(group):
        raise ValueError('Duplicate week in a selector-side summary')
    matched = [r for r in group if r['fully_decided'] and r['independent_product'] is not None]
    hits = [r['statistical_state'] == 'ALL_HIT' for r in matched]
    p = [r['independent_product'] for r in matched]
    delta = [(a-y)**2 - (NEUTRAL-y)**2 for a,y in zip(p,hits)]
    loo = [(fsum(delta)-d)/(len(delta)-1) for d in delta] if len(delta)>1 else []
    losses = [log_score(a,y) for a,y in zip(p,hits)]
    return dict(season=2026, model=first['model'], side=first['side'],
                weeks=len(group), games=len(set().union(*games_by_week.values())), eligible_tickets=len(group),
                selected_slots=sum(r['selected'] for r in group), unfilled_slots=sum(r['unfilled'] for r in group),
                forecasts_available=sum(r['independent_product'] is not None for r in group),
                fully_known_outcomes=sum(r['fully_decided'] for r in group), matched_tickets=len(matched),
                matched_weeks=len(matched), matched_games=len(set().union(*(games_by_week[r['week']] for r in matched))),
                statistical_all_hits=sum(r['statistical_state']=='ALL_HIT' for r in group),
                known_failure_with_incomplete_legs=sum(r['statistical_state']=='HAS_LOSS' and not r['fully_decided'] for r in group),
                unresolved_tickets=sum(r['statistical_state']=='UNRESOLVED' for r in group),
                dnp_legs=sum(r['leg_dnp'] for r in group), push_legs=sum(r['leg_push'] for r in group),
                unknown_legs=sum(r['leg_unknown'] for r in group), total_same_game_pairs=sum(r['same_game_pairs'] for r in group),
                matched_all_hits=sum(hits), mean_product=mean(p) if p else None,
                binary_brier=mean((a-y)**2 for a,y in zip(p,hits)) if matched else None,
                neutral_brier=mean((NEUTRAL-y)**2 for y in hits) if matched else None,
                paired_brier_difference=mean(delta) if delta else None,
                leave_one_week_out_min=min(loo,default=None), leave_one_week_out_max=max(loo,default=None),
                log_loss=mean(losses) if losses and all(map(isfinite,losses)) else None,
                log_loss_infinite=any(not isfinite(x) for x in losses),
                neutral_log_loss=mean(log_score(NEUTRAL,y) for y in hits) if matched else None,
                qualified_settlement_tickets=0)


def run(cache, output, fetch=False):
    e = Evidence(cache, fetch, LOCK)
    verify_scope(e)
    cases, reference, order = (unpack(e, fn) for fn in (CAPTURE, 'H1_WEBSITE_REFERENCE.json.gz', 'ordered-lists.json.gz'))
    verify_frozen_lists(cases, order, reference, prepare_cases(cases, reference))
    rows = [ticket_forecast(cases, sel) for sel in order]
    bind_outcomes(cases, unpack(e, 'outcomes.json.gz'))
    groups, games = defaultdict(list), defaultdict(dict)
    for row, sel in zip(rows, order):
        row.update(statistical_grade(cases, sel))
        key = row['model'], row['side']
        groups[key].append(row)
        games[key][row['week']] = {cases[i]['g'] for i in sel['ids'][:6]}
    tables = {'first_six_benchmarks': sorted(rows, key=lambda r: (r['model'],r['side'],r['week'])),
              'first_six_benchmark_scores': [score_group(groups[k], games[k]) for k in sorted(groups)]}
    dest = Path(output)
    dest.mkdir(parents=True,exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError('Use an empty export staging directory')
    datasets = []
    for key, rows in tables.items():
        filename = key + '.json'
        meta, raw = view(key, *DESCRIPTIONS[key], e.url('pregrade/ordered-lists.json.gz'), rows[0].keys(), rows, filename, season=2026)
        meta['status'] = 'Exposed statistical benchmark'
        (dest / filename).write_bytes(raw)
        datasets.append(meta)
    manifest = dict(schema_version=1, revision=PROTOCOL, as_of='2026-12-03T00:40:11Z',
                    as_of_scope='Benchmark registration at Lab commit', source_revision=e.records[CAPTURE]['revision'],
                    datasets=datasets)
    (dest/'index.json').write_bytes(encoded(manifest))
    validate_pack(dest/'index.json')
    return tables


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--fetch', action='store_true')
    args=parser.parse_args()
    for name, rows in run(args.cache, args.out, args.fetch).items():
        print(name, len(rows))
