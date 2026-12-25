"""Descriptive, no-fit replay. Exact matching precedes statistical scoring."""
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import timedelta
from fractions import Fraction as F
from pathlib import Path
from statistics import mean
from . import s82_eval as rules
from .s82_eval_inference import cross_book
from .selection_policy import encoded
from .sources import immutable_write

METHODS = (*rules.MODELS, rules.MARKET)
KEY = ("season", "week", "athlete", "team", "opponent", "event", "category", "book", "period", "variant", "scheduled_kickoff")


def required(ok):
    if not ok:
        raise ValueError("Inconsistent source, clock, order or outcome")


def pair(row):
    line = F(row["line"])
    q = row["observations"]
    law = rules.paired_probability(row["book"], line, q)
    if law is None:
        required(rules.MARKET not in row["laws"])
        return None
    at = rules.stamp(q["over"]["quote_at"])
    cut = rules.stamp(row["cutoff"])
    required(cut - timedelta(hours=24) <= at <= cut < rules.stamp(row["scheduled_kickoff"]))
    required(line.denominator == 2 and line == F(row["law_threshold"]) and row["variant"] == "over-under")
    required(law == list(map(F, row["laws"][rules.MARKET])))
    return at


def movement(weekly, later):
    changes = Counter()
    prices = []
    for key, r in weekly.items():
        if key not in later:
            changes["no_later_frame_pair"] += 1
            continue
        s = later[key]
        if pair(s) <= pair(r) or rules.stamp(s["cutoff"]) <= rules.stamp(r["cutoff"]):
            changes["no_strictly_newer_quote"] += 1
            continue
        if F(s["line"]) != F(r["line"]):
            changes["higher_line" if F(s["line"]) > F(r["line"]) else "lower_line"] += 1
            continue
        changes["same_line"] += 1
        prices.append(abs(float(F(r["laws"][rules.MARKET][2]) - F(s["laws"][rules.MARKET][2]))))
    return dict(changes, changed_fair_price=sum(bool(x) for x in prices),
                mean_abs_over_probability_change=mean(prices) if prices else None)


def stats(rows, labels, method):
    cols = defaultdict(list)
    for r in rows:
        state = labels[r["case"]]["state"]
        if state not in ("over","under"):
            continue
        y = int(state == "over")
        p = float(F(r["laws"][method][2])) if method != "neutral" else .5
        market = float(F(r["laws"][rules.MARKET][2]))
        key = r["event"], r["athlete"], r["category"], r["period"]
        prob = p if y else 1-p
        cols[key].append((r, (market-y)**2, (p-y)**2, -math.log(prob) if prob else math.inf, p-y))
    def avg(k):
        return mean(mean(t[k] for t in group) for group in cols.values())
    comp = cross_book([(r,a,b) for group in cols.values() for r,a,b,_,_ in group])
    return dict(method=method, terms=comp["matched_book_terms"], outcomes=len(cols),
                games=len({k[0] for k in cols}), athletes=len({k[1] for k in cols}),
                brier=avg(2), log_loss=avg(3) if math.isfinite(avg(3)) else "infinite",
                signed_over_bias=avg(4), delta=comp["delta"], game_interval=comp["game_interval"],
                week_interval=comp["week_interval"])


def pricing(weekly, labels):
    # Quote-level costs and outcome-balanced reliability use different denominators.
    implied={side:[rules.implied(r["observations"][side]["price_american"]) for r in weekly.values()]
             for side in ("over","under")}
    means={side:float(mean(a)) for side,a in implied.items()}
    valid=[r for r in weekly.values() if labels[r["case"]]["state"] in ("under","over")]
    def key(r):
        return r["event"],r["athlete"],r["category"],r["period"]
    counts=Counter(map(key,valid))
    bands=[]
    for method in (*METHODS, "neutral"):
        buckets=defaultdict(list)
        for r in valid:
            p=F(1,2) if method=="neutral" else F(r["laws"][method][2])
            buckets[min(9,int(p*10))].append((1/counts[key(r)],float(p),int(labels[r["case"]]["state"]=="over")))
        for bucket,values in sorted(buckets.items()):
            mass=sum(w for w,p,y in values)
            bands.append(dict(method=method,decile=bucket,terms=len(values),outcome_weight=mass,
                              predicted=sum(w*p for w,p,y in values)/mass,observed=sum(w*y for w,p,y in values)/mass))
    return dict(mean_break_even=means,mean_overround=sum(means.values())-1,reliability=bands)


