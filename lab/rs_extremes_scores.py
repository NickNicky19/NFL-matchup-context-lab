"""Proper scores for nonqualification, signed conditional yards, and joint yard thresholds."""
from collections import Counter, defaultdict
import math
from random import Random
from statistics import fmean

from . import rs_extremes as m

PAIRINGS = (("opportunity","player_league"), ("opponent","opportunity"),
            ("provider_opportunity","opportunity"), ("player_league","player"), ("player_league","league"))


def binary(p, realized):
    if not -1e-12 <= p <= 1 + 1e-12:
        raise ValueError("Probability outside unit interval")
    p = min(1., max(0., p))
    return (p-realized)**2


def logloss(mass):
    return -math.log(mass) if mass > 0 else None


def losses(r, name):
    pred = r["forecasts"][name]
    y = r["actual"]
    positive = y != m.NO_QUAL
    atoms = pred["yards"]
    p = pred["qualification"]
    out = dict(qualification_brier=binary(p,positive),
               qualification_log_loss=logloss(p if positive else pred["nonqualification"]))
    for threshold,prob in zip(m.THRESHOLDS,pred["joint_thresholds"]):
        hit = positive and y>=threshold
        alternative = pred["nonqualification"] + math.fsum(w for v,w in atoms if v<threshold)
        out[f"joint_ge_{threshold}_brier"] = binary(prob,hit)
        out[f"joint_ge_{threshold}_log_loss"] = logloss(prob if hit else alternative)
    if positive and p>0:
        err = pred["conditional_point"]-y
        sum_mass = sum_yards = pairwise = absolute = 0.
        for v,w in atoms:
            w = w / p
            pairwise += w*(v*sum_mass-sum_yards)
            absolute += w*abs(v-y)
            sum_yards += v*w
            sum_mass += w
        out.update(conditional_mae=abs(err), conditional_squared_error=err**2,
                   conditional_bias=err, conditional_crps=absolute-pairwise)
    return out


def means(rows):
    metrics = defaultdict(list)
    for r in rows:
        for k,v in r.items():
            metrics[k].append(v)
    answer={}
    for k,v in metrics.items():
        n_inf = sum(x is None for x in v)
        if n_inf:
            answer[k] = None
            answer[k+"_infinite_cases"] = n_inf
        else:
            value = fmean(v)
            if k=="conditional_squared_error":
                answer["conditional_rmse"]=math.sqrt(value)
            else:
                answer[k]=value
    return answer


def interval(cases,values,draws=4000,family=4):
    games=defaultdict(list)
    for r,x in zip(cases,values,strict=True):
        games[r["event"]].append(x)
    blocks=[(sum(games[g]),len(games[g])) for g in sorted(games)]
    count=len(blocks)
    if count<2 or not draws:
        return None,None
    rng=Random(20261204)
    samples=[]
    for _ in range(draws):
        s=n=0
        for a,b in rng.choices(blocks,k=count):
            s+=a
            n+=b
        samples.append(s/n)
    samples.sort()
    def limits(alpha):
        return [samples[math.floor((draws-1)*alpha/2)],samples[math.ceil((draws-1)*(1-alpha/2))]]
    return limits(.05),limits(.05/family)


def count(ids, cases):
    return len({r[ids] for r in cases})


def frame(rows):
    known=[r for r in rows if r["outcome_known"]]
    return dict(eligible=len(rows),games=count("event",rows),players=count("player",rows),weeks=count("week",rows),
                positive_offensive_appearance=sum(r["offensive_appearance"] for r in rows),
                known=len(known),unknown=len(rows)-len(known),no_qualification=sum(r["actual"]==m.NO_QUAL for r in known),
                qualified_signed_yards=sum(r["actual"]!=m.NO_QUAL for r in known),
                verified_counts_zero=sum(r["actual_count"]==0 for r in known),
                zero_yard_qualified=sum(r["actual"]==0 for r in known))


