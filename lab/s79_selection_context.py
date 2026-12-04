"""Same-case reception carryover comparison and earlier-only selection context."""
from collections import Counter, defaultdict
from fractions import Fraction
from math import log, sqrt
from pathlib import Path
from statistics import mean, median, pstdev
import argparse
import json

import numpy as np

from .s77_windows import CATS, digest, gz_records, put
from .s79_selection import CAPS, CARRY, RAW, WEBSITE, WEEKS, LockedSources, unique_order, write
from .s79_selection_scores import GRADES, outcome
from .selection_policy import PICK_LIMITS


def binned(values, lower, upper):
    if values is None:
        return "missing"
    if values < lower:
        return "low"
    return "mid" if values < upper else "high"


def load(archive, out):
    source = LockedSources(archive)
    rows = {r["case_id"]:r for r in source.rows("input/section77/retained/windows/offer-index.ndjson.gz")
            if r["edition"]=="original_preslate"}
    for r in rows.values():
        r["athlete"] = ("gsis:"+r["gsis"]) if r["gsis"] else ("source:"+r["player"])
    candidates=defaultdict(dict)
    expected=json.loads((out/"freeze.json").read_bytes())
    if digest(out/"candidate-rows.ndjson.gz") != expected["forecasts"] or digest(out/"orders.ndjson.gz") != expected["orders"]:
        raise ValueError("Section 79 freeze differs")
    keep=(*CARRY,RAW,WEBSITE,"all-p100","all-p000")
    for r in gz_records(out/"candidate-rows.ndjson.gz"):
        if r["method"] in keep:
            candidates[r["method"]][r["case_id"]]=r
    labels={x["case_id"]:x for x in source.rows("evidence/mixtures/grade-join.ndjson.gz")}
    common=candidates["all-p100"].keys() & candidates["all-p000"].keys() & candidates[RAW].keys()
    return source,rows,candidates,labels,common


def carry_comparison(rows,candidates,labels,common,out):
    arms=CARRY
    pool=common & candidates[arms[0]].keys() & candidates[arms[1]].keys()
    paired_lists=[]
    reports=[]
    for cat in ("all",*CATS):
        group=sorted(i for i in pool if cat=="all" or rows[i]["category"]==cat)
        for side in ("under","over","mixed"):
            weeks, games={},{}
            for arm in arms:
                weeks[arm]=defaultdict(Counter)
                games[arm]=defaultdict(Counter)
                for w in WEEKS:
                    ranked=sorted((i for i in group if rows[i]["week"]==w and candidates[arm][i]["side"]!="abstain" and
                                   (side=="mixed" or candidates[arm][i]["side"]==side)),
                                  key=lambda i:(-Fraction(*candidates[arm][i]["score"]),i))
                    order=unique_order(ranked,rows)
                    paired_lists.append(dict(method=arm,week=w,category=cat,side=side,members=order))
                    for cap in CAPS:
                        for i in order[:cap]:
                            o=outcome(labels[i]["statistical_side"],candidates[arm][i]["side"])
                            weeks[arm][cap,w][o]+=1
                            games[arm][cap,rows[i]["game"]][o]+=1
            qualified_weeks=sorted({rows[i]["week"] for i in group})
            eligible_games=sorted({rows[i]["game"] for i in group})
            for cap in CAPS:
                totals={}
                for arm in arms:
                    total=Counter()
                    for w in WEEKS:
                        total.update(weeks[arm][cap,w])
                    totals[arm]={**{m:total[m] for m in GRADES},"selected":sum(total.values()),
                        "unfilled":8*cap-sum(total.values()),"all_hit":sum(weeks[arm][cap,w]["wins"]==cap for w in WEEKS)}
                wdiff=np.array([weeks[arms[1]][cap,w]["wins"]-weeks[arms[0]][cap,w]["wins"] for w in qualified_weeks])
                gdiff=np.array([games[arms[1]][cap,g]["wins"]-games[arms[0]][cap,g]["wins"] for g in eligible_games])
                ci_w=ci_g=diff=None
                if len(wdiff):
                    rng=np.random.default_rng(79012)
                    ci_w=np.quantile(wdiff[rng.integers(0,len(wdiff),(5000,len(wdiff)))].mean(axis=1)/cap,[.025,.975]).tolist()
                    ci_g=np.quantile(gdiff[rng.integers(0,len(gdiff),(5000,len(gdiff)))].sum(axis=1)/(cap*len(wdiff)),[.025,.975]).tolist()
                    diff=float(wdiff.mean()/cap)
                reports.append(dict(category=cat,side=side,capacity=cap,weeks=qualified_weeks,games=len(eligible_games),
                                    eligible=len(group),players=len({rows[i]["athlete"] for i in group}),
                                    methods=totals,advantage_shrink_wins_per_scheduled_slot=diff,
                                    week_interval=ci_w,game_interval=ci_g))
    put(out/"carry-shared-orders.ndjson.gz", paired_lists,immutable=True)
    return reports


