"""Section 96. Offline price screen on exposed observations, never a live selector."""
from collections import Counter, defaultdict
from datetime import timedelta
from fractions import Fraction as F
import gzip
import json
import math
from pathlib import Path
import random
from statistics import mean
import sys

from .s95 import (ROOT, KEY, MIX, PLAYER, MARKET, encoded, digest, pair, rules,
                  order, freeze, identity, over, required, immutable_write)

DESIGN = 'c25b404a386598ec7cec8ba5cb9275bbb22b73b4c4a8e8eef6d573534a5358b2'
FRESH, SCREEN = 'fresh-only', 'screen'
SIDES = ('over', 'under')
ARMS = (PLAYER, MARKET, MIX, FRESH, SCREEN)


def prob(row, method, side):
    x = over(row, MIX if method in (FRESH, SCREEN) else method)
    return x if side == 'over' else 1-x


def implied(row, side):
    result = rules.implied(row['observations'][side]['price_american'])
    required(result is not None)
    return result


def stage(row, side):
    at = pair(row)
    required(at is not None)
    if rules.stamp(row['cutoff']) - at > timedelta(hours=1):
        return 'older'
    if prob(row, MIX, side) <= F(1, 2):
        return 'other_direction_or_tie'
    if prob(row, MARKET, side) <= F(1, 2):
        return 'no_market_majority'
    if prob(row, MIX, side) <= implied(row, side):
        return 'below_or_equal_price'
    return 'qualifies'


def key(r):
    return tuple(r[k] for k in KEY)


def change(row, later, side):
    if later is None:
        return 'no_pair'
    required(key(row) == key(later) and later['frame'] == rules.CLOCK)
    if pair(later) <= pair(row) or rules.stamp(later['cutoff']) <= rules.stamp(row['cutoff']):
        return 'no_later_snapshot'
    if F(later['line']) != F(row['line']):
        return 'different_line'
    delta = prob(later, MARKET, side) - prob(row, MARKET, side)
    return 'toward' if delta > 0 else 'away' if delta < 0 else 'flat'


def prepare(rows, original):
    lookup, orders = freeze(rows, original)
    groups = defaultdict(list)
    for r in lookup.values():
        groups[r['week'], r['book']].append(r)
    cards = []
    for o in orders:
        if o['category'] != 'all' or o['mode'] != 'complete-policy':
            continue
        side = o['side']
        board = groups[o['week'], o['book']]
        stages = {r['case']:stage(r, side) for r in board}
        fresh = [r for r in board if stages[r['case']] != 'older']
        passed = [r for r in fresh if stages[r['case']] == 'qualifies']
        pools = {FRESH:fresh, SCREEN:passed}
        lists = {arm:o['lists'][arm] for arm in (PLAYER, MARKET, MIX)}
        for arm, pool in pools.items():
            lists[arm] = order(pool, o['mode'], MIX, side, 'all')
        required(lists[SCREEN]['eligible'] == len(passed))
        cards.append(dict(week=o['week'], book=o['book'], side=side, lists=lists,
                          funnel=dict(Counter(stages.values()))))
    required(len(cards) == len({(x['week'], x['book'], x['side']) for x in cards}) == 44)
    return lookup, orders, cards


def summarize(ids, lookup, labels, later, method, side):
    states = Counter(labels[i]['state'] for i in ids)
    bins = defaultdict(list)
    moves = Counter()
    for i in ids:
        r = lookup[i]
        moves[change(r, later.get(key(r)), side)] += 1
        if labels[i]['state'] not in SIDES:
            continue
        y = int(labels[i]['state'] == side)
        p = float(prob(r, method, side))
        q = float(prob(r, MARKET, side))
        like = p if y else 1-p
        bins[identity(r)].append([y,p,float(implied(r, side)),(p-y)**2,
                                  (q-y)**2,-math.log(like) if like else math.inf])
    def avg(col):
        if not bins:
            return None
        z = mean(mean(row[col] for row in vs) for vs in bins.values())
        return z if math.isfinite(z) else 'infinite'
    wins = states[side]
    losses = states['under' if side == 'over' else 'over']
    required(len(ids) == len(set(ids)) == wins + losses + states['unknown'] + states['dnp'])
    return dict(filled=len(ids), wins=wins, losses=losses, unknown=states['unknown'],
                dnp=states['dnp'], decided=wins+losses, pushes=0, movement=dict(moves),
                athletes=len({lookup[i]['athlete'] for i in ids}),
                games=len({lookup[i]['event'] for i in ids}), decided_outcomes=len(bins),
                fallbacks=sum(lookup[i]['personal_fallback'] for i in ids),
                weighted_hit=avg(0), confidence=avg(1), break_even=avg(2),
                observed_minus_price=avg(0)-avg(2) if bins else None,
                brier=avg(3), market_brier=avg(4), neutral_brier=.25 if bins else None,
                log_loss=avg(5))