def evaluate(rows, draws=4000):
    arms,paired,primary,calibration=[],[],[],[]
    counts=[]
    all_groups=defaultdict(list)
    scores={}
    for i,r in enumerate(rows):
        if r["outcome_known"]:
            scores[i]={a:losses(r,a) for a in r["forecasts"]}
        groups=[(r["season"],r["target"],r["role"])]
        if r["target"]==m.LONG:
            groups.append((r["season"],r["target"],"ALL"))
        for key in groups:
            all_groups[key].append((i,r))
    for (season,target,role), indexed in sorted(all_groups.items()):
        base=dict(season=season,target=target,role=role)
        group=[r for _,r in indexed]
        counts.append(base|frame(group))
        for arm in m.ARMS:
            available=[(i,r) for i,r in indexed if arm in r["forecasts"]]
            matched=[(i,r) for i,r in available if r["outcome_known"]]
            observed=[scores[i][arm] for i,_ in matched]
            positives=sum("conditional_crps" in x for x in observed)
            arms.append(base|dict(model=arm,eligible=len(group),available=len(available),
                                  abstained=len(group)-len(available),outcome_known=sum(r["outcome_known"] for r in group),
                                  scored=len(matched),conditional_yards_scored=positives,
                                  games=count("event",[r for _,r in matched]),players=count("player",[r for _,r in matched]),
                                  weeks=count("week",[r for _,r in matched]),scores=means(observed)))
            for outcome,metric in (("qualification","qualification"),("joint_ge_20","joint_thresholds")):
                bins=[[] for _ in range(6)]
                for i,r in available:
                    f=r["forecasts"][arm]
                    p=f[metric] if metric=="qualification" else f[metric][1]
                    idx=sum(p>=b for b in (.5,.6,.7,.8,.9))
                    y=r["actual"]
                    actual=int(y!=m.NO_QUAL and (metric=="qualification" or y>=20)) if r["outcome_known"] else None
                    bins[idx].append((p,actual,r["event"],r["week"]))
                for name,vals in zip(("<0.50","0.50-0.60","0.60-0.70","0.70-0.80","0.80-0.90","0.90-1.00"),bins):
                    known=[v for v in vals if v[1] is not None]
                    expected=fmean(v[0] for v in known) if known else None
                    actual=fmean(v[1] for v in known) if known else None
                    calibration.append(base|dict(model=arm,outcome=outcome,bin=name,available=len(vals),scored=len(known),
                              observed=actual,forecast=expected,calibration_gap=(actual-expected if known else None),
                              games=len({v[2] for v in known}),weeks=len({v[3] for v in known})))
        for candidate,baseline in PAIRINGS:
            matched=[(i,r) for i,r in indexed if i in scores and {candidate,baseline}<=r["forecasts"].keys()]
            row=base|dict(candidate=candidate,baseline=baseline,matched=len(matched),
                          games=count("event",[r for _,r in matched]),weeks=count("week",[r for _,r in matched]),
                          players=count("player",[r for _,r in matched]),differences={})
            for metric in ("qualification_brier","joint_ge_10_brier","joint_ge_20_brier","joint_ge_30_brier","conditional_mae","conditional_crps"):
                valid=[(i,r) for i,r in matched if metric in scores[i][candidate] and metric in scores[i][baseline]]
                x=[scores[i][candidate][metric] for i,r in valid];y=[scores[i][baseline][metric] for i,r in valid]
                deltas=[a-b for a,b in zip(x,y)]
                d=dict(n=len(deltas),candidate=fmean(x) if x else None,baseline=fmean(y) if y else None,
                       delta=fmean(deltas) if deltas else None)
                if (candidate=="opponent" and metric=="joint_ge_20_brier" and
                    (target==m.FIRST and role=="RB" or target==m.LONG and role=="ALL")):
                    lo,wide=interval([r for i,r in valid],deltas,draws)
                    primary.append({k:v for k,v in row.items() if k!="differences"}|d|dict(metric=metric,game_ci95=lo,game_ci9875=wide))
                if candidate == "provider_opportunity" and metric == "joint_ge_20_brier" and season == 2026:
                    d["paired_game_ci95"], _ = interval([r for i,r in valid], deltas, draws)
                row["differences"][metric]=d
            paired.append(row)
    return dict(schema="sequence-hurdle-outcomes/1",scope="Exposed retrospective rolling-origin NFL statistical outcomes; no fitting, exact bookmaker settlement, production admission, or prospective performance claim.",population=counts,arms=arms,paired=paired,primary=primary,calibration=calibration)
