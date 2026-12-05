"""Execute the frozen Section 81 saved-law comparison and publish only aggregates."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
from .s77_windows import H1_SHA, digest, encode, gz_records, put
from .s81_saved import (CAPS,CATEGORIES,C_METHODS,LAWS,METHODS,POINTS,PRIMARY,PROTOCOL,REC_ONLY,REF,REG,SIDES,WEEKS,
                        bind,context,freeze_order,locked,methods_for,model_value,write_frozen)
from .s81_saved_scores import brier_pair,label,list_summary,numerical,probability,selection_pair

FRAMES=("strict","broad")
POLICIES=("common-supported","full-fallback","direct-supported","prior-supported")
SCOPES=("ranking-only","complete-policy")


def group_variation(rows,values):
    result=[]
    for method in C_METHODS+(REF,):
        if method not in values:
            continue
        groups=defaultdict(list)
        for r in rows:
            i=r["case_id"]
            if i in values[method] and r["literal"] is not None:
                groups[(r["revision"],r["category"],r["position"],r["literal"],r["line"])].append((r["athlete"],values[method][i].probability))
        matched=[g for g in groups.values() if len({a for a,p in g})>=2]
        differences=[float(max(p for a,p in g)-min(p for a,p in g)) for g in matched]
        result.append(dict(method=method,same_point_threshold_position_revision_groups=len(matched),
                           groups_with_different_probabilities=sum(d>0 for d in differences),
                           maximum_probability_difference=max(differences,default=None)))
    return result


def freeze(rows,values,private):
    selections={}
    contexts={}
    for f in FRAMES:
        for policy in POLICIES:
            board=context(rows,values,f,policy)
            methods=methods_for(policy)
            vals,origins={},{}
            for m in methods:
                vals[m]={};origins[m]={}
                for r in board:
                    v,o=model_value(r,m,values,policy)
                    if v is not None:
                        vals[m][r["case_id"]]=v;origins[m][r["case_id"]]=o
                for scope in SCOPES:
                    for w in WEEKS:
                        items=[r for r in board if r["week"]==w and (m not in REC_ONLY or r["category"]=="rec")]
                        ordered,_=freeze_order(items,m,vals[m],values["website"],scope)
                        for (cat,side),order in ordered.items():
                            selections[f,policy,m,scope,cat,side,w]=order
            contexts[f,policy]=(board,vals,origins)
    put(private/"saved-orders.ndjson.gz",(
        dict(frame=f,policy=p,method=m,comparison=s,category=c,side=side,week=w,members=v)
        for (f,p,m,s,c,side,w),v in sorted(selections.items())),immutable=True)
    return contexts,selections


def calculate(evidence,public,private):
    rows,values,source=bind(evidence)
    private.mkdir(parents=True,exist_ok=True);public.mkdir(parents=True,exist_ok=True)
    write_frozen(private,rows,values)
    contexts,orders=freeze(rows,values,private)
    lookup={r["case_id"]:r for r in rows}
    grades={};actuals={}
    for g in gz_records(locked(evidence,"grades")):
        i=g["case_id"]
        if i in lookup:
            if i in grades: raise ValueError("Duplicate grade")
            grades[i]=label(g,lookup[i]);actuals[i]=g["actual"]
    if grades.keys()!=lookup.keys():raise ValueError("Missing original grade record")
    put(private/"saved-labels.ndjson.gz",(
        dict(case_id=i,state=grades[i],actual=actuals[i]) for i in sorted(grades)),immutable=True)
    result=dict(schema="s81-saved-methods/1",source=source,protocols=PROTOCOL,
                source_grade_sha256=digest(locked(evidence,"grades")),C_source_sha256=H1_SHA,
                historical_weeks=WEEKS,forecast_clock="Retained source-revision-matched H1 reconstructions. Original C pregame persistence unverified.",
                probability=[],reliability=[],selection=[],paired=[],numerical=[],variation=[],population=[])
    for (f,p),(board,vals,origins) in contexts.items():
        methods=methods_for(p)
        common=dict(frame=f,policy=p)
        result["population"].append(dict(**common,eligible=len(board),states=dict(Counter(grades[r["case_id"]] for r in board)),
            distinct_athletes=len({r["athlete"] for r in board}),distinct_games=len({r["game"] for r in board}),
            weeks=sorted({r["week"] for r in board}),categories=dict(Counter(r["category"] for r in board))))
        result["variation"].extend(dict(**common,**v) for v in group_variation(board,vals))
        for cat in CATEGORIES:
            subset=[r for r in board if cat=="all" or r["category"]==cat]
            if p.endswith("supported") and p!="common-supported" and cat not in ("all","rec"):
                continue
            for m in methods:
                if m in REC_ONLY and cat not in ("rec","all"):continue
                methodrows=[r for r in subset if r["category"]=="rec"] if m in REC_ONLY else subset
                if m in POINTS and cat!="all":
                    result["numerical"].append(dict(**common,category=cat,method=m,**numerical(methodrows,vals[m],grades,actuals)))
                if m in LAWS:
                    scores,bins=probability(methodrows,m,vals[m],origins[m],grades)
                    result["probability"].append(dict(**common,category=cat,**scores))
                    result["reliability"].extend(dict(**common,category=cat,method=m,**r) for r in bins)
                def weekly(method,scope,side):
                    return [orders.get((f,p,method,scope,cat,side,w),[]) for w in WEEKS]
                def unique_preferred(method,r):
                    from .s80_policy import own
                    i=r["case_id"]
                    return own(method,vals[method][i],r) if i in vals[method] else None
                preferred=Counter(unique_preferred(m,r) for r in methodrows)
                native=sum(origins[m].get(r["case_id"])==m for r in methodrows)
                available=sum(r["case_id"] in vals[m] for r in methodrows)
                for scope in SCOPES:
                    for side in SIDES:
                        members=weekly(m,scope,side)
                        for cap in CAPS:
                            r=list_summary(members,cap,grades,lookup)
                            result["selection"].append(dict(**common,category=cat,method=m,comparison=scope,
                                side=side,capacity=cap,eligible=len(methodrows),available=available,native_available=native,
                                fallback=available-native,unsupported=len(methodrows)-available,
                                preferred_over=preferred["over"],preferred_under=preferred["under"],
                                abstentions=preferred[None],**r))
                        # Avoid comparing receipt-only source methods to an all-category reference.
                        if cat!="all" or side=="mixed" or m=="website":continue
                        if p=="full-fallback" and m in REC_ONLY:continue
                        for ref in ("website","raw-provider"):
                            if ref==m:continue
                            multiple=10 if p=="common-supported" and m==PRIMARY and ref=="website" else 1
                            delta=selection_pair(members,weekly(ref,scope,side),grades,lookup,multiple)
                            result["paired"].append(dict(**common,category=cat,comparison=scope,side=side,
                                capacity=6,method=m,reference=ref,**delta))
                if m in LAWS and cat=="all":
                    for ref in (REF,"neutral","earlier-prevalence"):
                        if ref==m:continue
                        multiple=10 if p=="common-supported" and m==PRIMARY and ref==REF else 1
                        result["paired"].append(dict(**common,category=cat,side="binary-over",
                            **brier_pair(methodrows,m,ref,vals,grades,multiple)))
    result["private_hashes"]={p.name:digest(p) for p in sorted(private.glob("saved-*.ndjson.gz"))}
    # Tabular packing leaves all keys intact and reduces the size of public, filterable data.
    for name in ("probability","selection","numerical","reliability","variation","paired"):
        items=result[name]
        cols=sorted({k for row in items for k in row})
        result[name]={"columns":cols,"rows":[[r.get(k) for k in cols] for r in items]}
    target=public/"saved-results.json"
    target.write_bytes(encode(result))
    return target


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("evidence","public","private"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    path=calculate(args.evidence,args.public,args.private)
    print(path,digest(path))
