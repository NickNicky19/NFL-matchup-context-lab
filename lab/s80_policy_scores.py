"""Score frozen historical Section 80 lists and keep all requested-slot denominators."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import gzip
import io
import json
import math
from pathlib import Path

import numpy as np

from .s77_windows import ROOT, digest, encode, gz_records
from .s79_selection import CAPS, WEEKS, write
from .s80_policy import CATEGORIES, COMPARISONS, LOCKS, load, locked

KEYS = ("scope","comparison","arm","category","side","capacity","period")
COUNTS = ("requested","filled","wins","losses","dnp","push","unknown","unfilled","athletes","games","weeks",
          "scheduled_weeks","all_hit","complete_graded","fully_qualified_lists","eligible","supported","abstentions",
          "side_pool","disagreement","preference_abstained","decided")
MEASURES = ("accuracy","correct_per_slot","forecast_coverage","outcome_coverage","qualified_per_requested","lower","upper")
PAIRED = ("delta","delta_lower","delta_upper","week_ci_low","week_ci_high","game_ci_low","game_ci_high")
COLS = (*KEYS,*COUNTS,*MEASURES,*PAIRED)
LABELS = ("over","under","dnp","push","unknown")


def ratio(x,y):
    return round(x/y,8) if y else None


def distribution(x):
    return float(np.mean(x)) if len(x) else None


def mark(state, side):
    if state not in LABELS or side not in ("over","under"):
        raise ValueError("Unknown source grade or unqualified selection side")
    return ("wins" if state == side else "losses") if state in ("over","under") else state


def paired_bounds(first, second, grades):
    """Cancel the same unknown side and sharpen opposite-side uncertainty on mixed lists."""
    total = defaultdict(Counter)
    delta = 0
    for sign,members in ((1,first),(-1,second)):
        for case_id,side in members:
            state = grades[case_id]["statistical_side"]
            if state == "unknown":
                total[case_id][side] += sign
            else:
                delta += sign * (state == side)
    return delta + sum(min(v["over"],v["under"]) for v in total.values()), delta + sum(max(v["over"],v["under"]) for v in total.values())


def block_values(a,b,grades,identity):
    games, weeks = Counter(),Counter()
    for week,(aa,bb) in enumerate(zip(a,b,strict=True)):
        weeks[week]=0
        for sign,members in ((1,aa),(-1,bb)):
            for i,s in members:
                gain = sign * (grades[i]["statistical_side"] == s)
                games[identity[i]["game"]] += gain
                weeks[week] += gain
    return list(weeks.values()), list(games.values())


def interval(values, requested, bootstrap=False):
    if len(values)<2 or requested<=0:
        return [None,None]
    v=np.asarray(values,dtype=float)
    if bootstrap:
        draws=np.random.default_rng(8001).choice(v,(20000,len(v))).sum(axis=1)/requested
        return {str(n):[round(float(x),8) for x in np.quantile(draws,[.025/n,1-.025/n])] for n in (4,6)}
    # Exploratory cluster approximation. Singleton/no-cluster CIs are unavailable.
    center=sum(values)/requested
    width=1.95996398454*math.sqrt(len(v))*float(v.std(ddof=1))/requested
    return [round(center-width,8),round(center+width,8)]


def verified_inputs(evidence, out):
    receipt=json.loads((out/"freeze.json").read_bytes())
    for key,pin in receipt["outputs"].items():
        if digest(out/(key+".ndjson.gz")) != pin:
            raise ValueError("Historical Section 80 frozen population/orders changed")
    grades={}
    for r in gz_records(locked(evidence,"grades")):
        if r["case_id"] in grades or r["statistical_side"] not in LABELS:
            raise ValueError("Duplicate or unsupported original grade")
        grades[r["case_id"]] = r
    ids = {r["case_id"]:r for r in gz_records(out/"case-identity.ndjson.gz")}
    if not ids.keys()<=grades.keys() or len(ids)!=receipt["eligible"]:
        raise ValueError("Cannot restore every original historical term and status")
    return receipt,grades,ids


def assess(rows, picks, cap, labels, ids):
    c = Counter()
    athletes, games, weeks = set(),set(),set()
    for row,chosen in zip(rows,picks,strict=True):
        if len(chosen)>cap or len({ids[i]["athlete"] for i,_ in chosen})!=len(chosen):
            raise ValueError("Invalid final list or duplicate athlete")
        marks=Counter(mark(labels[i]["statistical_side"],side) for i,side in chosen)
        c.update(marks)
        c.update(requested=cap,filled=len(chosen),unfilled=cap-len(chosen),
                 eligible=row["source_eligible"],supported=row["joint_supported"],abstentions=row["own_abstained"],
                 side_pool=row["side_pool"],disagreement=row["disagreement"],preference_abstained=row["preference_abstained"],
                 all_hit=int(marks["wins"]==cap),complete_graded=int(marks["wins"]+marks["losses"]==cap),
                 fully_qualified_lists=int(len(chosen)==cap and not marks["unknown"]))
        athletes.update(ids[i]["athlete"] for i,_ in chosen)
        games.update(ids[i]["game"] for i,_ in chosen)
        if chosen:
            weeks.add(row["week"])
    c.update(athletes=len(athletes),games=len(games),weeks=len(weeks),scheduled_weeks=len(rows),decided=c["wins"]+c["losses"])
    values = dict(accuracy=ratio(c["wins"],c["decided"]),correct_per_slot=ratio(c["wins"],c["requested"]),
        forecast_coverage=ratio(c["supported"],c["eligible"]),outcome_coverage=ratio(c["decided"],c["filled"]),
        qualified_per_requested=ratio(c["filled"]-c["unknown"],c["requested"]),
        lower=ratio(c["wins"],c["requested"]),upper=ratio(c["wins"]+c["unknown"],c["requested"]))
    return {**{k:c[k] for k in COUNTS}, **values}


def csv_gzip(path, columns, rows):
    with path.open("wb") as out:
        with gzip.GzipFile(filename="",mode="wb",fileobj=out,mtime=0,compresslevel=6) as gz:
            with io.TextIOWrapper(gz, encoding="utf8",newline="") as t:
                w=csv.writer(t,lineterminator="\n")
                w.writerow(columns)
                w.writerows(rows)


def summaries(public, evidence, out):
    receipt,grades,ids = verified_inputs(evidence,out)
    grouped=defaultdict(lambda:defaultdict(list))
    for r in gz_records(out/"orders.ndjson.gz"):
        grouped[r["scope"],r["comparison"],r["category"],r["side"]][r["arm"]].append(r)
    sensitivity = receipt.get("statistical_sensitivity",False)
    panels, weekly, primary = [],[],[]
    for (scope,comparison,cat,side),arms in sorted(grouped.items()):
        for cap in CAPS:
            selections={arm:[r["members"][:cap] for r in rows] for arm,rows in arms.items()}
            for arm, rows in arms.items():
                if [r["week"] for r in rows] != list(WEEKS):
                    raise ValueError("Missing registered slate")
                for r, picks in zip(rows,selections[arm],strict=True):
                    stats=assess([r],[picks],cap,grades,ids)
                    key=[scope,comparison,arm,cat,side,cap,"W"+str(r["week"])]
                    weekly.append(key+[stats[k] for k in (*COUNTS,*MEASURES)])
            a,b=selections["challenger"],selections["website"]
            week,game=block_values(a,b,grades,ids)
            n=cap*len(WEEKS)
            delta=sum(week)/n
            lo,hi=paired_bounds([x for s in a for x in s],[x for s in b for x in s],grades)
            paired=dict(delta=round(delta,8),delta_lower=ratio(lo,n),delta_upper=ratio(hi,n))
            is_primary=(scope=="complete-policy" and cat=="all" and cap==6 and side in ("over","under")
                        and comparison in ("raw-provider","contracted-residual"))
            ci_info={}
            for unit,values in (("game",game),("week",week)):
                ci=interval(values,n,bootstrap=is_primary)
                if is_primary:
                    ci_info[unit]=ci
                    ci=ci["4"] if isinstance(ci,dict) else [None,None]
                paired[unit+"_ci_low"],paired[unit+"_ci_high"]=ci
            summary={}
            for arm,rows in arms.items():
                metrics=assess(rows,selections[arm],cap,grades,ids)
                val={**metrics,**paired}
                summary[arm]=metrics
                panels.append([scope,comparison,arm,cat,side,cap,"W5–12"]+[val[k] for k in (*COUNTS,*MEASURES,*PAIRED)])
            if is_primary:
                primary.append(dict(comparison=comparison,side=side,capacity=cap,
                    period="2026 W5–12",weeks=list(WEEKS),arms=summary,paired=paired,
                    paired_statistical_win_difference=sum(week),paired_unknown_bounds=[lo,hi],intervals=ci_info,
                    distinct_selected_game_union=len(game),week_differences=week))
    public.mkdir(parents=True,exist_ok=True)
    write(public/"policy-panels.json",dict(columns=COLS,rows=panels,
        period="Retrospective development, 2026 W5–12. Unit is one requested weekly list on a pair-specific board. TD/PPR are unsupported; their unfilled counts report unavailable contract capacity.",
        definitions=dict(abstentions="All own-policy no-direction terms in the shared board (before side filtering).",
                         supported="Qualified jointly available Website and challenger forecasts before side selection.",
                         forecast_coverage="Jointly supported / source eligible.",outcome_coverage="Decisive / filled.",
                         lower="Confirmed wins / requested.",upper="(Confirmed wins + unresolved) / requested.",
                         weeks="Distinct weeks with a selected athlete. scheduled_weeks includes zero fills.",
                         complete_graded="Completely filled and every selected leg decided. fully_qualified_lists also allows statistical DNP or push.",
                         paired="Challenger minus Website. Duplicated on both arm rows for filtering. Primary 98.75% paired cluster bootstrap; secondary descriptive unadjusted 95% normal cluster intervals. Zero observed variation does not validate predictability.")))
    csv_gzip(public/"policy-weekly.csv.gz",(*KEYS,*COUNTS,*MEASURES),weekly)
    write(public/"policy-primary.json",dict(id="s80-balanced-unattested-side-sensitivity-v1" if sensitivity else "s80-historical-balanced-selection-v1",
        registration_revision="1750796218139c1a9cda370761015d7bcd484a15" if sensitivity else "7404ac7f68ac6a82718af51ab7e0c43571ceb0d2",
        freeze=receipt,grade_edition_sha256=LOCKS["grades"][1],primary=primary,source_access=(("Retrospective statistical-only; includes DK terms lacking evidence of both offered sides. " if sensitivity else "Restricts to terms with both source multiplier fields present. ") + "Historical issue and quote pregame clocks were not independently witnessed."),
        uncertainty="20000 replicates per axis seed 8001, selected-game union and all scheduled weeks. Four-endpoint 98.75% and optional six-endpoint 99.1667% two-sided percentile limits. Absolute contrast = challenger minus Website confirmed wins per six requested slots. Bounds cancel shared unknown selections. All four results retrospective."))


def probabilities(public,evidence,out):
    receipt,grades,ids=verified_inputs(evidence,out)
    sensitivity=receipt.get("statistical_sensitivity",False)
    _,values=load(evidence,statistical_sensitivity=sensitivity)
    records=[]
    for m in (*(COMPARISONS[:4] if sensitivity else COMPARISONS),"neutral-050"):
        for cat in CATEGORIES:
            cases=[i for i,r in ids.items() if cat in ("all",r["category"])]
            forecasts={i:(Fraction(1,2) if m=="neutral-050" else values[m][i].probability)
                       for i in cases if m=="neutral-050" or i in values[m]}
            forecasts={i:p for i,p in forecasts.items() if p is not None}
            terms=[(i,p,int(grades[i]["statistical_side"]=="over")) for i,p in forecasts.items()
                   if grades[i]["statistical_side"] in ("over","under")]
            brier=[(float(p)-y)**2 for _,p,y in terms]
            actual=[float(p if y else 1-p) for _,p,y in terms]
            zeros=actual.count(0.)
            bins=[]
            for lo,hi in ((.5,.6),(.6,.7),(.7,.8),(.8,.9),(.9,1.0000000001)):
                sub=[(float(max(p,1-p)),(p>Fraction(1,2))==bool(y)) for _,p,y in terms if p!=Fraction(1,2) and lo<=max(p,1-p)<hi]
                bins.append([round(lo,2),min(1.,hi),len(sub),distribution([x for x,y in sub]),sum(y for x,y in sub)])
            records.append(dict(method=m,category=cat,eligible=len(cases),issued=len(forecasts),decided=len(terms),
                unknown=sum(grades[i]["statistical_side"]=="unknown" for i in forecasts),
                dnp=sum(grades[i]["statistical_side"]=="dnp" for i in forecasts),
                brier=distribution(brier),neutral_brier=.25 if terms else None,zero_mass_outcomes=zeros,
                log_loss=None if zeros else distribution([-math.log(x) for x in actual]),
                log_loss_state="positive infinity" if zeros else "finite" if terms else "unavailable",
                predicted_over=distribution([float(p) for _,p,_ in terms]),observed_over=distribution([y for _,_,y in terms]),
                games=len({ids[i]["game"] for i,p,y in terms}),players=len({ids[i]["athlete"] for i,p,y in terms}),
                weeks=len({ids[i]["week"] for i,p,y in terms}),reliability=bins))
    write(public/"policy-probability.json",dict(rows=records,definition="Once per source-qualified decisive binary offer, log natural, binary Brier for Over. Neutral tie abstains from directional confidence bins; bins report lower/upper/decisions/mean selected confidence/hits. Probability action and venue settlement remain unqualified."))


if __name__=="__main__":
    p=argparse.ArgumentParser(__doc__)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--public",type=Path,default=ROOT/"reports/section80")
    a=p.parse_args()
    summaries(a.public,a.evidence,a.out)
    probabilities(a.public,a.evidence,a.out)
