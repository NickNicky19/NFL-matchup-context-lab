"""Verify official participation corrections and rescore unchanged September cases and first-six lists."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction as F
import json
from pathlib import Path

from .s82_qa import grade,compare_public
from .s82_qa_sources import load,records,require,team


def run(prop,folder,public):
    def key(row):
        return row["event"],row["athlete"],row["category"]
    def unique(path,k):
        d={}
        for r in records(path):
            i=k(r)
            require(i not in d,"Duplicate edition identity")
            d[i]=r
        return d
    base=unique(prop/"outcomes.ndjson.gz",key)
    new=unique(prop/"outcomes-v2.ndjson.gz",key)
    require(base.keys()==new.keys(),"Missing or extra revised outcome")
    participation={(r["event"],r["athlete"]):r for r in load(prop/"participation-input.json.gz")["cases"]}
    counts=Counter()
    for i,r in new.items():
        old=base[i]
        if old==r:
            counts["unchanged_source_rows"]+=1
            continue
        require(old["state"]=="unknown" and old["actual"] is None,"Amendment replaced known")
        q=participation[i[:2]]
        require(q["terminal_event"]=="STATUS_FINAL" and all(q[k]==r[k] for k in ("position","team","opponent","espn_player")),
                "Amended participation identity or terminal state differs")
        if r["state"]=="dnp":
            member=q["terminal_roster_member"]
            require(member and member["did_not_play"] and not member["starter"] and not q["weekly_exist"]
                    and not q["source_plays"] and not any((q["pfr"] or {}).values()) and r["actual"] is None,
                    "DNP without clear terminal nonappearance")
        else:
            category=i[-1]
            require(r["state"]=="known" and q["pfr"]["offense_snaps"]>0 and
                    team(q["pfr_team"])==team(r["team"]) and q["role_receipt"]["strict_v3"]==q["position"],
                    "Missing offensive role or team")
            credits=0
            for _,event_team,play in q["source_plays"]:
                require(team(event_team)==team(q["team"]),"Credit team mismatch")
                credits+=play.get(category,0)
            require(credits==F(str(q["weekly"][category]))==F(str(r["actual"]))==q["role_receipt"]["official_credits"].get(category,0),
                    "Amended credit not confirmed independently")
        counts["new_source_"+r["state"]]+=1
    labels=unique(folder/"labels-v2.ndjson.gz",lambda x:x["case"])
    previous=unique(folder/"labels.ndjson.gz",lambda x:x["case"])
    require(previous.keys()==labels.keys(),"Changed grade population")
    scores=defaultdict(lambda:[F(0),0]); tally=Counter()
    for r in records(folder/"predictions.ndjson.gz"):
        label=labels[r["case"]]
        src=new[key(r)]
        state=src["state"]
        if src["actual"] is not None:
            actual=F(str(src["actual"]));expected=grade(actual,F(r["line"]),r["frame"]=="game-K30-milestone")
            require(F(label["actual"])==actual,"Revised actual differs")
        else:
            expected=state
            require(label["actual"] is None and state in ("dnp","unknown"),"Withheld value has a grade")
        require(label["state"]==expected,"Revised decision differs")
        counts["forecast_grade_"+expected]+=1
        prior=previous[r["case"]]["state"]
        if prior!=expected:
            require(prior=="unknown","Attempted to replace previously qualified grade")
            counts["revised_forecast_presentations"]+=1
        if r["book"]=="draftkings" and r["frame"]=="weekly-standard" and F(r["line"]).denominator!=1 and state=="known":
            for m,v in r["laws"].items():
                scores[m][0]+=(F(v[2])-int(expected=="over"))**2
                scores[m][1]+=1
    for o in records(folder/"orders.ndjson.gz"):
        if o["book"]=="draftkings" and o["mask"]=="full" and o["category"]=="all" and o["comparison"]=="complete-policy":
            k=o["side"],o["method"]
            tally[*k,"requested"]+=6
            for cid,direction in o["members"]:
                st=labels[cid]["state"]
                tag=("wins" if direction==st else "losses") if st in ("over","under") else ("pushes" if st=="push" else st)
                tally[*k,tag]+=1
    checks=dict(draftkings_weekly_noninteger_brier={m:dict(n=n,brier=float(t/n)) for m,(t,n) in sorted(scores.items())},
                draftkings_complete_policy={"/".join(k):v for k,v in sorted(tally.items())})
    compare_public(checks,public)
    return {"schema":"section82-amended-grade-reference/1","counts":dict(sorted(counts.items())),**checks}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("prop","evaluation","public","output"):
        p.add_argument(n,type=Path)
    a=p.parse_args()
    a.output.write_text(json.dumps(run(a.prop,a.evaluation,a.public),sort_keys=True,indent=2)+"\n")
