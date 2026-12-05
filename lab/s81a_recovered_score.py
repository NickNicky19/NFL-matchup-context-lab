"""Score immutable reconstructed decisions on exact archived terms with explicit grade contracts."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction as F
import math
import json
import numpy as np
from .s79_residual_scores import binary_auc
from .s81a_recovered import *
from .s81_saved_scores import group_loss_bounds


def numeric_mean(seq):
    return float(np.mean(seq)) if len(seq) else None


def scopes(rows):
    return dict(athletes=len({r["athlete"] for r in rows}),games=len({r["event"] for r in rows}),
                weeks=sorted({r["week"] for r in rows}),athlete_games=len({(r["athlete"],r["event"]) for r in rows}),
                statistical_events=len({(r["athlete"],r["event"],r["category"]) for r in rows}))


def grade(source,predictions,census):
    if digest(source)!=SLIM or digest(census)!=TRAIN:raise ValueError("Changed terms or independent historical ledger")
    terminal={}
    for r in read(source):
        k=(r["event"],r["athlete"],r["category"])
        value=(r["actual"],r["statistical_source"])
        if k in terminal and terminal[k]!=value:raise ValueError("Different grade at same athlete-game/stat")
        terminal[k]=value
    original={(r["event"],r["player"]):r for r in gz_records(census) if r["season"]==2026 and r["role"]!="Team"}
    labels={}
    for row in predictions:
        k=(row["event"],row["athlete"],row["category"])
        value,reason=terminal[k]
        if value is not None:
            actual=F(str(value))
            old=original.get((k[0],k[1]),{})
            check=old.get("full",{}).get(k[2])
            if check is None or F(str(check))!=actual:raise ValueError("Qualified terminal or positive-use source disagreement")
            line=F(row["line"])
            state="over" if actual>line else "under" if actual<line else "push"
            value=str(actual)
        else:state="unknown"
        labels[row["case"]]=dict(case=row["case"],state=state,actual=value,reason=reason)
    return labels


def metrics(rows,method,labels):
    graded=[];states=Counter()
    probability=[];loss=[];logs=[];binary=[];binary_y=[];binary_p=[];errors=[]
    probabilities=defaultdict(list)
    native=0;issued=0
    for r in rows:
        i=r["case"];state=labels[i]["state"]
        impossible_tie=F(r["line"]).denominator!=1
        if method=="neutral":
            law=[F(1,2),F(0),F(1,2)] if impossible_tie else None
        else:
            vals=r["laws"].get(method)
            law=[F(v) for v in vals] if vals else None
        if law is None: continue
        if sum(law)!=1 or any(p<0 or p>1 for p in law) or (impossible_tie and law[1]!=0):raise ValueError("Noncoherent class mass")
        issued+=1
        native+=method!="player-shrink8" or not r["personal_fallback"]
        states[state]+=1
        if state not in ("over","under","push"):continue
        graded.append(r);y={"over":2,"under":0,"push":1}[state]
        probability.append(float(law[2]))
        loss.append(float(sum((q-int(j==y))**2 for j,q in enumerate(law))))
        logs.append(-math.log(float(law[y])) if law[y] else math.inf)
        if impossible_tie:
            if y==1:raise ValueError("Half-point integer statistic cannot push")
            binary.append(float((law[2]-int(y==2))**2));binary_y.append(int(y==2));binary_p.append(float(law[2]))
        bucket=min(9,int(law[2]*10));probabilities[bucket].append((float(law[2]),int(y==2),r["event"]))
        if method in r["points"]:errors.append(float(F(r["points"][method])-F(labels[i]["actual"])))
    infinite=sum(math.isinf(v) for v in logs)
    known=len(graded);pred=numeric_mean(probability);obs=states["over"]/known if known else None
    score=dict(eligible=len(rows),issued=issued,graded=known,states=dict(states),fallback=issued-native,native=native,abstentions=len(rows)-issued,
               binary_graded=len(binary),brier_binary=numeric_mean(binary),brier_multiclass=numeric_mean(loss),log_loss=None if infinite else numeric_mean(logs),
               log_loss_state="infinite" if infinite else "finite" if logs else "unavailable",zero_mass=infinite,
               auc=binary_auc(np.asarray(binary_p),np.asarray(binary_y)) if binary else None,mean_more=pred,actual_more=obs,bias_more=pred-obs if known else None,**scopes(graded))
    numeric=dict(eligible=len(rows),issued=issued,graded=len(errors),mae=numeric_mean(np.abs(errors)),rmse=math.sqrt(numeric_mean(np.square(errors))) if errors else None,
                 bias=numeric_mean(errors),**scopes(graded))
    reliability=[dict(bin=k,graded=len(z),games=len({g for _,__,g in z}),predicted_more=numeric_mean([a for a,b,g in z]),
                      actual_more=numeric_mean([b for a,b,g in z])) for k,z in sorted(probabilities.items())]
    return score,numeric,reliability


def list_panel(orders,labels,lookup):
    states=Counter();members=[]
    for o in orders:
        seen=set();success=0;graded=0
        for i,side in o["members"]:
            r=lookup[i];athlete=r["athlete"]
            if athlete in seen:raise ValueError("Weekly list repeats same athlete")
            seen.add(athlete);members.append(r)
            state=labels[i]["state"]
            outcome="wins" if state==side else "losses" if state in ("under","over") else state
            states[outcome]+=1;success+=outcome=="wins";graded+=outcome in ("wins","losses","push","dnp")
        states["all_hit"]+=success==6;states["all_hit_upper"]+=success+sum(labels[i]["state"]=="unknown" for i,_ in o["members"])==6
        states["completely_graded"]+=graded==6
    decided=states["wins"]+states["losses"];requested=6*len(orders)
    return {k:states[k] for k in ("wins","losses","dnp","push","unknown","all_hit","all_hit_upper","completely_graded")}|dict(
          requested=requested,filled=len(members),unfilled=requested-len(members),decided=decided,correct_per_slot=states["wins"]/requested,
          possible_per_slot=(states["wins"]+states["unknown"])/requested,decided_accuracy=states["wins"]/decided if decided else None,
          slate_weeks=[o["week"] for o in orders],**scopes(members))


def interval(groups,slots=None):
    a=np.array([v for _,v in sorted(groups.items())],dtype=float)
    if len(a)<2:return None
    rng=np.random.default_rng(81051)
    draws=a[rng.integers(len(a),size=(10000,len(a)))].sum(axis=1)
    denom=draws[:,1] if slots is None else slots
    values=np.divide(draws[:,0],denom)
    return list(map(float,np.quantile(values,[.025/3,1-.025/3])))


def paired(rows,orders,labels,lookup):
    g=defaultdict(lambda:[0,0]);w=defaultdict(lambda:[0,0])
    eligible=[]
    for r in rows:
        i=r["case"];state=labels[i]["state"]
        if F(r["line"]).denominator==1 or state not in ("over","under") or len(r["laws"])<2:continue
        y=int(state=="over");p,q=[F(r["laws"][m][2]) for m in MODELS]
        diff=float((q-y)**2-(p-y)**2);eligible.append(r)
        for block,k in ((w,r["week"]),(g,r["event"])):
            block[k][0]+=diff;block[k][1]+=1
    count=len(eligible)
    out=[dict(primary="binary Over Brier",challenger=MODELS[1],reference=MODELS[0],matched=count,
              delta=sum(v[0] for v in g.values())/count if count else None,game_interval=interval(g),week_interval=interval(w),**scopes(eligible))]
    for side in ("over","under"):
        w={};g=defaultdict(lambda:[0,0]);overlap=0;ex_a=0;ex_b=0;union=set();low=0;high=0
        weeks=sorted({o["week"] for o in orders})
        for week in weeks:
            pair={o["method"]:set(map(tuple,o["members"])) for o in orders if o["week"]==week and o["side"]==side and o["comparison"]=="complete-policy" and o["category"]=="all"}
            a,b=pair[MODELS[1]],pair[MODELS[0]]
            d,l,h=group_loss_bounds(a,b,{i:labels[i]["state"] for i,_ in a|b})
            w[week]=[d,1];low+=l;high+=h;overlap+=len(a&b);ex_a+=len(a-b);ex_b+=len(b-a)
            for i,ss in a|b:
                union.add(i);g[lookup[i]["event"]][0]+=int(labels[i]["state"]==ss)*(int((i,ss) in a)-int((i,ss) in b))
        slots=6*len(weeks)
        out.append(dict(primary="complete first-six "+side,challenger=MODELS[1],reference=MODELS[0],requested=slots,overlap=overlap,challenger_only=ex_a,
                        reference_only=ex_b,delta=sum(v[0] for v in w.values())/slots,
                        game_interval=interval(g,slots),week_interval=interval(w,slots),unresolved_net_wins_bounds=[low,high],**scopes([lookup[i] for i in union])))
    return out


def coherence(rows):
    grouped=defaultdict(lambda:defaultdict(set))
    for r in rows:
        for m,v in r["laws"].items():grouped[r["frame"],r["athlete"],r["event"],r["category"],r["cutoff"],m][F(r["line"])].add(F(v[2]))
    out=defaultdict(Counter)
    for (f,_,__,c,___,m),lines in grouped.items():
        v=out[f,c,m];v["subjects"]+=1
        for a,b in zip(sorted(lines),sorted(lines)[1:]):
            v["distinct_adjacent_thresholds"]+=1;v["reversals"]+=int(max(lines[b])>min(lines[a]))
    return [dict(frame=f,category=c,method=m,**v) for (f,c,m),v in sorted(out.items())]


def series(predictions):
    for frame in FRAMES:
        subjects=[r for r in predictions if r["frame"]==frame]
        for variant in sorted({r["variant"] for r in subjects}):
            arm=[r for r in subjects if r["variant"]==variant]
            for cat in ("all",*CATS):
                c=[r for r in arm if cat=="all" or r["category"]==cat]
                for side in (("both",) if frame=="weekly-standard" else ("any observed","over","under")):
                    yield dict(frame=frame,variant=variant,category=cat,side=side),[r for r in c if side in ("both","any observed") or side in r["sides"]]


def score(src,census,private,public):
    public.mkdir(exist_ok=True,parents=True)
    predictions=list(gz_records(private/"predictions.ndjson.gz"));orders=list(gz_records(private/"orders.ndjson.gz"))
    lookup={r["case"]:r for r in predictions}
    if len(lookup)!=len(predictions):raise ValueError("Duplicate recovered term")
    labels=grade(src,predictions,census)
    put(private/"labels.ndjson.gz",[labels[k] for k in sorted(labels)],immutable=True)
    report=dict(schema="s81a-recovered-props/1",registration=PROTOCOL,sources=dict(terms=SLIM,history=TRAIN,inputs="Third-party historical archive, official positive-use credits; side and rule settlement unavailable."),
                coverage=json.loads((private/"clock-counts.json").read_bytes()),population=[],selection=[],probability=[],points=[],
                reliability=[],ordinary=[],coherence=coherence(predictions),private_digests={key:digest(private/key) for key in ("predictions.ndjson.gz","orders.ndjson.gz","labels.ndjson.gz")})
    for key,subset in series(predictions):
        report["population"].append(key|dict(eligible=len(subset),states=dict(Counter(labels[r["case"]]["state"] for r in subset)),**scopes(subset)))
        for m in (*MODELS,"neutral"):
            p,n,b=metrics(subset,m,labels)
            report["probability"].append(key|{"method":m}|p)
            report["reliability"].extend(key|{"method":m}|z for z in b)
            if m in MODELS:
                report["points"].append(key|{"method":m}|n)
                counts=Counter()
                for r in subset:
                    law=r["laws"].get(m)
                    d=direction([F(x) for x in law]) if law else None
                    if d is None or d not in r["sides"] or (key["side"] in ("over","under") and d!=key["side"]):
                        counts["abstentions"]+=1;continue
                    verdict=labels[r["case"]]["state"]
                    counts["wins" if verdict==d else "losses" if verdict in ("over","under") else verdict]+=1
                report["ordinary"].append(key|{"method":m,"eligible":len(subset)}|dict(counts))
    primary=[r for r in predictions if r["frame"]=="weekly-standard"]
    report["paired"]=paired(primary,orders,labels,lookup)
    for cat in ("all",*CATS):
        for comp in ("fixed-side","complete-policy"):
            for side in ("over","under","mixed"):
                for m in MODELS:
                    o=[o for o in orders if (o["category"],o["comparison"],o["side"],o["method"])==(cat,comp,side,m)]
                    for period,group in [("all",o)]+[(str(z["week"]),[z]) for z in o]:
                        report["selection"].append(dict(frame="weekly-standard",variant="standard",category=cat,comparison=comp,
                                                        side=side,method=m,period=period,**list_panel(group,labels,lookup)))
    report["source_comparison"]=dict(original_pregame_Lab_forecasts=0,matched_Website_provider=0,matched_C_original=0,
        observed_A_or_B_same_horizon=0,venue_settlements_inspected=0,
        contract="No contemporaneously witnessed forecast at the same PrizePicks terms and decision origin in the permitted original sources. W2–3 C Pinnacle and unmatched H2 boards remain separate; W5–12 Website/DraftKings/Sleeper/H1 cannot be substituted. Neither all-hit nor statistical directions represent settled entries.")
    path=public/"recovered-results.json";path.write_bytes(encode(report))
    return path


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for n in ("terms","census","private","public"):parser.add_argument("--"+n,type=Path,required=True)
    parser.add_argument("--stage",choices=("freeze","score","all"),default="all")
    a=parser.parse_args()
    if a.stage in ("freeze","all"):freeze(a.terms,a.census,a.private)
    if a.stage in ("score","all"):
        path=score(a.terms,a.census,a.private,a.public);print(path,digest(path))
