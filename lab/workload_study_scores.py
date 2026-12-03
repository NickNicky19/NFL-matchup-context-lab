"""Paired all-case scoring for the registered retrospective workload study."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import ceil, floor, log, sqrt
import random

from .workload_study import MEAN, PEER, PER_OPP, PLAYER_P, RATE, RAW, RESID, ROLE_P, VOLUME, comparisons


def period(season):
    if season <= 2019:
        return "2017–2019"
    if season <= 2022:
        return "2020–2022"
    if season <= 2025:
        return "2023–2025"
    return "2026 W1–12"


def loss(pred, actual, kind):
    error = pred-actual
    if kind == "point":
        return (abs(error),error*error,error)
    return (error*error,-log(pred if actual else 1-pred),error)


@dataclass
class Pair:
    attempted: int = 0
    known: int = 0
    issued: int = 0
    matched: int = 0
    zeros: int = 0
    baseline: list = field(default_factory=lambda:[0.,0.,0.])
    candidate: list = field(default_factory=lambda:[0.,0.,0.])
    players: set = field(default_factory=set)
    games: set = field(default_factory=set)
    weeks: set = field(default_factory=set)
    game_blocks: dict = field(default_factory=dict)
    week_blocks: dict = field(default_factory=dict)

    def add(self, prediction, actual, base, candidate, kind, bootstrap=False):
        self.attempted += 1
        self.known += int(actual is not None)
        self.issued += int(base is not None and candidate is not None)
        if actual is None or base is None or candidate is None:
            return
        self.matched += 1
        self.zeros += int(actual == 0)
        self.players.add(prediction["player"])
        event, week = prediction["event"], (prediction["season"],prediction["week"])
        self.games.add(event)
        self.weeks.add(week)
        a,b=loss(base,actual,kind),loss(candidate,actual,kind)
        for i in range(3):
            self.baseline[i]+=a[i]
            self.candidate[i]+=b[i]
        if bootstrap:
            for clusters,key in ((self.game_blocks,event),(self.week_blocks,week)):
                entry = clusters.setdefault(key,[0,0.])
                entry[0]+=1
                entry[1]+=b[0]-a[0]

    def summary(self, kind):
        n=self.matched
        record=dict(attempted=self.attempted, known_labels=self.known, unknown_labels=self.attempted-self.known,
                    joint_points=self.issued, abstentions=self.attempted-self.issued, matched=n,
                    gradeable_without_pair=self.known-n, players=len(self.players), games=len(self.games),
                    weeks=len(self.weeks), known_zero=(self.zeros if kind=="point" else None))
        fields=("mae","rmse","bias") if kind=="point" else ("brier","log_loss","probability_bias")
        for i,name in enumerate(fields):
            for prefix,vals in (("base",self.baseline),("candidate",self.candidate)):
                m=(vals[i]/n if n else None)
                record[prefix+"_"+name]=round(sqrt(m) if name=="rmse" else m,7) if m is not None else None
        record["paired_delta"]=round((self.candidate[0]-self.baseline[0])/n,7) if n else None
        if self.game_blocks:
            record["game_ci_low"],record["game_ci_high"]=cluster_interval(self.game_blocks)
            record["week_ci_low"],record["week_ci_high"]=cluster_interval(self.week_blocks)
        return record


def cluster_interval(blocks):
    if len(blocks)<2:
        return None,None
    ls=[blocks[k] for k in sorted(blocks)]
    randomizer=random.Random(20261203)
    vals=[]
    for _ in range(1000):
        draw=randomizer.choices(ls,k=len(ls))
        vals.append(sum(x[1] for x in draw)/sum(x[0] for x in draw))
    vals.sort()
    return round(vals[floor(.025*999)],7),round(vals[ceil(.975*999)],7)


class StudyScores:
    def __init__(self):
        self.periods=defaultdict(Pair)
        self.weekly=defaultdict(Pair)
        self.reduced=defaultdict(Pair)
        self.eligibility=defaultdict(Counter)
        self.bins=defaultdict(lambda:[0,0.,0])

    def observe(self, pred, actual, state):
        year, wk, role, cat=pred["season"],pred["week"],pred["role"],pred["category"]
        phase=period(year)
        coverage=self.eligibility[year,wk,role,cat]
        coverage["attempted"]+=1
        coverage[state]+=1
        coverage["at_least_three_prior_games"]+=int(pred["prior_games"]>=3)
        coverage["known_verified_zero"]+=int(actual==0)
        pts=pred["points"]
        base=pts.get(MEAN)
        reduced=pred["prior_reduced"]
        sub="unknown prior volume" if reduced is None else "recent reduced-role proxy" if reduced else "other known prior volume"
        for arm in comparisons(role,cat):
            candidate=pts.get(arm)
            key=("point",role,cat,arm,"pairwise")
            self.periods[phase,*key].add(pred,actual,base,candidate,"point",phase=="2023–2025")
            self.weekly[year,wk,*key].add(pred,actual,base,candidate,"point")
            self.reduced[phase,sub,*key].add(pred,actual,base,candidate,"point")
        defense=(RAW,RESID,PEER) if cat==VOLUME[role] else (RAW,PER_OPP,RESID,PEER)
        if cat not in RATE:
            all_supported=all(x in pts for x in defense)
            for arm in defense:
                self.periods[phase,"point",role,cat,arm,"all defense controls"].add(
                    pred,actual,base,pts.get(arm) if all_supported else None,"point",phase=="2023–2025")
        if pred["threshold"] is None:
            return
        y=int(actual>pred["threshold"]) if actual is not None else None
        p, q=pred["probabilities"].get(ROLE_P),pred["probabilities"].get(PLAYER_P)
        key=("statistical threshold",role,cat,PLAYER_P,"pairwise")
        self.periods[phase,*key].add(pred,y,p,q,"prob",phase=="2023–2025")
        self.weekly[year,wk,*key].add(pred,y,p,q,"prob")
        self.reduced[phase,sub,*key].add(pred,y,p,q,"prob")
        if y is not None and p is not None and q is not None:
            for m,v in ((ROLE_P,p),(PLAYER_P,q)):
                binno=min(9,int(v*10))
                b=self.bins[phase,role,cat,m,binno]
                b[0]+=1
                b[1]+=v
                b[2]+=y

    def tables(self,thresholds):
        outputs=defaultdict(list)
        def summarize(key, pair):
            kind,position,category,arm,cohort=key
            is_prob=kind=="statistical threshold"
            first,second=pair.summary("prob" if is_prob else "point"),dict(kind=kind,position=position,category=category,
                     model=arm,baseline=ROLE_P if is_prob else MEAN,cohort=cohort,
                     threshold=thresholds.get((position,category)) if is_prob else None)
            return {**second,**first}
        for (phase,*key), pair in sorted(self.periods.items()):
            ds="workload_thresholds" if key[0]=="statistical threshold" else "workload_experiments"
            outputs[ds].append(dict(period=phase,**summarize(key,pair)))
        for (s,w,*key), pair in sorted(self.weekly.items()):
            outputs["workload_weekly"].append(dict(season=s,week=w,**summarize(key,pair)))
        for (ph,sub,*key),pair in sorted(self.reduced.items()):
            outputs["workload_role_sensitivity"].append(dict(period=ph,prior_group=sub,**summarize(key,pair)))
        for (s,w,pos,cat),counts in sorted(self.eligibility.items()):
            outputs["workload_coverage"].append(dict(season=s,week=w,position=pos,category=cat,
                attempted=counts["attempted"], at_least_three_prior_games=counts["at_least_three_prior_games"],
                known=counts["known"], known_verified_zero=counts["known_verified_zero"],
                missing_player_game=counts["missing player-game"], role_mismatch=counts["role mismatch"],
                unconfirmed_participation=counts["offensive participation unresolved"],
                missing_component=counts["required component or denominator unavailable"]))
        for ph,pos,cat,m in sorted({key[:4] for key in self.bins}):
            for i in range(10):
                n,total,over=self.bins.get((ph,pos,cat,m,i),[0,0,0])
                outputs["workload_reliability"].append(dict(period=ph,position=pos,category=cat,model=m,
                        threshold=thresholds[pos,cat],probability_bin=f"{i*10}–{(i+1)*10}%",cases=n,
                        mean_probability=round(total/n,6) if n else None,observed_over=over,
                        observed_fraction=round(over/n,6) if n else None))
        return outputs
