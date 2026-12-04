"""Independent verification of Section 79 exact rank keys, supported pools and grades."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from .s79_qa import CAPACITIES, SCALES, Cohort, ordered, rational, require, rows

WEB = "saved-website-decimal"
NATIVE = "original-website-selection"


def candidates(c, path):
    predictions = defaultdict(dict)
    metrics = Counter()
    for r in rows(path):
        mid, i = r["method"], r["case_id"]
        o = c.offers[i]
        score = Fraction(*r["score"])
        require(i not in predictions[mid], "Duplicate candidate")
        side = r["side"]
        require(side in ("over","under","abstain"), "Invalid issued direction")
        if mid == NATIVE:
            require((side,score) == (o["website_side"],-o["website_rank"]), "Original ordinal changed")
        elif mid.endswith(("-decimal","-unscaled","-proportional")):
            raw_method, suffix = mid.rsplit("-",1)
            point = c.saved[raw_method][i][0]
            gap = rational(point) - rational(o["line"])
            denominator = rational(SCALES[o["category"]]) if suffix == "decimal" else abs(rational(o["line"])) if suffix == "proportional" else 1
            require(score == abs(gap)/denominator and side == ("over" if gap > 0 else "under" if gap < 0 else "abstain"), "Changed exact point rank expression")
        elif mid.startswith(("all-p","c08-p")):
            p = c.over(i,mid)
            require(score == max(p,1-p), "Changed probability score")
        elif r["p_over"] is not None:
            require(abs(float(score)-max(r["p_over"],1-r["p_over"])) < 1e-12, "Inconsistent chosen-side confidence")
        predictions[mid][i] = score, side
        metrics[mid] += 1
    for mid, cases in predictions.items():
        if mid.startswith("gate-"):
            require(all(v == predictions[WEB][i] for i,v in cases.items()), "Gated Website predictions altered")
    return predictions, dict(sorted(metrics.items()))


def verify(c, private, public):
    pred, sizes = candidates(c,private/"candidate-rows.ndjson.gz")
    old = {(r["mask"],r["week"],r["category"],r["side"]):r["members"] for r in rows(c.files["orders"])
           if r["method"] == "saved-website" and r["mask"] in ("own","common-all")}
    mask_ids = { "own":set(c.offers), "common-all":c.common,
                 "source-multipliers":{i for i in c.common if c.offers[i]["price_type"]=="Source multiplier"}}
    require(len(mask_ids["source-multipliers"]) == 3212, "Used redacted price as source-side evidence")
    for method, cases in pred.items():
        mask_ids["paired:"+method] = c.common.intersection(pred[WEB],cases)
    source = {}
    for r in rows(private/"orders.ndjson.gz"):
        key = r["method"],r["mask"],r["week"],r["category"],r["side"]
        require(key not in source, "Duplicate ranked list")
        source[key] = r["members"]
    by_method = defaultdict(set)
    for m,mask,_,_,_ in source:
        by_method[m].add(mask)
    for m, masks in by_method.items():
        if m == "saved-website-frozen":
            for (mask,w,cat,s), members in old.items():
                require(members == source[m,mask,w,cat,s], "Changed frozen source selection")
            continue
        for mask in masks:
            pools = defaultdict(list)
            for i in mask_ids[mask] & pred[m].keys():
                score, s = pred[m][i]
                if s == "abstain":
                    continue
                o=c.offers[i]
                for side in (s,"mixed"):
                    if m==NATIVE and side=="mixed":
                        continue
                    for cat in ("all",o["category"]):
                        k = m,mask,o["week"],cat,side
                        if k in source:
                            pools[k].append((score,i,o["gsis"]))
            for k, values in pools.items():
                require(ordered(values) == source[k], "Incorrect order, tiebreak or athlete deduplication")
            require(all(not value or k in pools for k,value in source.items() if k[:2]==(m,mask)), "Unsupported nonempty list")
    weekly = pooled = 0
    tally = defaultdict(Counter)
    for r in rows(public/"selection-capacity.ndjson.gz"):
        week,cap = r["week"],r["capacity"]
        method, mask, cat, side = [r[k] for k in ("method","mask","category","side")]
        key = method,mask,cat,side,cap
        if week != 0:
            members = source[method,mask,week,cat,side][:cap]
            if method == NATIVE and cat == "all":
                members = [i for i in members if c.offers[i]["website_rank"] <= cap]
            if method == NATIVE:
                members = members[:12]
            marks = Counter()
            for i in members:
                actual = c.sides[i]
                s = pred[WEB if method=="saved-website-frozen" else method][i][1]
                name = "statistical_dnp" if actual=="dnp" else actual if actual in ("unknown","push") else "wins" if actual == s else "losses"
                marks[name] += 1
            marks.update(dict(unfilled=cap-len(members), selected=len(members), scheduled_slots=cap,
                              all_hit=int(marks["wins"]==cap), fully_graded=int(marks["wins"]+marks["losses"]==cap)))
            tally[key].update(marks)
            weekly += 1
        else:
            marks=tally[key]
            pooled += 1
        for k in ("wins","losses","statistical_dnp","unknown","push","unfilled","selected","all_hit","fully_graded","scheduled_slots"):
            require(marks[k]==r[k], "Incorrect capacity numerator or denominator")
    proof = {}
    randoms = json.loads((public/"selection-random.json").read_bytes())["rows"]
    for side in ("over","under"):
        total = Counter()
        for seed in range(256):
            per_week = defaultdict(list)
            for i in c.common & pred[WEB].keys():
                if pred[WEB][i][1] == side:
                    h = hashlib.sha256(f"s79-random-v1|{seed}|{i}".encode()).digest()
                    o=c.offers[i]
                    per_week[o["week"]].append((-int.from_bytes(h,"big"),i,o["gsis"]))
            for pool in per_week.values():
                ranked=ordered(pool)
                for k in (1,3,6,12,20):
                    total[k]+=sum(c.sides[i]==side for i in ranked[:k])
        for k in total:
            result, = [r for r in randoms if r["side"]==side and r["method"]=="within-website-direction" and r["capacity"]==k]
            require(result["mean_wins"] == total[k]/256, "Outcome-blind random control differs")
        proof[side] = {k:v/256 for k,v in sorted(total.items())}
    return dict(rank_keys=sum(sizes.values()),supported_by_arm=sizes,orders=len(source),weekly_capacity_grades=weekly,
                pooled_capacity_grades=pooled,verified_random_seeds=256,matched_random_mean_wins=proof,
                source_multiplier_common=len(mask_ids["source-multipliers"]), original_broad_orders=sum(1 for k in source if k[0]=="saved-website-frozen"),
                scope="All exact Section 79 selection-factorial list orders and statistical grades in the frozen frame. No retrospective quote clocks or venue settlement.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("archive","mixtures","private","public","out"):
        p.add_argument("--"+key,required=True,type=Path)
    a=p.parse_args()
    c=Cohort(a.archive,a.mixtures)
    result=verify(c,a.private,a.public)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+"\n")


if __name__=="__main__":
    main()