def context(rows,candidates,labels,common,source,out):
    histories=defaultdict(list)
    for r in source.rows("input/section77/materials/section77/intake/history.ndjson.gz"):
        if r["season"]==2026:
            histories[r["gsis"],r["team"],r["role"]].append(r)
    player_errors=defaultdict(dict)
    contextual={}
    for week in WEEKS:
        pending=defaultdict(dict)
        for i,r in sorted(rows.items()):
            if r["week"]!=week:
                continue
            scale=PICK_LIMITS[r["category"]][0]
            key=r["gsis"],r["team"],r["role"],r["category"]
            past=[s["stats"][r["category"]] for s in histories[key[:3]] if s["week"]<week and s["stats"].get(r["category"]) is not None]
            errors=list(player_errors[key].values())
            contextual[i]=dict(earlier_median_minus_mean=(median(past)-mean(past))/scale if len(past)>=3 else None,
                earlier_variability=pstdev(past)/scale if len(past)>=3 else None,
                earlier_provider_minus_actual=mean(errors)/scale if len(errors)>=3 else None)
            target=labels[i]
            if r["gsis"] and i in candidates[RAW] and target["actual"] is not None and target["statistical_side"] in ("over","under"):
                e=candidates[RAW][i]["point"]-target["actual"]
                if pending[key].setdefault(r["game"],e)!=e:
                    raise ValueError("Two underlying provider errors for one game")
        for key,values in pending.items():
            player_errors[key].update(values)
    output=[]
    weeks=defaultdict(list)
    for r in gz_records(out/"orders.ndjson.gz"):
        if r["mask"]=="common-all" and r["category"]=="all" and r["side"] in ("over","under") and r["method"] in (WEBSITE,RAW):
            weeks[r["method"],r["side"]].append(r["members"])
    for arm in (WEBSITE,RAW):
        for side in ("under","over"):
            for cap in (0,6,12):
                ids=(sorted(i for i in common if candidates[arm][i]["side"]==side) if cap==0 else
                     [i for order in weeks[arm,side] for i in order[:cap]])
                for k,lo,hi in (("earlier_median_minus_mean",-.25,.25),("earlier_variability",1,2),("earlier_provider_minus_actual",-.5,.5)):
                    for group in ("missing","low","mid","high"):
                        subset=[i for i in ids if binned(contextual[i][k],lo,hi)==group]
                        ys=[contextual[i][k] for i in subset if contextual[i][k] is not None]
                        marks=Counter(outcome(labels[i]["statistical_side"],side) for i in subset)
                        output.append(dict(method=arm,side=side,capacity=cap,feature=k,stratum=group,lower=lo,upper=hi,
                                           selected=len(subset),mean=mean(ys) if ys else None,
                                           games=len({rows[i]["game"] for i in subset}),players=len({rows[i]["athlete"] for i in subset}),
                                           **{m:marks[m] for m in GRADES}))
    return output


def carry_ordinary(rows, candidates, labels, common):
    both = common & candidates[CARRY[0]].keys() & candidates[CARRY[1]].keys()
    records = []
    for cat in ("all",*CATS):
        group = sorted(i for i in both if cat == "all" or rows[i]["category"] == cat)
        for frame in ("both-supported","both-direction-issued"):
            ids = group if frame=="both-supported" else [i for i in group if all(candidates[a][i]["side"]!="abstain" for a in CARRY)]
            for arm in CARRY:
                by_side = defaultdict(Counter)
                scored = []
                for i in ids:
                    c = candidates[arm][i]
                    y = labels[i]
                    if c["side"]!="abstain":
                        by_side[c["side"]][outcome(y["statistical_side"],c["side"])]+=1
                    if y["statistical_side"] in ("over","under") and y["offensive_appearance"]:
                        p = c["p_over"] if y["statistical_side"]=="over" else 1-c["p_over"]
                        scored.append(p)
                zeros = scored.count(0.)
                issued = sum(n for counts in by_side.values() for n in counts.values())
                records.append(dict(category=cat,frame=frame,method=arm,available=len(ids),
                        games=len({rows[i]["game"] for i in ids}),players=len({rows[i]["athlete"] for i in ids}),
                        issued=issued,abstained=len(ids)-issued,outcomes={s:dict(c) for s,c in by_side.items()},
                        proper_cases=len(scored),binary_brier=mean((1-p)**2 for p in scored) if scored else None,
                        natural_log_loss=-mean(log(p) for p in scored) if scored and not zeros else None,zero_mass=zeros))
    return records


def run(archive,out,public):
    src,rows,candidates,labels,common=load(archive,out)
    paired=carry_comparison(rows,candidates,labels,common,out)
    features=context(rows,candidates,labels,common,src,out)
    write(public/"selection-context.json",dict(
        carryover=paired, carry_ordinary=carry_ordinary(rows,candidates,labels,common),carryover_mask="Section 78 common-all intersect both carry-current and carry-prior1 supported before rankings; .50 abstains separately.",
        private_orders=digest(out/"carry-shared-orders.ndjson.gz"),context=features,
        feature_contract="Same team/position player, earlier weeks only. Median minus mean and population standard deviation require three qualified earlier statistical appearances. Earlier literal provider error deducts actual from issued raw point, deduplicated across offers within player/game/category; at least three. Units are source category scaling units. Range bins are descriptive secondary investigation.",
        inference="Historical development only. Exploratory intervals retain game or week blocks without adjustment; no model selected using them."))


if __name__=="__main__":
    p=argparse.ArgumentParser(__doc__)
    for key in ("archive","out","public"):
        p.add_argument("--"+key,type=Path,required=True)
    args=p.parse_args()
    run(args.archive,args.out,args.public)
