"""Exact-integer sensitivity. Retain every original forecast and separately score a monotone alternative."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction as F
from pathlib import Path
from .s81a_recovered import CATS, MODELS, corpus, direction, ordered_lists, probabilities
from .s81a_recovered_score import coherence, list_panel, metrics, series
from .s77_windows import ROOT, digest, encode, gz_records, put

LOCK="c3a931a8cac6632136e3fccadcf51a53720d1e09a17b3bba1daa5be1af4ea916"
ORIGINAL={"predictions.ndjson.gz":"4508f7baa4375f6252a6ed26cf7f87a7dfc3016bff17a9e3e0afade06d0c469a",
          "orders.ndjson.gz":"9cd053cead86a43e2f04ab141e29864caec30d185cc4300b6f53c08725211711",
          "labels.ndjson.gz":"35e6bf3530a69983309a25f4a06ae3c17d87baab832eeefb1041dbbec75abb4e"}


def interpolate(left,right):
    if not 0<=right<=left<=1:raise ValueError("Half-line survival probabilities must be nonincreasing")
    return [1-left,left-right,right]


def corrected(r,pools):
    line=F(r["line"])
    if line.denominator!=1 or not r["laws"]:
        return dict(r)
    key=r["position"],r["category"]
    personal=[] if r["personal_fallback"] else pools[(r["athlete"],*key)]
    lo=probabilities(pools[key],personal,line-F(1,2))
    hi=probabilities(pools[key],personal,line+F(1,2))
    laws={m:[str(p) for p in interpolate(lo[m][0][2],hi[m][0][2])] for m in r["laws"]}
    return dict(r,laws=laws)


def run(census,private,public):
    if digest(ROOT/"reports/section81a/recovered-coherence-amendment.json")!=LOCK:raise ValueError("Changed sensitivity recipe")
    for name,h in ORIGINAL.items():
        if digest(private/name)!=h:raise ValueError("Changed original output "+name)
    pools,_=corpus(census)
    original=list(gz_records(private/"predictions.ndjson.gz"))
    before={r["case"]:r for r in original}
    after=[corrected(r,pools) for r in original]
    lookup={r["case"]:r for r in after}
    common=[r for r in after if r["frame"]=="weekly-standard"]
    frozen_side={r["case"]:direction([F(p) for p in before[r["case"]]["laws"][MODELS[0]]]) for r in common if MODELS[0] in r["laws"]}
    orders=ordered_lists(common,{r["week"] for r in common},frozen_side)
    orig_orders=list(gz_records(private/"orders.ndjson.gz"))
    keys=("week","category","comparison","side","method")
    keyed={tuple(z[k] for k in keys):list(map(tuple,z["members"])) for z in orig_orders}
    put(private/"amended-predictions.ndjson.gz",after,immutable=True)
    put(private/"amended-orders.ndjson.gz",orders,immutable=True)
    labels={g["case"]:g for g in gz_records(private/"labels.ndjson.gz")}
    audit=defaultdict(Counter)
    for r in after:
        other=before[r["case"]]
        for method,v in r["laws"].items():
            tally=audit[r["frame"],method]
            if r["points"][method]!=other["points"][method]:raise ValueError("Changed numerical point")
            if F(r["line"]).denominator==1:
                tally["integers"]+=1
                tally["changed_integer_laws"]+=v!=other["laws"][method]
                tally["zero_tie_mass_at_integer"]+=F(v[1])==0
                tally["zero_mass_actual_integer_ties"]+=F(v[1])==0 and labels[r["case"]]["state"]=="push"
            else:
                if v!=other["laws"][method]:raise ValueError("Changed registered noninteger law")
                tally["unchanged_nonintegers"]+=1
    order_state=defaultdict(Counter)
    for z in orders:
        old=keyed[tuple(z[k] for k in keys)]
        now=z["members"]
        c=order_state[z["category"],z["comparison"],z["side"],z["method"]]
        c["weekly_lists"]+=1;c["order_changed"]+=old!=now;c["membership_changed"]+=set(old)!=set(now)
        c["replacements"]+=len(set(now)-set(old));c["opposite_direction_members"]+=sum((i,"under" if s=="over" else "over") in old for i,s in now)
    out=dict(schema="s81a-integer-cdf-sensitivity/1",registration=LOCK,exposure="After original outcomes were examined. No new fit, admission or confirmatory endpoint.",
             original_private=ORIGINAL,amended_private={k:digest(private/k) for k in ("amended-predictions.ndjson.gz","amended-orders.ndjson.gz")},
             checks=[dict(frame=f,method=m,**c) for (f,m),c in sorted(audit.items())],
             original_coherence=coherence(original),amended_coherence=coherence(after),
             order_changes=[dict(category=k[0],comparison=k[1],side=k[2],method=k[3],**v) for k,v in sorted(order_state.items())],
             probability=[],selection=[])
    for key,rows in series(after):
        if key["side"] not in ("both","any observed"):continue
        for m in MODELS:
            oldscore,_,_=metrics([before[r["case"]] for r in rows],m,labels)
            newscore,_,_=metrics(rows,m,labels)
            fields=("eligible","issued","graded","binary_graded","brier_binary","brier_multiclass","log_loss","log_loss_state","zero_mass","auc")
            out["probability"].append(key|dict(method=m,original={k:oldscore[k] for k in fields},amended={k:newscore[k] for k in fields}))
    for cat in ("all",*CATS):
        for method in MODELS:
            for comparison in ("fixed-side","complete-policy"):
                for side in ("over","under","mixed"):
                    select=lambda seq:[z for z in seq if (z["category"],z["method"],z["comparison"],z["side"])==(cat,method,comparison,side)]
                    out["selection"].append(dict(category=cat,method=method,comparison=comparison,side=side,
                                                 original=list_panel(select(orig_orders),labels,before),amended=list_panel(select(orders),labels,lookup)))
    path=public/"recovered-coherence-sensitivity.json"
    path.write_bytes(encode(out))
    return path


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("census","private","public"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    path=run(a.census,a.private,a.public);print(path,digest(path))
