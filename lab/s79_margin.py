"""Attribute realized selection margins using the frozen Section 78 membership."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from .selection_policy import PICK_LIMITS

REG = Path(__file__).resolve().parents[1] / 'reports/section79/margin-registration.json'
NATIVE = 'original-website-selection'
METHODS = ('saved-website', 'saved-raw', 'saved-half', 'saved-full', 'all-p075', 'all-p050', NATIVE)
CAPACITIES = (1, 3, 6, 12)
KEY = ('season', 'week', 'event', 'game', 'gsis', 'team', 'opponent', 'role')
STATUSES = ('wins', 'losses', 'push', 'dnp', 'unknown')
FIELDS = ('threshold_minus_raw', 'provider_minus_actual', 'line_minus_actual', 'full_minus_raw')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    with gzip.open(path, 'rt') as stream:
        yield from map(json.loads, stream)


def fraction(value):
    return Fraction(str(value))


def terms(line, raw, full, actual, side):
    line, raw, full, actual = map(fraction, (line, raw, full, actual))
    sign = 1 if side == 'under' else -1
    margin = (sign * (line-raw), sign * (raw-actual), sign * (line-actual), full-raw)
    if margin[0] + margin[1] != margin[2]:
        raise ValueError('Nonadditive signed margin')
    if line in (actual, raw, full):
        credit = 'ties'
    else:
        r = (raw > line) == (actual > line)
        f = (full > line) == (actual > line)
        credit = {(True, True): 'both_correct', (True, False): 'raw_only_correct',
                  (False, True): 'full_only_correct', (False, False): 'neither_correct'}[r, f]
    return margin, credit


def workload(offer, grade, histories):
    if grade == 'dnp':
        return 'statistical DNP'
    exp = offer['target_expected_snaps']
    key = tuple(offer[k] for k in KEY)
    if not exp or exp <= 0:
        return 'missing positive earlier estimate'
    if key not in histories:
        return 'unmatched role/event/identity'
    candidates = histories[key]
    if len(candidates) != 1:
        return 'ambiguous participation'
    snaps, appearance = next(iter(candidates))
    if snaps is None or snaps < 0:
        return 'unknown offensive snaps'
    if snaps == 0:
        return 'zero offensive snaps'
    ratio = fraction(snaps) / fraction(exp)
    return '<0.50' if ratio < Fraction(1, 2) else ('0.50–<0.80' if ratio < Fraction(4, 5) else '>=0.80')


def standardize(rows, pool):
    strata = defaultdict(Counter)
    for r in rows:
        if r['status'] in ('wins', 'losses'):
            strata[r['week'], r['category']][r['status']] += 1
    expected = outside = Fraction()
    comparable = outside_matched = outside_wins = 0
    for key, selected in strata.items():
        wins, decided = pool[key]
        n = selected.total()
        if decided < n or wins < selected['wins'] or decided-wins < selected['losses']:
            raise ValueError('Selected rows exceed the declared comparison population')
        expected += Fraction(n * wins, decided)
        comparable += n
        if decided > n:
            outside += Fraction(n * (wins-selected['wins']), decided-n)
            outside_matched += n
            outside_wins += selected['wins']
    return {'same_week_category_expected_wins': float(expected) if comparable else None,
            'matched_for_standardization': comparable,
            'outside_selected_expected_wins': float(outside) if outside_matched else None,
            'outside_selected_matched': outside_matched, 'outside_selected_observed_wins': outside_wins}


def cluster_summary(rows, key):
    groups = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        g = groups[row[key]]
        if row['status'] in ('wins', 'losses'):
            g[0] += row['status'] == 'wins'
            g[1] += 1
        if row['credit'] not in (None, 'ties'):
            g[2] += (row['credit'] == 'full_only_correct') - (row['credit'] == 'raw_only_correct')
    w = sum(g[0] for g in groups.values())
    n = sum(g[1] for g in groups.values())
    leave = [(w-a)/(n-b) for a,b,_ in groups.values() if n>b]
    compare = Counter(r[key] for r in rows if r['credit'] not in (None, 'ties'))
    ids = sorted(compare)
    interval = None
    if len(ids) > 1:
        counts = np.asarray([compare[k] for k in ids])
        delta = np.asarray([groups[k][2] for k in ids])
        samples = np.random.default_rng(20261204).integers(0, len(ids), (10000,len(ids)))
        ratios = delta[samples].sum(axis=1) / counts[samples].sum(axis=1)
        interval = np.quantile(ratios, [.025, .975]).tolist()
    return {'clusters': len(groups), 'paired_clusters': len(ids), 'full_minus_raw_accuracy_interval': interval,
            'leave_one_out_hit_rate_range': [min(leave),max(leave)] if leave else None}


def summarize(rows, pool, category):
    counts = Counter(r['status'] for r in rows)
    avail = [r for r in rows if r['margin'] is not None]
    sums = [Fraction() for _ in FIELDS]
    credit = Counter(r['credit'] for r in avail)
    for r in avail:
        scale = fraction(PICK_LIMITS[r['category']][0]) if category == 'all' else 1
        for i, v in enumerate(r['margin']):
            sums[i] += v / scale
    return {'selected':len(rows), 'known':counts['wins']+counts['losses']+counts['push'],
            **{k:counts[k] for k in STATUSES}, 'margin_n':len(avail),
            **{k: float(v/len(avail)) if avail else None for k,v in zip(FIELDS,sums)},
            **{k:credit[k] for k in ('raw_only_correct','full_only_correct','both_correct','neither_correct','ties')},
            'distinct_games':len({r['game'] for r in rows}), 'distinct_weeks':len({r['week'] for r in rows}),
            'distinct_players':len({r['player'] for r in rows}),
            'wins_despite_opposing_provider_error':sum(r['margin'][1]<0 and r['margin'][2]>0 for r in avail),
            **standardize(rows,pool)}


def build(archive, mixtures, private, public):
    paths = {'offer_index':archive/'retained/windows/offer-index.ndjson.gz',
             'history':archive/'materials/section77/intake/history.ndjson.gz',
             'predictions':mixtures/'forecasts.ndjson.gz','labels':mixtures/'grade-join.ndjson.gz',
             'ranks':mixtures/'ranks.ndjson.gz'}
    reg = json.loads(REG.read_bytes())
    locks = {k:digest(p) for k,p in paths.items()}
    if locks != reg['inputs']:
        raise ValueError('Registered evidence changed')
    offers = {r['case_id']:r for r in read(paths['offer_index']) if r['edition']=='original_preslate'}
    labels = {r['case_id']:r for r in read(paths['labels'])}
    if set(labels) != set(offers) or len(offers)!=7653:
        raise ValueError('Outcome population mismatch')
    histories = defaultdict(set)
    for h in read(paths['history']):
        histories[tuple(h[k] for k in KEY)].add((h['snaps'], h['appearance']))
    pred = defaultdict(dict)
    for cid, model, point, over, _, _, side, _ in read(paths['predictions']):
        if model in (*METHODS, 'all-p100','all-p000'):
            if model in pred[cid]:
                raise ValueError('Duplicate forecast')
            pred[cid][model] = (point, side, point is not None or over is not None)
    common = {cid for cid,v in pred.items() if all(v[m][2] for m in ('all-p100','all-p000','saved-raw'))}
    pools = defaultdict(lambda:defaultdict(lambda:[0,0]))
    for cid,o in offers.items():
        actual = labels[cid]['statistical_side']
        if actual not in ('over','under'):
            continue
        for m in METHODS:
            if m != NATIVE and cid not in common:
                continue
            side = pred[cid]['saved-website' if m == NATIVE else m][1]
            if side in ('over','under'):
                cell = pools[m,side][o['week'],o['category']]
                cell[0] += actual==side
                cell[1] += 1
    panels, work, cases = [], [], []
    groups = defaultdict(list)
    weeks = defaultdict(set)
    for rank in read(paths['ranks']):
        mask, m, side, wk = (rank[k] for k in ('mask','method','side','week'))
        if m not in METHODS or side not in ('over','under') or rank['category']!='all':
            continue
        if mask != ('own' if m==NATIVE else 'common-all'):
            continue
        for cap in CAPACITIES:
            key = m,mask,side,cap
            if wk in weeks[key]:
                raise ValueError('Duplicate ranking')
            weeks[key].add(wk)
            for order,cid in enumerate(rank['members'][:cap],1):
                o, g = offers[cid], labels[cid]
                actual_side = g['statistical_side']
                if o['week']!=wk or (m!=NATIVE and cid not in common):
                    raise ValueError('Frozen ranking inconsistent with population')
                status = ('wins' if side==actual_side else 'losses') if actual_side in ('over','under') else actual_side
                if status not in STATUSES:
                    raise ValueError('Unrecognized outcome state')
                raw = pred[cid]['saved-raw'][0]
                full = pred[cid]['saved-full'][0]
                margin, credit = (None,None)
                if g['actual'] is not None and raw is not None and full is not None:
                    margin,credit = terms(o['line'],raw,full,g['actual'],side)
                row = dict(case_id=cid,week=wk,game=o['game'],player=o['player'],category=o['category'],
                           role=o['role'],order=order,status=status,margin=margin,credit=credit,
                           snaps=workload(o,actual_side,histories))
                groups[key].append(row)
                cases.append(dict(row,method=m,mask=mask,side=side,capacity=cap,
                                  margin=list(map(str,margin)) if margin is not None else None))
    for (m,mask,side,cap), wks in sorted(weeks.items()):
        rows = groups[m,mask,side,cap]
        base = dict(method=m,mask=mask,side=side,capacity=cap)
        for cat in ('all',*sorted(PICK_LIMITS)):
            subset = rows if cat=='all' else [r for r in rows if r['category']==cat]
            panel = dict(base,category=cat,**summarize(subset,pools[m,side],cat))
            panel['unfilled'] = cap*len(wks)-len(rows) if cat=='all' else None
            if cat=='all' and cap in (6,12):
                panel['sensitivity'] = {k:cluster_summary(subset,k) for k in ('game','week')}
            panels.append(panel)
        if cap in (6,12):
            for label in sorted({r['snaps'] for r in rows}):
                counts = Counter(r['status'] for r in rows if r['snaps']==label)
                work.append(dict(base,stratum=label,selected=counts.total(),**{k:counts[k] for k in STATUSES}))
    private.mkdir(parents=True,exist_ok=True)
    casepath=private/'case-margins.ndjson.gz'
    with casepath.open('wb') as rawout, gzip.GzipFile(fileobj=rawout,mode='wb',filename='',mtime=0) as stream:
        for row in cases:
            stream.write((json.dumps(row,sort_keys=True,separators=(',',':'))+'\n').encode())
    data=dict(id=reg['id'],source_hashes=locks,case_ledger_sha256=digest(casepath),offers=len(offers),
              common_offers=len(common),panels=panels,workload=work,
              units='Native per category. All-category means divide each case by its original positive Website category pick scale. full_minus_raw is always full minus raw.',
              comparator='All eligible same-side printed decisions in each week/category. Native orders use their published point side on the original-offer edition. Outcomes used only for attribution.',
              limitations='Development-exposed original archive. Pool includes selected observations; outside-selected standardization omits strata without controls. Interval endpoints are descriptive, unadjusted. Snaps identify usage, with no medical attribution.')
    public.parent.mkdir(parents=True,exist_ok=True)
    public.write_text(json.dumps(data,sort_keys=True,indent=1,allow_nan=False)+'\n')
    return data


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    for name in ('archive','mixtures','private','public'):
        ap.add_argument('--'+name,type=Path,required=True)
    build(**vars(ap.parse_args()))
