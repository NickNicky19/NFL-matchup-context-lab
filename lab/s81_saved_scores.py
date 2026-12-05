"""Proper scores and paired statistical first-six estimands with cluster uncertainty."""
from collections import Counter,defaultdict
import math
import numpy as np
from .s79_residual_scores import binary_auc
from .s81_saved import WEEKS, PRIMARY, REF


def label(g,r):
    raw=g["statistical_side"]
    actual=g["actual"]
    if actual is not None:
        side="over" if actual>r["line"] else "under" if actual<r["line"] else "push"
        if side!=raw:
            raise ValueError("Saved exact term and grade mismatch")
        if g["offensive_appearance"] is not True or g["source_state"]!="qualified offensive appearance":
            return "unconfirmed"
    elif raw not in ("unknown","dnp"):
        raise ValueError("Missing numerical grade acquired direction")
    return raw


def verdict(state,side):
    return ("wins" if state==side else "losses") if state in ("over","under") else state


def scope_count(rows):
    return dict(athletes=len({r["athlete"] for r in rows}),games=len({r["game"] for r in rows}),
                weeks=sorted({r["week"] for r in rows}))


def mean(x):
    return float(np.mean(x)) if len(x) else None


def probability(rows,method,values,origins,grades):
    selected=[r for r in rows if r["case_id"] in values]
    known=[r for r in selected if grades[r["case_id"]] in ("over","under")]
    p=np.array([float(values[r["case_id"]].probability) for r in known])
    y=np.array([int(grades[r["case_id"]]=="over") for r in known])
    mass=np.where(y==1,p,1-p)
    infinite=int(np.sum(mass==0))
    states=Counter(grades[r["case_id"]] for r in selected)
    metadata=scope_count(known)
    bins=[]
    for j in range(10):
        match=np.flatnonzero(np.minimum(9,np.floor(10*p))==j)
        if len(match):
            bins.append(dict(bin=j,graded=len(match),games=len({known[i]["game"] for i in match}),
                             predicted_over=mean(p[match]),actual_over=mean(y[match])))
    brier=mean((p-y)**2)
    result=dict(method=method,eligible=len(rows),issued=len(selected),graded=len(known),
                native=sum(origins[r["case_id"]]==method for r in selected),
                fallback=sum(origins[r["case_id"]]!=method for r in selected),
                fallback_by_source=dict(Counter(origins[r["case_id"]] for r in selected if origins[r["case_id"]]!=method)),
                abstentions=len(rows)-len(selected),direction_ties=int(np.sum(p==.5)),
                graded_unique_athlete_games=len({(r["athlete"],r["game"]) for r in known}),
                states=dict(states),brier=brier,multiclass_sum_brier=2*brier if brier is not None else None,
                log_loss=mean(-np.log(mass)) if not infinite else None,
                log_loss_state="infinite" if infinite else "finite" if len(known) else "unavailable",
                zero_mass=infinite,auc=binary_auc(p,y) if len(p) else None,bias=mean(p-y),
                mean_over=mean(p),observed_over=mean(y),**metadata)
    return result,bins


def numerical(rows,values,grades,actuals):
    known=[r for r in rows if r["case_id"] in values and grades[r["case_id"]] in ("over","under","push")]
    err=[float(values[r["case_id"]].point)-actuals[r["case_id"]] for r in known]
    return dict(eligible=len(rows),available=sum(r["case_id"] in values for r in rows),
                graded=len(known),mae=mean(np.abs(err)),rmse=math.sqrt(mean(np.square(err))) if err else None,
                bias=mean(err),**scope_count(known))


def list_summary(orders,cap,grades,lookup):
    total=Counter();selected=[]
    for members in orders:
        group=members[:cap]
        tally=Counter(verdict(grades[i],s) for i,s in group)
        total.update(tally)
        total["filled"]+=len(group)
        total["all_hit"]+=tally["wins"]==cap
        total["all_hit_upper"]+=len(group)==cap and tally["wins"]+tally["unknown"]+tally["unconfirmed"]==cap
        total["complete_decided"]+=tally["wins"]+tally["losses"]==cap
        total["complete_qualified"]+=len(group)==cap and not (tally["unknown"]+tally["unconfirmed"])
        selected.extend(lookup[i] for i,s in group)
    requested=len(orders)*cap
    decided=total["wins"]+total["losses"]
    return dict(**{k:total[k] for k in ("wins","losses","dnp","push","unknown","unconfirmed","filled",
                                        "all_hit","all_hit_upper","complete_decided","complete_qualified")},
                requested=requested,unfilled=requested-total["filled"],decided=decided,
                decided_accuracy=total["wins"]/decided if decided else None,
                correct_per_slot=total["wins"]/requested,possible_per_slot=(total["wins"]+total["unknown"]+total["unconfirmed"])/requested,
                forecast_coverage=total["filled"]/requested,outcome_coverage=decided/total["filled"] if total["filled"] else None,
                **scope_count(selected))


