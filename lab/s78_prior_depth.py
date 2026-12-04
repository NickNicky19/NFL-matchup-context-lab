"""Controlled one-, two- and three-season comparisons on the same original cases."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np

from .s78_prior import FORECASTS, FRAME_LINE, GRADES
from .s78_prior_scores import common, finite_mean, intervals
from .s78_prior_sources import ROOT, digest, dump, read_rows

PROTOCOL=ROOT/"reports/section78/carryover-depth-registration.json"
PROTOCOL_SHA="4f7d6543cb78089d4fe8232cb5fda6087901abcbcfcd775e0c6a9f6b0fae82ff"


def contrasts():
    for family in ("pooled","decay","shrink4"):
        for extra, base in ((2,1),(3,2),(3,1)):
            yield f"{family}_{extra}",f"{family}_{base}"
    for k in (1,2,3):
        for x,y in (("decay","pooled"),("shrink4","pooled"),("shrink4","decay")):
            yield f"{x}_{k}",f"{y}_{k}"


def run(out, public):
    if digest(PROTOCOL)!=PROTOCOL_SHA:
        raise ValueError("Unbound additional comparisons")
    protocol=json.loads(PROTOCOL.read_text())
    if digest(out/FORECASTS)!=protocol["forecast_sha256"] or digest(out/GRADES)!=protocol["grade_sha256"]:
        raise ValueError("Frozen input differs")
    labels={l["id"]:l["actual"] for l in read_rows(out/GRADES)}
    groups=defaultdict(list)
    models=sorted({m for pair in contrasts() for m in pair})
    for r in read_rows(out/FORECASTS):
        groups[r["frame"],r["season"],r["category"]].append((
            r["game"],r["player"] or "",r["week"],r["line"],labels.pop(r["id"]),
            [r["predictions"].get(m,[None,None,None])[:2] for m in models]))
    if labels:
        raise ValueError("Unmatched grade IDs")
    rows=[]
    for (frame,y,cat), records in sorted(groups.items()):
        g,p,w,line,actual,pred=zip(*records,strict=True)
        gs=np.asarray(g);players=np.asarray(p);weeks=np.asarray(w)
        cut=np.asarray(line);a=np.asarray(actual,dtype=float);data=np.asarray(pred,dtype=float)
        for c,b in contrasts():
            v=data[:,models.index(c),:];z=data[:,models.index(b),:]
            available=np.isfinite(v[:,0]) & np.isfinite(z[:,0])
            if c.endswith("_3") and b.endswith("_1"):
                middle=data[:,models.index(c.replace("_3","_2")),0]
                if not np.all(np.isfinite(middle[available])):
                    raise ValueError("Three-way prior-depth intersection differs")
            for metric in ("mae","binary_brier","direction_accuracy"):
                mask, ca, ba=common(metric,a,cut,v[:,1],v[:,0],z[:,1],z[:,0])
                d=ca-ba
                primary=(frame==FRAME_LINE and metric=="binary_brier" and
                         c.endswith("_3") and b.endswith("_1"))
                row=dict(frame=frame,season=y,category=cat,method=c,baseline=b,metric=metric,
                         eligible=len(a),known_outcomes=int(np.isfinite(a).sum()),
                         both_forecasts=int(available.sum()),matched=len(d),
                         players=len(set(players[mask])),games=len(set(gs[mask])),weeks=len(set(weeks[mask])),
                         evaluation_weeks=sorted(map(int,set(weeks[mask]))),method_value=finite_mean(ca),
                         baseline_value=finite_mean(ba),difference=finite_mean(d),
                         game_interval=intervals(d,gs[mask]),week_interval=intervals(d,weeks[mask]),
                         adjusted_game=None,adjusted_week=None)
                if primary:
                    row["adjusted_game"]=intervals(d,gs[mask],True)
                    row["adjusted_week"]=intervals(d,weeks[mask],True)
                rows.append(row)
    result=dict(schema="s78-carryover-depth/1",registration_sha256=PROTOCOL_SHA,
                registration_commit="5b32b35094e2d2fe9935418edc15e6a7ad935f95",
                controls="Identical target cases for each contrast. Unadjusted exploratory game/week cluster normal intervals; separate 30-family paired percentile bounds for three versus one Brier tests.",
                pairs=rows)
    dump(public/"carryover-depth-results.json",result)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--public",type=Path,required=True)
    args=p.parse_args()
    print(len(run(args.out,args.public)["pairs"]))
