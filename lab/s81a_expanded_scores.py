"""Paired retrospective references for quarterback rushing maxima and named punts."""
from collections import Counter, defaultdict
from math import sqrt
import numpy as np


def interval(rows,key):
    by=defaultdict(list)
    for r,x,y,_ in rows:by[r[key]].append(abs(x)-abs(y))
    blocks=np.array([[sum(v),len(v)] for _,v in sorted(by.items())]);n=len(blocks)
    if n<2:return None
    rng=np.random.default_rng(8105)
    diffs=[]
    for _ in range(20):
        sample=blocks[rng.integers(n,size=(500,n))].sum(axis=1)
        diffs.extend(sample[:,0]/sample[:,1])
    return np.quantile(diffs,[.00625,.99375]).tolist()


def metrics(err):
    return dict(mae=sum(map(abs,err))/len(err),rmse=sqrt(sum(x*x for x in err)/len(err)),bias=sum(err)/len(err)) if err else None


def evaluate(cases, forecasts=None):
    groups=defaultdict(list)
    for r in cases:
        if (r["position"],r["target"]) in {("P","named_punts"),("QB","longest_rush")}:
            groups[r["season"],r["target"]].append(r)
    summary=[]
    for (season,target),rows in sorted(groups.items()):
        weekly=defaultdict(list)
        for r in rows:weekly[r["week"]].append(r)
        history=defaultdict(list); total=n=0;matched=[];fallback=[];states=Counter()
        for week,slate in sorted(weekly.items()):
            known=[r for r in slate if r["state"]=="known"]
            if week>=5:
                states.update(r["state"] for r in slate)
                for r in slate:
                    league = total / n if n else None
                    prev = history[r["person"], r["team"]]
                    recent = sum(prev[-4:]) / 4 if len(prev) >= 4 else None
                    selected = recent if recent is not None else league
                    if forecasts is not None:
                        forecasts.append(dict(
                            season=season, week=week, event=r["event"], team=r["team"], person=r["person"],
                            target=target, earlier_league_observations=n, earlier_person_observations=len(prev),
                            league=league, personal_recent4=recent, complete_policy=selected,
                            actual=r["value"], statistical_state=r["state"],
                            evidence="retrospective statistical target; original PrizePicks offer unavailable",
                        ))
                    if league is None or r["state"] != "known":
                        continue
                    actual = r["value"]
                    if recent is not None:
                        matched.append((r, recent - actual, league - actual, actual))
                    fallback.append(selected - actual)
            for r in known:
                total+=r["value"];n+=1;history[r["person"],r["team"]].append(r["value"])
        errs=[x for _,x,_,_ in matched];refs=[y for _,_,y,_ in matched]
        summary.append(dict(season=season,target=target,states=dict(states),matched=len(matched),league_fallback=len(fallback)-len(matched),
                            weeks=sorted({r["week"] for r,*_ in matched}),games=len({r["event"] for r,*_ in matched}),athletes=len({r["person"] for r,*_ in matched}),
                            personal_recent4=metrics(errs),league=metrics(refs),full_policy=metrics(fallback),paired_mae=(sum(map(abs,errs))-sum(map(abs,refs)))/len(errs) if errs else None,
                            game_interval=interval(matched,"event"),week_interval=interval(matched,"week")))
    return summary


def report(rows, forecasts=None):
    groups=defaultdict(list)
    for r in rows:groups[r["season"],r["week"],r["position"],r["target"]].append(r)
    panels=[]
    for (s,w,p,t),rr in sorted(groups.items()):
        vals=[r["value"] for r in rr if r["value"] is not None]
        c=Counter(r["state"] for r in rr)
        panels.append(dict(season=s,week=w,position=p,target=t,eligible=len(rr),known=c["known"],undefined=c["undefined"],missing=c["missing"],incomplete=c["incomplete"],
                           opportunities=sum(r["opportunities"] for r in rr),value_sum=sum(vals),zeros=vals.count(0),negatives=sum(v<0 for v in vals),
                           partial_signed_sum=sum(r["partial"] for r in rr if r["partial"] is not None and r["state"]=="incomplete"),
                           athletes=len({r["person"] for r in rr}) if p!="TEAM" else None,games=len({r["event"] for r in rr})))
    return dict(panels=panels,paired=evaluate(rows, forecasts),scope="Official credited statistics, qualified preexisting 2025 and 2026 W1–12 cohorts. Named punters have positive P-position special teams snaps, identifiable official credits and matching per-play assignments. Other credited punt attempts reported separately. No price, platform settlement or PrizePicks accuracy is inferred.")