def cluster_ci(values,normalization,*,multiple):
    """For Brier, resample numerator and matched denominator; for selections preserve requested slots."""
    if not values:
        return None
    a=np.asarray(list(v for _,v in sorted(values.items())),dtype=float)
    rng=np.random.default_rng(8101)
    draws=[]
    for _ in range(40):
        ix=rng.integers(len(a),size=(500,len(a)))
        block=a[ix].sum(axis=1)
        denom=block[:,1] if normalization is None else normalization
        draws.append(block[:,0]/denom)
    return [float(x) for x in np.quantile(np.concatenate(draws),[.025/multiple,1-.025/multiple])]


def brier_pair(rows,method,ref,values,grades,multiple):
    d=[]
    for r in rows:
        i=r["case_id"]
        if i not in values[method] or i not in values[ref] or grades[i] not in ("over","under"):
            continue
        y=int(grades[i]=="over")
        loss=float((values[method][i].probability-y)**2-(values[ref][i].probability-y)**2)
        d.append((r,loss))
    blocks=[]
    for key in ("game","week"):
        grouped=defaultdict(lambda:[0.,0])
        for r,delta in d:
            b=grouped[r[key]];b[0]+=delta;b[1]+=1
        blocks.append(cluster_ci(grouped,None,multiple=multiple))
    return dict(type="binary-brier",method=method,reference=ref,graded=len(d),supported_pair=sum(
            r["case_id"] in values[method] and r["case_id"] in values[ref] for r in rows),
            delta=mean([x for _,x in d]),multiplicity=multiple,game_interval=blocks[0],week_interval=blocks[1],
            **scope_count([r for r,_ in d]))


def group_loss_bounds(a,b,grades):
    counts=defaultdict(Counter)
    for take,sign in ((a,1),(b,-1)):
        for i,s in take:
            counts[i][s]+=sign
    known=low=high=0
    for i,signed in counts.items():
        st=grades[i]
        if st in ("unknown","unconfirmed"):
            low+=min(0,signed["over"],signed["under"])
            high+=max(0,signed["over"],signed["under"])
        else:
            known+=signed[st]
    return known,known+low,known+high


def selection_pair(first,ref,grades,lookup,multiple):
    game,week=defaultdict(lambda:[0.,0]),{}
    lower=upper=net=shared=exclusive_a=exclusive_b=opposite=0
    union=set()
    for w,A,B in zip(WEEKS,first,ref,strict=True):
        a,b=set(map(tuple,A[:6])),set(map(tuple,B[:6]))
        if len(a)!=len(A[:6]) or len(b)!=len(B[:6]):
            raise ValueError("Repeated selection")
        d,l,h=group_loss_bounds(a,b,grades)
        for i,s in a|b:
            event=lookup[i]["game"];union.add(i)
            game[event][0]+=int(grades[i]==s)*(int((i,s) in a)-int((i,s) in b))
        lower+=l;upper+=h;net+=d;shared+=len(a&b);exclusive_a+=len(a-b);exclusive_b+=len(b-a)
        opposite+=sum((i,"under" if s=="over" else "over") in b for i,s in a)
        week[w]=[d,1]
    slots=6*len(first)
    if sum(x[0] for x in game.values())!=net:raise ValueError("Paired game totals changed")
    return dict(type="first-six",requested=slots,net_wins=net,net_unknown_bounds=[lower,upper],delta=net/slots,
                overlap=shared,challenger_only=exclusive_a,reference_only=exclusive_b,opposite_on_same_offer=opposite,
                qualified_game_blocks=len(game),week_blocks=len(week),multiplicity=multiple,
                game_interval=cluster_ci(game,slots,multiple=multiple),week_interval=cluster_ci(week,slots,multiple=multiple),
                **scope_count([lookup[i] for i in union]))
