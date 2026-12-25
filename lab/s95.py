"""Exposed September diagnostic. Read-only with respect to all original issues."""
from collections import Counter, defaultdict
from fractions import Fraction as F
import hashlib
import gzip
import json
from pathlib import Path
import sys
from statistics import mean
from .s94_market import rules, pair, stats, KEY, required
from .s82_eval_inference import brier_pair, cross_book
from .selection_policy import encoded
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
DESIGN = "d4d1cb05d63c01149e121e9e20cad885a9f5610daa801831aeee368b53d4d74d"
LEAGUE, PLAYER = rules.MODELS
MARKET = rules.MARKET
SHRINK = "half-neutral"
MIX = "half-market"
MODES = ("fixed-side", "complete-policy")
METHODS = (LEAGUE, PLAYER, MARKET, SHRINK, MIX)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def midpoint(p, q):
    required(0 <= p <= 1 and 0 <= q <= 1)
    z = (p + q) / 2
    return [str(1-z), "0", str(z)]


def over(row, method):
    return F(row["laws"][method][2])


def side(p):
    return "over" if p > F(1,2) else "under" if p < F(1,2) else None


def order(rows, mode, method, direction, cat):
    items = []
    abstained = 0
    for r in rows:
        if cat not in ("all", r["category"]):
            continue
        s = side(over(r, LEAGUE if mode == "fixed-side" else method))
        if s is None:
            abstained += 1
        if s != direction:
            continue
        p = over(r, method)
        items.append((-(p if s=="over" else 1-p), r["athlete"], r["event"], r["category"], F(r["line"]), r["case"]))
    seen = set()
    members = []
    for _, athlete, _, _, _, case in sorted(items):
        if athlete not in seen:
            seen.add(athlete)
            members.append(case)
        if len(members) == 6:
            break
    return dict(members=members, eligible=len(items), board_abstain=abstained)


def freeze(rows, original):
    by_board = defaultdict(list)
    keys = set()
    for r in rows:
        if r["frame"] != rules.WEEKLY or r["book"] not in rules.SPORTSBOOKS or pair(r) is None:
            continue
        k = tuple(r[i] for i in KEY)
        required(k not in keys and r["period"] == "full-game statistical" and r["week"] in (2,3))
        keys.add(k)
        p, q = over(r, PLAYER), over(r, MARKET)
        laws = dict(r["laws"], **{MIX:midpoint(p,q), SHRINK:midpoint(p,F(1,2))})
        for law in laws.values():
            required(F(law[1]) == 0 and F(law[0])+F(law[2]) == 1)
        by_board[r["week"],r["book"]].append(dict(r, laws=laws))
    controls = {(o["week"], o["book"], o["comparison"], o["category"], o["side"],o["method"]):o
                for o in original if o["mask"]=="paired-price" and o["side"]!="mixed"}
    required(len(by_board)==22 and len(keys)==3569 and len(controls)==1320)
    result = []
    for (w,b), board in sorted(by_board.items()):
        for mode in MODES:
            for cat in ("all",*rules.CATS):
                for s in ("over","under"):
                    lists = {m:order(board,mode,m,s,cat) for m in METHODS}
                    for m in (LEAGUE, PLAYER, MARKET):
                        baseline = controls[w,b,mode,cat,s,m]
                        required(lists[m]["eligible"] == baseline["eligible"] and
                                 [[i,s] for i in lists[m]["members"]] == baseline["members"])
                    required(lists[PLAYER]==lists[SHRINK])
                    result.append(dict(week=w,book=b,mode=mode,category=cat,side=s,lists=lists))
    return {r["case"]:r for board in by_board.values() for r in board}, result


def identity(r):
    return r["event"],r["athlete"],r["category"],r["period"]


def selected(ids, s, m, lookup, labels):
    votes = defaultdict(list)
    counts = Counter()
    for i in ids:
        r = lookup[i]
        state = labels[i]["state"]
        counts[state] += 1
        if state in ("under","over"):
            p = over(r,m)
            votes[identity(r)].append((int(state==s),float(p if s=="over" else 1-p)))
    def avg(j):
        return mean(mean(v[j] for v in group) for group in votes.values()) if votes else None
    return dict(filled=len(ids),wins=counts[s],losses=counts["over"]+counts["under"]-counts[s],
                unknown=counts["unknown"],dnp=counts["dnp"],decided_outcomes=len(votes),
                games=len({lookup[i]["event"] for i in ids}),athletes=len({lookup[i]["athlete"] for i in ids}),
                weighted_hit=avg(0),confidence=avg(1))


