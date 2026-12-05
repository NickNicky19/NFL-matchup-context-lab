"""Freeze pre-outcome, fixed 2025 historical laws on recovered PrizePicks exact September terms."""
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from datetime import datetime,time,timedelta
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo
from .s77_windows import ROOT,digest,encode,gz_records,put
from .s81a_market_sources import read

PROTOCOL="38336c08eedf3a74aa876233f2a15238f85a5c42a496319a252763cab0dc696a"
SLIM="2a1e2977a3ba5cec095e0d71e5086ed0775762e4106768e4dd3298353555ce13"
TRAIN="65e5ab96ae38791528ad5f4d52ce31a3f526e60c5d14283bf83e37bfddd6cc38"
CATS=("pass_yd","rec","rec_yd","rush_yd")
MODELS=("league-2025","player-shrink8")
FRAMES=("weekly-standard","game-K30-side")
NY=ZoneInfo("America/New_York")
KEYS=("event","week","athlete","espn_player","team","opponent","position","category","period","side","variant","line","quote_at","scheduled_kickoff","ids","origin_kind")


def terms(path):
    if digest(path)!=SLIM:raise ValueError("Changed licensed term projection")
    return [{k:r[k] for k in KEYS} for r in read(path)]


def corpus(path):
    if digest(path)!=TRAIN:raise ValueError("Changed canonical 2025 source")
    pools=defaultdict(list);games=defaultdict(set)
    seen=set()
    for r in gz_records(path):
        if r["season"]!=2025 or r["role"]=="Team":continue
        key=r["event"],r["player"]
        if key in seen:raise ValueError("Duplicate 2025 positive-use player-game")
        seen.add(key)
        for cat in CATS:
            actual=r["full"].get(cat)
            if actual is None:continue
            val=F(str(actual))
            if val.denominator!=1:raise ValueError("Noninteger ordinary football stat")
            for key in ((r["role"],cat),(r["player"],r["role"],cat)):
                pools[key].append(val.numerator)
                games[key].add(r["event"])
    return {k:sorted(v) for k,v in pools.items()},games


def classes(xs,line):
    left,right=bisect_left(xs,line),bisect_right(xs,line)
    return [left,right-left,len(xs)-right]


def probabilities(league,personal,line):
    """Class order Less, Equal, More. Half a pseudocount for each physically possible class."""
    alpha=[F(1,2),F(1,2) if line.denominator==1 else F(0),F(1,2)]
    counts=classes(league,line)
    reference=[(n+a)/(len(league)+sum(alpha)) for n,a in zip(counts,alpha)]
    point=F(sum(league),len(league))
    player=[(n+8*p)/(len(personal)+8) for n,p in zip(classes(personal,line),reference)]
    player_point=(sum(personal)+8*point)/(len(personal)+8)
    return {MODELS[0]:(reference,point),MODELS[1]:(player,player_point)}


def weekly_origins(rows):
    sundays=defaultdict(set)
    for r in rows:
        kick=datetime.fromisoformat(r["scheduled_kickoff"]).astimezone(NY)
        if kick.weekday()==6:sundays[r["week"]].add(kick.date())
    if any(len(v)!=1 for v in sundays.values()) or set(sundays)!={r["week"] for r in rows}:
        raise ValueError("Missing or ambiguous Sunday from official game schedule")
    return {w:datetime.combine(next(iter(d)),time(12,30),NY) for w,d in sundays.items()}


