"""Score binary probability complements once and audit preserved Section 79 lists."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path

from .s77_windows import CATS, digest, gz_records
from .s79_residual import LOCAL, NEUTRAL, PRIMARY
from .s79_residual_scores import read_frozen, summarize

PROTOCOL = Path(__file__).resolve().parents[1] / 'reports/section80/probability-registration.json'
PROTOCOL_SHA = '84ebd7a06b55f4e5369402fed40045cb58f6304aa18038c5f523b6a04bafc20d'
MASKS = ('own', 'common')
SIDES = ('over', 'under', 'mixed')


def check_forecast(row):
    laws = row['laws']
    if (LOCAL in laws) != (PRIMARY in laws):
        raise ValueError('asymmetric availability')
    if LOCAL not in laws:
        return
    q, p = laws[LOCAL][0], laws[PRIMARY][0]
    if not 0 <= q <= 1 or p != Fraction(1, 4) + q / 2:
        raise ValueError('wrong contraction')
    if row['qualified']:
        if row['state'] not in ('over', 'under'):
            raise ValueError('nondecisive qualified as binary')
        outcome = int(row['state'] == 'over')
        if (p - outcome) ** 2 != ((1 - p) - (1 - outcome)) ** 2:
            raise ValueError('incorrect class complement')


def lists_report(archive, rows, weeks):
    index = {r['case_id']: r for r in rows}
    orders = {}
    for entry in gz_records(archive):
        if entry['method'] not in (LOCAL, PRIMARY):
            continue
        key = (entry['mask'], entry['category'], entry['side'], entry['week'], entry['method'])
        if key in orders or entry['week'] not in weeks:
            raise ValueError('duplicate list or unexpected week')
        orders[key] = entry['members']
    result = []
    checked = 0
    for mask in MASKS:
        for category in ('all', *CATS):
            for side in SIDES:
                tally = Counter()
                games, athletes = set(), set()
                for week in weeks:
                    key = (mask, category, side, week)
                    order = orders.get((*key, LOCAL), [])
                    if order != orders.get((*key, PRIMARY), []):
                        raise ValueError('changed order or grade under contraction')
                    checked += bool(order)
                    entries = order[:6]
                    legrows = [index[case] for case, _, _ in entries]
                    if len({r['person'] for r in legrows}) != len(entries):
                        raise ValueError('duplicated athlete')
                    outcomes = []
                    for (case, direction, recorded), r in zip(entries, legrows):
                        if r['week'] != week or r['ranks'][LOCAL][0] != direction or (side != 'mixed' and direction != side):
                            raise ValueError('invalid side or origin')
                        state = r['state']
                        verdict = ('win' if state == direction else 'loss') if state in ('over','under') else state
                        if recorded != verdict:
                            raise ValueError('historical grade mismatch')
                        outcomes.append(verdict)
                    gs = [r['game'] for r in legrows]
                    games.update(gs)
                    athletes.update(r['person'] for r in legrows)
                    tally.update(outcomes)
                    tally['filled'] += len(entries)
                    tally['all_hit'] += outcomes.count('win') == 6
                    tally['potential_all_hit'] += len(entries) == 6 and all(x in ('win','unknown') for x in outcomes)
                    tally['fully_decided'] += len(entries) == 6 and all(x in ('win','loss') for x in outcomes)
                    tally['observed_loss_lists'] += 'loss' in outcomes
                    tally['within_list_pairs'] += len(gs) * (len(gs)-1)//2
                    tally['same_game_pairs'] += sum(a == b for a,b in combinations(gs,2))
                    tally['with_shared_game'] += len(set(gs)) < len(gs)
                requested = 6 * len(weeks)
                result.append(dict(mask=mask,category=category,side=side,requested=requested,
                    unfilled=requested-tally['filled'],weeks=weeks,distinct_games=len(games),
                    distinct_athletes=len(athletes),**{k:tally[k] for k in
                    ('filled','win','loss','push','dnp','unknown','all_hit','potential_all_hit','fully_decided',
                     'observed_loss_lists','within_list_pairs','same_game_pairs','with_shared_game')}))
    return result, checked


def calculate(residual, mixtures):
    if digest(PROTOCOL) != PROTOCOL_SHA:
        raise ValueError('changed protocol')
    contract = json.loads(PROTOCOL.read_text())
    if any(digest(residual/path) != expected for path,expected in contract['inputs'].items()):
        raise ValueError('frozen edition mismatch')
    if digest(mixtures/'grade-join.ndjson.gz') != contract['grade_sha256']:
        raise ValueError('grade edition mismatch')
    rows = list(read_frozen(residual, mixtures))
    for r in rows:
        check_forecast(r)
    scores, bins = [], []
    for mask in MASKS:
        pool = rows if mask == 'own' else [r for r in rows if r['common']]
        for cat in ('all', *CATS):
            population = [r for r in pool if cat=='all' or r['category']==cat]
            for method in (NEUTRAL,LOCAL,PRIMARY):
                stats = summarize(population,method)
                scores.append(dict(mask=mask,category=cat,method=method,**stats))
                groups = defaultdict(list)
                for r in population:
                    if method not in r['ranks']:
                        continue
                    side, confidence = r['ranks'][method]
                    groups[(side,min(9,int(confidence*10)))].append((r,confidence))
                for (side,decile), values in sorted(groups.items()):
                    good = [(r,p) for r,p in values if r['qualified']]
                    n = len(good)
                    confidence = sum(float(p) for _,p in good)/n if n else None
                    wins = sum(r['state']==side for r,p in good)
                    bins.append(dict(mask=mask,category=cat,method=method,side=side,lower=decile/10,
                        upper=(decile+1)/10,issued=len(values),graded=n,other=len(values)-n,wins=wins,
                        observed=wins/n if n else None,mean_confidence=confidence,
                        games=len({r['game'] for r,_ in good}),athletes=len({r['person'] for r,_ in good}),
                        weeks=sorted({r['week'] for r,_ in good})))
    tickets, checked = lists_report(residual/'residual-rank-members.ndjson.gz',rows,sorted({r['week'] for r in rows}))
    return dict(schema='s80-complements-lists/1',registration_sha256=PROTOCOL_SHA,
        qualification='S79 own and common masks, original case-ID tie rule, positive-use proper scores. Separate S80 policy-specific boards and native tie order. Binary scores count each offer once. Lists grade statistical full-game outcomes.',
        distinct_nonempty_orders_checked=checked,forecasts_read=len(rows),probability=scores,
        selected_side_reliability=bins,first_six=tickets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('residual','mixtures','output'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    result = calculate(args.residual,args.mixtures)
    args.output.write_text(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')


if __name__ == '__main__':
    main()