def evaluate(lookup, orders, labels):
    panels = defaultdict(list)
    for o in orders:
        for week in (0,o["week"]):
            panels[week,o["category"],o["mode"],o["side"]].append(o)
    scores, lists, diagnosis = [], [], []
    for week in (0,2,3):
        for cat in ("all",*rules.CATS):
            rows=[r for r in lookup.values() if week in (0,r["week"]) and cat in ("all",r["category"])]
            for m in (*METHODS,"neutral"):
                row=stats(rows,labels,m)
                if m==MIX:
                    row["contrasts"]={a:cross_book(brier_pair(rows,labels,a,MIX,1)) for a in (PLAYER,SHRINK)}
                scores.append(dict(week=week,category=cat,available=len(rows),
                                   fallback=sum(r["personal_fallback"] for r in rows),**row))
    for (week,cat,mode,s), group in sorted(panels.items()):
        members={m:[i for o in group for i in o["lists"][m]["members"]] for m in METHODS}
        for m, ids in members.items():
            values=selected(ids,s,m,lookup,labels)
            required(len(ids)==len(set(ids))==sum(values[k] for k in ("wins","losses","unknown","dnp")))
            overlap={}
            for other in (PLAYER,MARKET):
                shared=set(ids)&set(members[other])
                overlap[other]=dict(shared=len(shared),shared_wins=sum(labels[i]["state"]==s for i in shared),
                                    new=len(ids)-len(shared),removed=len(members[other])-len(shared),
                                    changed_side=sum(side(over(lookup[i],other)) not in (s,None) for i in ids)
                                    if mode=="complete-policy" else 0)
            lists.append(dict(week=week,category=cat,mode=mode,side=s,method=m,
                              requested=6*len(group),empty=6*len(group)-len(ids),
                              eligible=sum(o["lists"][m]["eligible"] for o in group),
                              board_abstain=sum(o["lists"][m]["board_abstain"] for o in group),
                              sweeps=sum(len(o["lists"][m]["members"])==6 and all(
                                  labels[i]["state"]==s for i in o["lists"][m]["members"]) for o in group),
                              overlap=overlap,**values))
        if mode=="complete-policy" and cat=="all":
            sets=defaultdict(list)
            for i in members[PLAYER]:
                r=lookup[i]
                q=side(over(r,MARKET))
                sets["agreement",("agree" if q==s else "disagree" if q else "even")].append(i)
                sets["support",("fallback" if r["personal_fallback"] else "personal")].append(i)
                sets["composition",r["category"]].append(i)
            for (field,key),ids in sorted(sets.items()):
                diagnosis.append(dict(week=week,side=s,field=field,group=key,**selected(ids,s,PLAYER,lookup,labels)))
    return dict(scores=scores,lists=lists,diagnosis=diagnosis)


def run(base, private):
    required(not private.resolve().is_relative_to(ROOT))
    required(digest((ROOT/"reports/section95/design.md").read_bytes())==DESIGN)
    locks=json.loads((ROOT/"reports/section94/market.json").read_bytes())["inputs"]
    def read(key,path):
        data=(base/path).read_bytes()
        required(digest(data)==locks[key])
        return [json.loads(s) for s in gzip.decompress(data).splitlines()]
    lookup,orders=freeze(read("predictions","predictions.ndjson.gz"),read("orders","orders.ndjson.gz"))
    raw=encoded(dict(inputs=locks,design=DESIGN,rows=lookup,orders=orders))
    immutable_write(private/"research-orders.json.gz",gzip.compress(raw,mtime=0))
    required(gzip.decompress((private/"research-orders.json.gz").read_bytes())==raw)
    lab=read("labels","labels-v2.ndjson.gz")
    labels={v["case"]:v for v in lab}
    required(len(labels)==len(lab) and len(lookup)==3569)
    for k,r in lookup.items():
        state,y=labels[k]["state"],labels[k]["actual"]
        required(state in ("unknown","dnp") if y is None else
                 F(str(y)).denominator==1 and state==("over" if F(str(y))>F(r["line"]) else "under"))
    result=dict(design=DESIGN,orders_sha256=digest(raw),inputs=locks,**evaluate(lookup,orders,labels))
    immutable_write(private/"results.json",encoded(result))


if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