def board(rows,frame):
    """Select each most recent quote before cutoff before consulting observations or predictions."""
    weekly=weekly_origins(rows)
    eligible=defaultdict(list);stats=Counter()
    for r in rows:
        week=r["week"];variant=r["variant"]
        if frame=="weekly-standard" and variant!="standard":continue
        kick=datetime.fromisoformat(r["scheduled_kickoff"])
        cut=weekly[week] if frame=="weekly-standard" else kick-timedelta(minutes=30)
        t=datetime.fromisoformat(r["quote_at"])
        if t>=kick:raise ValueError("Post-kickoff licensed snapshot")
        if r["period"]!="full-game statistical" or r["category"] not in CATS:raise ValueError("Changed target or period")
        if r["side"] not in ("over","under"):raise ValueError("Unknown native direction")
        why=("elapsed_game" if kick<=cut else "newer_than_origin" if t>cut else "older_than_24h" if cut-t>timedelta(hours=24) else "time_eligible")
        stats[week,variant,why]+=1
        if why=="time_eligible":eligible[(week,r["event"],r["athlete"],r["category"],variant,r["side"])].append((t,r,cut))
    grouped=defaultdict(dict)
    for (*key,side),versions in eligible.items():
        newest=max(t for t,_,_ in versions)
        latest=[(r,cut) for t,r,cut in versions if t==newest]
        unique={F(r["line"]) for r,_ in latest}
        if len(unique)!=1:
            stats[key[0],key[-1],"ambiguous_latest_side_groups"]+=1
            continue
        r,cut=latest[0]
        grouped[tuple(key)][side]=dict(line=unique.pop(),stamp=newest.isoformat(),
                ids=sorted({rid for v,_ in latest for rid in v["ids"]}),r=r,cut=cut)
    retained=[]
    for (week,event,athlete,category,variant),sides in sorted(grouped.items()):
        lines={q["line"] for q in sides.values()}
        if frame=="weekly-standard" and (set(sides)!={"over","under"} or len(lines)!=1):
            stats[week,variant,"side_missing_or_latest_lines_disagree"]+=1
            continue
        for line in sorted(lines):
            w={d:q for d,q in sides.items() if q["line"]==line}
            first=next(iter(w.values()))
            r=first["r"]
            if len({(q["r"]["team"],q["r"]["opponent"],q["r"]["position"],q["r"]["scheduled_kickoff"]) for q in w.values()})!=1:
                raise ValueError("Conflicting matched team, opponent, kickoff or role")
            key=(frame,week,event,athlete,category,variant,str(line))
            retained.append(dict(case=sha256(encode(key)).hexdigest(),frame=frame,week=week,event=event,athlete=athlete,
                         category=category,position=r["position"],team=r["team"],opponent=r["opponent"],variant=variant,
                         line=str(line),period=r["period"],kickoff=r["scheduled_kickoff"],cutoff=first["cut"].isoformat(),
                         sides=sorted(w),quotes={d:{"at":q["stamp"],"ids":q["ids"]} for d,q in w.items()}))
            stats[week,variant,"retained_unique_terms"]+=1
    return retained,[dict(week=w,variant=v,reason=k,n=n) for (w,v,k),n in sorted(stats.items())]


def direction(probs):
    return "over" if probs[2]>probs[0] else "under" if probs[0]>probs[2] else None


def ordered_lists(rows,weeks,fixed_reference=None):
    """Pure weekly list construction. An amended law can retain a previously frozen common side."""
    if fixed_reference is None:
        fixed_reference={r["case"]:direction([F(p) for p in r["laws"][MODELS[0]]]) for r in rows if MODELS[0] in r["laws"]}
    orders=[]
    for w in sorted(weeks):
        for comp in ("fixed-side","complete-policy"):
            for m in MODELS:
                items=defaultdict(list)
                for r in rows:
                    if r["week"]!=w or m not in r["laws"]: continue
                    law=[F(p) for p in r["laws"][m]]
                    side=fixed_reference[r["case"]] if comp=="fixed-side" else direction(law)
                    if side is None:continue
                    rank=(-law[2 if side=="over" else 0],r["athlete"],r["event"],r["category"],F(r["line"]),r["case"])
                    for category in ("all",r["category"]):
                        for wanted in (side,"mixed"):items[category,wanted].append((rank,r,side))
                for cat in ("all",*CATS):
                    for side in ("over","under","mixed"):
                        seen=set();picked=[]
                        for _,r,d in sorted(items[cat,side],key=lambda x:x[0]):
                            if r["athlete"] in seen:continue
                            seen.add(r["athlete"]);picked.append((r["case"],d))
                            if len(picked)==6:break
                        orders.append(dict(week=w,comparison=comp,category=cat,side=side,method=m,members=picked,
                                           preathlete_candidates=len(items[cat,side])))
    return orders


def freeze(terms_path,census_path,private):
    if digest(ROOT/"reports/section81a/recovered-registration.json")!=PROTOCOL:raise ValueError("Changed recovered market protocol")
    private.mkdir(exist_ok=True,parents=True)
    historical=terms(terms_path);pools,games=corpus(census_path)
    predictions=[];coverage=[];orders=[]
    for frame in FRAMES:
        rows,counts=board(historical,frame);coverage.extend(dict(frame=frame,**x) for x in counts)
        for r in rows:
            key=r["position"],r["category"]
            league=pools.get(key,());personal=pools.get((r["athlete"],*key),())
            supported=len(league)>=20 and len(games[key])>=4
            fixed=probabilities(league,personal if len(personal)>=4 else [],F(r["line"])) if supported else {}
            r.update(league_observations=len(league),league_games=len(games[key]),personal_observations=len(personal),
                     personal_fallback=supported and len(personal)<4,
                     laws={m:[str(v) for v in p] for m,(p,_) in fixed.items()},
                     points={m:str(v) for m,(_,v) in fixed.items()})
            predictions.append(r)
        if frame!="weekly-standard":continue
        orders.extend(ordered_lists(rows,{r["week"] for r in historical}))
    put(private/"predictions.ndjson.gz",predictions,immutable=True)
    put(private/"orders.ndjson.gz",orders,immutable=True)
    (private/"clock-counts.json").write_bytes(encode(coverage))
    return predictions,orders,coverage