def interval(totals, slots):
    rng = random.Random(9601)
    values = [totals[k] for k in sorted(totals)]
    draws = sorted(sum(rng.choices(values,k=len(values)))/slots for _ in range(10000))
    return [draws[125], draws[9874]]


def contrast(a, b, side, lookup, labels, slots):
    game = {r['event']:0 for r in lookup.values()}
    week = {r['week']:0 for r in lookup.values()}
    for i in a ^ b:
        if labels[i]['state'] == side:
            game[lookup[i]['event']] += 1 if i in a else -1
            week[lookup[i]['week']] += 1 if i in a else -1
    net = sum(game.values())
    required(net == sum(week.values()))
    def pending(keys):
        return sum(labels[i]['state']=='unknown' for i in keys)
    return dict(net=net, slots=slots, shared=len(a&b), added=len(a-b), removed=len(b-a),
                lower=net-pending(b-a), upper=net+pending(a-b), delta=net/slots,
                game_interval=interval(game,slots), week_interval=interval(week,slots),
                week_net=week, games=len(game))


def compute(lookup, cards, labels, later):
    results, composition, pairs, funnel = [], [], [], []
    for w in (0,2,3):
        for s in SIDES:
            group = [o for o in cards if o['side']==s and w in (0,o['week'])]
            counts = sum((Counter(o['funnel']) for o in group),Counter())
            slots = 6*len(group)
            funnel.append(dict(week=w,side=s,board=sum(counts.values()),**counts))
            chosen = {}
            for arm in ARMS:
                selections = [o['lists'][arm]['members'] for o in group]
                ids = [i for members in selections for i in members]
                chosen[arm] = set(ids)
                rows = summarize(ids,lookup,labels,later,arm,s)
                full = [a for a in selections if len(a)==6]
                complete = [a for a in full if all(labels[i]['state'] in SIDES for i in a)]
                results.append(dict(week=w,side=s,arm=arm,requested=slots,empty=slots-len(ids),
                                    eligible=sum(o['lists'][arm]['eligible'] for o in group),
                                    lists=len(group), no_picks=selections.count([]),
                                    full=len(full), fully_decided=len(complete),
                                    all_hit=sum(all(labels[i]['state']==s for i in a) for a in complete),
                                    **rows))
                for cat in rules.CATS:
                    sub = [i for i in ids if lookup[i]['category']==cat]
                    composition.append(dict(week=w,side=s,arm=arm,category=cat,
                                        **summarize(sub,lookup,labels,later,arm,s)))
            if w == 0:
                pairs.append(dict(side=s,**contrast(chosen[SCREEN],chosen[MIX],s,lookup,labels,slots)))
    return dict(scores=results,composition=composition,paired=pairs,funnel=funnel)


def run(base, out):
    required(not out.resolve().is_relative_to(ROOT))
    required(digest((ROOT/'reports/section96/design.md').read_bytes()) == DESIGN)
    ref = json.loads((ROOT/'reports/section95/market.json').read_bytes())
    locks = ref['inputs']
    def read(k,filename):
        data = (base/(filename+'.ndjson.gz')).read_bytes()
        required(digest(data) == locks[k])
        return [json.loads(x) for x in gzip.decompress(data).splitlines()]
    rows = read('predictions','predictions')
    lookup, orders, cards = prepare(rows, read('orders','orders'))
    required(digest(encoded(dict(inputs=locks,design=ref['design'],rows=lookup,orders=orders))) == ref['orders_sha256'])
    blob = encoded(dict(design=DESIGN,inputs=locks,cards=cards))
    target = out/'locked.json.gz'
    immutable_write(target,gzip.compress(blob,mtime=0))
    required(gzip.decompress(target.read_bytes())==blob)
    later = {}
    for r in rows:
        if r['frame']==rules.CLOCK and pair(r):
            required(key(r) not in later)
            later[key(r)] = r
    data = read('labels','labels-v2')
    labels = {r['case']:r for r in data}
    required(len(labels)==len(rows)==len(data))
    for i,r in lookup.items():
        y = labels[i]['actual']
        required(labels[i]['state'] in ('dnp','unknown') if y is None else
                 F(str(y)).denominator==1 and labels[i]['state']==('over' if F(str(y))>F(r['line']) else 'under'))
    report = compute(lookup,cards,labels,later)
    for r in report['scores']:
        if r['arm'] in (FRESH,SCREEN):
            continue
        saved, = [v for v in ref['lists'] if (v['category'],v['week'],v['mode'],v['method'],v['side'])==
                  ('all',r['week'],'complete-policy',r['arm'],r['side'])]
        for k in ('requested','empty','filled','wins','losses','unknown','dnp'):
            required(r[k]==saved[k])
    immutable_write(out/'results.json',encoded(dict(design=DESIGN,lock=digest(blob),inputs=locks,**report)))


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))