def replay(base):
    locks=json.loads(Path("reports/section82/eval-coverage.json").read_bytes())["source_locks"]
    def read(name, path):
        body=(base/path).read_bytes()
        required(hashlib.sha256(body).hexdigest()==locks[name])
        return [json.loads(v) for v in gzip.decompress(body).splitlines()]
    rows=read("predictions","predictions.ndjson.gz")
    orders=read("orders","orders.ndjson.gz")
    weekly={};later={};boards=defaultdict(list)
    for r in rows:
        if r["frame"] not in (rules.WEEKLY,rules.CLOCK) or r["book"] not in rules.SPORTSBOOKS:
            continue
        if r["frame"]==rules.WEEKLY:
            boards[r["book"],r["week"]].append(r)
        if pair(r) is None:
            continue
        target=weekly if r["frame"]==rules.WEEKLY else later
        k=tuple(r[f] for f in KEY)
        required(k not in target)
        target[k]=r
    paired=[o for o in orders if o["mask"]=="paired-price"]
    expected=[o for (b,w),terms in sorted(boards.items()) for o in rules.rank_lists(terms,b,w,"paired-price")]
    required(encoded(expected)==encoded(paired))
    lab=read("labels","labels-v2.ndjson.gz")
    labels={r["case"]:r for r in lab}
    required(len(labels)==len(lab)==len(rows)==len({r["case"] for r in rows}))
    lookup={r["case"]:r for r in weekly.values()}
    for k,r in lookup.items():
        state=labels[k]["state"]
        y=labels[k]["actual"]
        if y is not None:
            required(state==("over" if F(str(y))>F(r["line"]) else "under"))
        else:
            required(state in ("dnp","unknown"))
    scores=[]
    for w in (0,2,3):
        for cat in ("all",*rules.CATS):
            scope=[r for r in weekly.values() if w in (0,r["week"]) and cat in ("all",r["category"])]
            for m in (*METHODS,"neutral"):
                scores.append(dict(week=w,category=cat,**stats(scope,labels,m)))
    panels=defaultdict(list)
    for o in paired:
        panels[o["category"],o["comparison"],o["method"],o["side"]].append(o)
    lists=[]
    for (cat,mode,m,s),group in sorted(panels.items()):
        legs=[(lookup[k],labels[k]["state"],side) for o in group for k,side in o["members"]]
        wins=sum(st==side for r,st,side in legs)
        loss=sum(st!=side and st in ("over","under") for r,st,side in legs)
        lists.append(dict(category=cat,mode=mode,method=m,side=s,requested=6*len(group),filled=len(legs),
            wins=wins,loss=loss,dnp=sum(st=="dnp" for r,st,side in legs),unknown=sum(st=="unknown" for r,st,side in legs),
            empty=6*len(group)-len(legs),unique_outcomes=len({(r["event"],r["athlete"],r["category"]) for r,_,_ in legs}),
            games=len({r["event"] for r,_,_ in legs}),sweeps=sum(len(o["members"])==6 and all(labels[k]["state"]==side for k,side in o["members"]) for o in group)))
    return dict(scope="Historical W2 and W3, 2026. Book presentations overlap. No settlement inference.",
                inputs={k:locks[k] for k in ("labels","predictions","orders","registration")},
                pricing=pricing(weekly,labels),orders=len(paired),pairs=len(weekly),movements=movement(weekly,later),scores=scores,lists=lists)


if __name__=="__main__":
    import sys
    immutable_write(Path(sys.argv[2]),encoded(replay(Path(sys.argv[1]))))
