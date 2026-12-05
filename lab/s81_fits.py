"""Reconcile the original fit populations and score their unchanged controls. No fit is made."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RIDGE = ROOT / 'reports/audit5/advanced-fit-request.json'
CALIBRATION = ROOT / 'reports/section79/fit-request.json'
PROPOSAL_SHA = (
    '7f9fdc27030a941216230d619a683204fde47cf811668ae6d22947a96627b9e5',
    '1e369e1cd3bc3cd163cefcc7b6fd5fd382f08256bb109f13e6752e3b5b166659',
)
PERIODS = ('train', 'diagnostic', 'historical_replication')
RIDGE_FOLDS = ('W6-8 development', 'W9 diagnostic', 'W10-12 exposed replication')
LOCAL = 's79-local-residual-v1'
CONTRACTED = 's79-local-residual-half-v1'
PROB_CONTROLS = ('neutral-050', 'earlier-category-prevalence', LOCAL, CONTRACTED)
POINT_CONTROLS = ('none', 'half', 'full', 'tactical', 'equal_game', 'median')


def digest(body):
    return hashlib.sha256(body).hexdigest()


def load_archive(path, expected_sha, logical=False):
    body = path.read_bytes()
    uncompressed = gzip.decompress(body)
    if digest(uncompressed if logical else body) != expected_sha:
        raise ValueError(f'Unexpected archive identity for {path.name}')
    return [json.loads(line) for line in uncompressed.splitlines()]


def unique(rows, fields):
    keyed = {}
    for row in rows:
        key = tuple(row[f] for f in fields)
        if any(k is None for k in key) or key in keyed:
            raise ValueError('Missing or repeated identity')
        keyed[key] = row
    return keyed


def phase(week):
    if 5 <= week <= 8:
        return 'train'
    if week == 9:
        return 'diagnostic'
    if 10 <= week <= 12:
        return 'historical_replication'
    raise ValueError('Week outside registered populations')


def train_design(rows):
    x = [(r['tactical'] - r['none'], r['equal_game'] - r['none']) for r in rows]
    if not x:
        raise ValueError('Empty training design')
    scales = [max(1.0, math.sqrt(math.fsum(r[i] ** 2 for r in x)/len(x))) for i in (0,1)]
    a = [r[0]/scales[0] for r in x]
    b = [r[1]/scales[1] for r in x]
    aa = math.fsum(v*v for v in a)
    bb = math.fsum(v*v for v in b)
    ab = math.fsum(s*t for s,t in zip(a,b,strict=True))
    if not aa*bb-ab*ab > 1e-12*aa*bb:
        raise ValueError('Nonfinite or rank-deficient training features')
    # Only a commitment to training-only scale constants belongs in the public report.
    return dict(rows=len(rows), design_rank=2,
                training_rms_sha256=digest(json.dumps([v.hex() for v in scales]).encode()))


def point_scores(rows):
    scored = {}
    for method in POINT_CONTROLS:
        err = [(r[method] if r[method] is not None else r['none']) - r['actual'] for r in rows]
        n = len(err)
        scored[method] = dict(rows=n,raw_fallbacks=sum(r[method] is None for r in rows),
            mae=math.fsum(abs(x) for x in err)/n,
            rmse=math.sqrt(math.fsum(x*x for x in err)/n),bias=math.fsum(err)/n)
    return scored


def ridge_profile(features, labels, proposal):
    identity = ('season', 'week', 'event', 'player_id', 'category')
    ix, iy = unique(features, identity), unique(labels, identity)
    if ix.keys() != iy.keys() or len(ix) != 8664:
        raise ValueError('Different provider and outcome identity populations')
    groups = defaultdict(list)
    for k,r in ix.items():
        if r['category'] != 'rec_yd':
            continue
        stage = phase(r['week'])
        if r['season'] != 2026 or r['fold'] != RIDGE_FOLDS[PERIODS.index(stage)]:
            raise ValueError('Wrong fit split')
        qualified = r['tactical'] is not None and r['equal_game'] is not None
        if qualified and (r['history_end_week'] is None or r['history_end_week'] >= r['week']):
            raise ValueError('Invalid predictor cutoff')
        l = iy[k]
        if (l['grade']=='numeric') != (l['actual'] is not None):
            raise ValueError('Outcome qualification disagreement')
        groups[stage].append(dict(r, supported=qualified, grade=l['grade'], actual=l['actual']))
    result = {}
    for stage, contract in zip(PERIODS, ('train_2026_W6_W8','W9_diagnostic','W10_W12_exposed_replication'), strict=True):
        rows = groups[stage]
        good = [r for r in rows if r['grade']=='numeric']
        matched = [r for r in good if r['supported']]
        p = proposal['periods'][contract]
        people, games = len({r['player_id'] for r in matched}), len({r['game'] for r in matched})
        if (len(matched),people,games) != (p['joint_known_cases'],p['players'],p['NFL_games']):
            raise ValueError('Different ridge population from the original registration')
        result[stage] = dict(eligible=len(rows),known_numeric=len(good),dnp=sum(r['grade']=='dnp' for r in rows),
            unknown=sum(r['grade']=='unknown' for r in rows),source_clock_present=sum(r['historical_provider_issue_utc'] is not None for r in rows),
            jointly_supported=sum(r['supported'] for r in rows),joint_known=len(matched),matched_athletes=people,
            matched_games=games,weeks=sorted({r['week'] for r in rows}),supported_controls=point_scores(matched),
            full_fallback_controls=point_scores(good))
        if stage == 'train':
            result[stage]['training_design'] = train_design(matched)
    return result


def auc(values):
    """Mann–Whitney AUC with exact ties and no fit."""
    freq = defaultdict(Counter)
    for prob, truth in values:
        freq[prob][truth] += 1
    total_pos = sum(f[1] for f in freq.values())
    total_neg = len(values)-total_pos
    smaller_neg = wins2 = 0
    for p in sorted(freq):
        v = freq[p]
        wins2 += v[1]*(2*smaller_neg+v[0])
        smaller_neg += v[0]
    return wins2/(2*total_pos*total_neg) if total_pos and total_neg else None


def probability_controls(matched):
    results = {}
    for method in PROB_CONTROLS:
        pairs=[]
        for r,g in matched:
            n,d,_ = r['laws'][method]
            p = Fraction(n,d)
            y = int(g['statistical_side']=='over')
            pairs.append((p,y))
        n = len(pairs)
        brier = math.fsum(float((p-y)**2) for p,y in pairs)/n
        results[method] = dict(cases=n,binary_over_brier=brier,
            multiclass_sum_no_push_brier=2*brier,auc=auc(pairs),
            log_loss=math.fsum(-math.log(float(p if y else 1-p)) for p,y in pairs)/n,
            bias_over=math.fsum(float(p-y) for p,y in pairs)/n)
    return results


def check_reception_thresholds(rows):
    """A single frozen athlete/game/provider law must decrease weakly with the line."""
    groups = defaultdict(list)
    for r in rows:
        if r['category'] == 'rec' and LOCAL in r['laws']:
            # Keep differently centered or differently issued laws apart.
            raw = r['laws']['saved-raw'][2]
            key = (r['season'], r['week'], r['game'], r['person'], r['role'],
                   r['source_revision'], tuple(raw))
            groups[key].append((Fraction(str(r['line'])), Fraction(*r['laws'][LOCAL][:2])))
    alternate = 0
    for values in groups.values():
        ordered = sorted(values)
        for (line_a, p_a), (line_b, p_b) in zip(ordered, ordered[1:]):
            if p_a < p_b or (line_a == line_b and p_a != p_b):
                raise ValueError('Incoherent probabilities for one frozen law')
        alternate += len({line for line,_ in ordered}) > 1
    return len(groups), alternate


def reception_profile(records, grades, proposal):
    ix,iy=unique(records,('case_id',)),unique(grades,('case_id',))
    if ix.keys()!=iy.keys() or len(ix)!=7653:
        raise ValueError('Different original offer and outcome populations')
    check_reception_thresholds(records)
    groups=defaultdict(list)
    for key,r in ix.items():
        if r['category']!='rec':
            continue
        g=iy[key]
        if Fraction(str(r['line'])).denominator!=2:
            raise ValueError('Missing exact half-point')
        y=g['actual']
        if y is not None and ('over' if y>r['line'] else 'under')!=g['statistical_side']:
            raise ValueError('Incorrect original threshold class')
        if LOCAL in r['laws']:
            n,d,_=r['laws'][LOCAL]
            cn,cd,_=r['laws'][CONTRACTED]
            p = Fraction(n,d)
            if not 0 < p < 1 or Fraction(cn,cd)!=Fraction(1,4)+p/2:
                raise ValueError('Invalid saved local or contracted probability')
        groups[phase(r['week'])].append((r,g))
    out={}
    for stage in PERIODS:
        vals=groups[stage]
        eligible=[(r,g) for r,g in vals if LOCAL in r['laws']]
        decisive=[(r,g) for r,g in eligible if g['offensive_appearance'] is True and g['statistical_side'] in ('over','under')]
        if any(g['source_state']!='qualified offensive appearance' for _,g in decisive):
            raise ValueError('Unsupported statistical decision')
        groupsizes=Counter((r['person'],r['game']) for r,_ in decisive)
        weight_total=sum(Fraction(1,groupsizes[(r['person'],r['game'])]) for r,_ in decisive)
        if weight_total!=len(groupsizes):
            raise ValueError('Duplicate offer weighting changed')
        observed=dict(original_offers=len(vals),qualified_predictions=len(eligible),positive_use_decisive=len(decisive),
            distinct_games=len({r['game'] for r,_ in decisive}),distinct_players=len({r['person'] for r,_ in decisive}),
            distinct_weeks=sorted({r['week'] for r,_ in decisive}),distinct_player_game_thresholds=len({(r['person'],r['game'],r['line']) for r,_ in decisive}))
        if observed!=proposal['historical_counts'][stage]:
            raise ValueError('Different reception population from original registration')
        out[stage]=dict(**observed,athlete_game_weight_units=int(weight_total),earliest_offer_week=min(r['week'] for r,_ in vals),
            latest_offer_week=max(r['week'] for r,_ in vals),
            abstentions_without_local_law=len(vals)-len(eligible),all_offer_grade_states=dict(Counter(g['source_state'] for _,g in vals)),
            matched_saved_controls=probability_controls(decisive))
    return out


def main():
    import sys
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('predictors','outcomes','forecasts','grades','output'):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    if tuple(digest(f.read_bytes()) for f in (RIDGE,CALIBRATION))!=PROPOSAL_SHA:
        sys.exit('Proposal binding failed')
    ridge,cal=[json.loads(p.read_text()) for p in (RIDGE,CALIBRATION)]
    rd=ridge['data'];cd=cal['exact_inputs']
    predictions=load_archive(a.predictors,rd['training_predictors_canonical_sha256'],True)
    outcomes=load_archive(a.outcomes,rd['separate_outcomes_canonical_sha256'],True)
    residuals=load_archive(a.forecasts,cd['residual_forecasts_sha256'])
    grades=load_archive(a.grades,cd['labels_sha256'])
    report=dict(schema='s81-original-fit-input-readiness/1',
        procedure='Four frozen inputs verified, duplicate and split checks, training-only design/weight checks and unchanged control scoring. No optimizer, coefficient calculation or fitted candidate inference.',
        proposal_sha256=dict(ridge=PROPOSAL_SHA[0],reception_calibration=PROPOSAL_SHA[1]),
        input_sha256=dict(ridge_canonical_predictors=rd['training_predictors_canonical_sha256'],ridge_canonical_labels=rd['separate_outcomes_canonical_sha256'],
            local_laws_gzip=cd['residual_forecasts_sha256'],reception_grade_gzip=cd['labels_sha256']),
        ridge=ridge_profile(predictions,outcomes,ridge),reception_calibration=reception_profile(residuals,grades,cal))
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+'\n')


if __name__ == '__main__':
    main()
