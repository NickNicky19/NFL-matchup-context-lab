"""Fixed comparisons of player, team-game and per-catch defensive tendencies at long reception thresholds."""
import argparse
from collections import Counter,defaultdict
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean

from . import rs_extremes as m,rs_extremes_scores as scores

REGISTRATION="reports/ranking-supplement/extremes-tail-registration.json"
REG_SHA="e06da35ed8cdf70471bbbab164e8cdb30f74f2c1208e2b2bb7502d72d4ab37b5"
THRESH=(20,30,40,50)
TEAM_PINS={
    2025:("60a8e4430481fccc8aca7027abb7bb96eb38ec7319046c95a4d0826424a0aa20",
          "1f1887a392f156a2135240c6672fe73b7022f666be17c4a6977595d53d12fbec"),
    2026:("bd9b2a6fc3cabad908d0b99a95558f21aa631626e29ff69decfb49d68a117c6a",
          "67118085ce0de0b811127e9091784921897af2a8a1d96bc0306ebfda111c9f6e"),
}
CASE_SHA="1cdc9bd7df6f16b36ba83f19f8414a717da7bc16a3dc9d610b6615bafbde99f3"


def team_rows(season,plays,teams):
    sides={(r["event"],r["team"]):r for r in teams}
    if len(sides)!=len(teams):raise ValueError("Duplicate official team side")
    receptions=defaultdict(list); failure=set();seen=set()
    for event,play,order,quarter,credit in plays:
        if (event,play) in seen or quarter<1:raise ValueError("Duplicate or unattributed official play")
        seen.add((event,play))
        for t,p,d in credit:
            k=event,t
            if d.get("rec"):
                if k not in sides:raise ValueError("Unbound official team credit")
                if not p or d["rec"]!=1 or not isinstance(d.get("rec_yd",0),int):
                    failure.add(k);continue
                receptions[k].append(d.get("rec_yd",0))
    result=[]
    for (event,t),r in sorted(sides.items()):
        if (event,r["opponent"]) not in sides or sides[event,r["opponent"]]["opponent"]!=t:raise ValueError("Unpaired official teams")
        n=r["periods"]["FULL"].get("rec")
        good=(r.get("qualified",{}).get("rec") is True and n==len(receptions[event,t]) and (event,t) not in failure)
        y=receptions[event,t]
        result.append(dict(season=season,week=r["week"],event=event,team=t,opponent=r["opponent"],
                           plays=y if good else None,box_receptions=n))
    return result


def rate(hits,n):
    return (hits+.5)/(n+1) if n else None


def shift(base, defensive, league):
    if base is None or defensive is None or league is None:return None
    if base==0 or base==1:return base
    if not (0<league<1 and 0<defensive<1 and 0<base<1):raise ValueError("Invalid registered binary rates")
    odds=base/(1-base)*math.sqrt((defensive/(1-defensive))/(league/(1-league)))
    return odds/(1+odds)


def historical_stats(persons,teams,week):
    # (estimand, role, opponent, threshold): successes, denominators, distinct games.
    # Individual game fractions are fitted to neither the target nor its teammates' later use.
    player_game=defaultdict(list);summaries=defaultdict(lambda:[0.,0,set()])
    def add(method,role,op,th,event,num,den):
        if den==0:return
        for side in (op,"league"):
            z=summaries[method,role,side,th];z[0]+=num;z[1]+=den;z[2].add(event)
    for r in persons:
        if r["week"]>=week:raise ValueError("Late receiver credit in temporal estimate")
        if r["position"] not in m.TARGETS:continue
        if (pair:=m.observed(r,m.LONG)) is None:continue
        lengths=r["plays"]["longest_reception"];event=r["event"];opp=r["opponent"];role=r["position"]
        for th in THRESH:
            hit=pair[1]!=m.NO_QUAL and pair[1]>=th
            player_game[event,opp,role,th].append(hit)
            player_game[event,opp,"ALL",th].append(hit)
            add("catch_rate",role,opp,th,event,sum(x>=th for x in lengths),len(lengths))
    for (g,op,role,t),val in player_game.items():add("individual_game_rate",role,op,t,g,fmean(val),1)
    for row in teams:
        if row["week"]>=week:raise ValueError("Late team maximum in defensive estimate")
        lengths=row["plays"]
        if lengths is None:continue
        for th in THRESH:
            add("team_game_rate","ALL",row["opponent"],th,row["event"],int(any(y>=th for y in lengths)),1)
            add("catch_rate","ALL",row["opponent"],th,row["event"],sum(x>=th for x in lengths),len(lengths))
    return summaries


def adjusted(controls,rates,role,opp,th):
    ans=dict(controls);base=controls.get("unchanged")
    for k in ("individual_game_rate","team_game_rate","catch_rate"):
        group="ALL" if k=="team_game_rate" or role=="team" else role
        league=rates.get((k,group,"league",th));defense=rates.get((k,group,opp,th))
        if base is None or not league or not defense or len(defense[2])<3:continue
        weight=50 if k=="catch_rate" else 12
        p=rate(league[0],league[1])
        d=(defense[0]+weight*p)/(defense[1]+weight)
        ans[k]=shift(base,d,p)
    return ans


def calculate(persons,team_games,original):
    result=[]
    for season in (2025,2026):
        ps=[r for r in persons if r["season"]==season]
        tg=[r for r in team_games if r["season"]==season]
        indiv=[r for r in original if r["season"]==season and r["target"]==m.LONG]
        for week in sorted({r["week"] for r in tg if r["week"]>=6}):
            prior_t=[r for r in tg if r["week"]<week]
            rates=historical_stats([r for r in ps if r["week"]<week],prior_t,week)
            for r in indiv:
                if r["week"]!=week:continue
                for th in THRESH:
                    control={}
                    for arm,name in (("player_league","unchanged"),("player","player"),("league","league"),("opportunity","opportunity")):
                        if arm in r["forecasts"]:
                            control[name]=math.fsum(p for x,p in r["forecasts"][arm]["yards"] if x>=th)
                    actual=int(r["actual"]!=m.NO_QUAL and r["actual"]>=th) if r["outcome_known"] else None
                    result.append(dict(season=season,week=week,event=r["event"],team=r["team"],opponent=r["opponent"],
                                       target="individual",role=r["role"],player=r["player"],threshold=th,actual=actual,
                                       predictions=adjusted(control,rates,r["role"],r["opponent"],th)))
            for r in tg:
                if r["week"]!=week:continue
                own=sorted((k for k in prior_t if k["team"]==r["team"] and k["plays"] is not None),key=lambda k:(k["week"],k["event"]))[-8:]
                for th in THRESH:
                    ref=rates.get(("team_game_rate","ALL","league",th));control={}
                    if ref:
                        p=rate(ref[0],ref[1]);control["league"]=p
                        if len(own)>=3:
                            hits=sum(any(y>=th for y in g["plays"]) for g in own)
                            control["own_team"]=hits/len(own);control["unchanged"]=(hits+3*p)/(len(own)+3)
                    actual=int(any(y>=th for y in r["plays"])) if r["plays"] is not None else None
                    result.append(dict(season=season,week=week,event=r["event"],team=r["team"],opponent=r["opponent"],
                                       target="team",role="All credited receivers",player=None,threshold=th,actual=actual,
                                       predictions=adjusted(control,rates,"team",r["opponent"],th)))
    return result


def summarize(rows,draws=4000):
    groups=defaultdict(list)
    for r in rows:groups[r["season"],r["target"],r["threshold"]].append(r)
    comparisons=[];panels=[];primary=[]
    for (season,target,th),data in sorted(groups.items()):
        base=dict(season=season,target=target,threshold=th)
        method="individual_game_rate" if target=="individual" else "team_game_rate"
        arms=sorted({a for r in data for a in r["predictions"]})
        for a in arms:
            valid=[r for r in data if a in r["predictions"]];scored=[r for r in valid if r["actual"] is not None]
            ps=[r["predictions"][a] for r in scored]; ys=[r["actual"] for r in scored]
            likelihood=[p if y else 1-p for p,y in zip(ps,ys)]
            infinite=sum(v==0 for v in likelihood)
            panels.append(base|dict(model=a,eligible=len(data),forecast=len(valid),abstentions=len(data)-len(valid),
                     known=sum(r["actual"] is not None for r in data),scored=len(scored),hits=sum(ys),games=len({r["event"] for r in scored}),
                     players=len({r["player"] for r in scored if r["player"]}),weeks=len({r["week"] for r in scored}),
                     brier=fmean((p-y)**2 for p,y in zip(ps,ys)) if ys else None,
                     log_loss=None if infinite or not likelihood else fmean(-math.log(v) for v in likelihood),
                     infinite_log_losses=infinite,bias=(fmean(ps)-fmean(ys)) if ys else None))
            if a=="unchanged":continue
            rows2=[r for r in scored if "unchanged" in r["predictions"]]
            ds=[(r["predictions"][a]-r["actual"])**2-(r["predictions"]["unchanged"]-r["actual"])**2 for r in rows2]
            d=base|dict(candidate=a,baseline="unchanged",n=len(ds),games=len({r["event"] for r in rows2}),
                        weeks=len({r["week"] for r in rows2}),hits=sum(r["actual"] for r in rows2),delta=fmean(ds) if ds else None)
            if a==method:
                d["game_ci95"],d["game_ci996875"]=scores.interval(rows2,ds,draws,family=16)
                primary.append(d)
            comparisons.append(d)
    return dict(schema="individual-vs-team-reception-tendency-comparisons/1",primary=primary,paired=comparisons,panels=panels)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("seasons","original","expanded","out"):ap.add_argument("--"+name,type=Path,required=True)
    args=ap.parse_args()
    if args.out.resolve().is_relative_to(m.ROOT):raise ValueError("Private target forecasts")
    m.pinned(m.ROOT/REGISTRATION,REG_SHA)
    people=m.pinned(args.expanded/"derived_players.json",m.PINS["derived_players.json"])
    raw=gzip.decompress(args.original.read_bytes())
    if sha256(raw).hexdigest()!=CASE_SHA:raise ValueError("Original matched-case projection differs")
    # Only the genuine prior numerical model laws and known statistical labels are needed.
    cases=[json.loads(s) for s in raw.splitlines()];del raw
    teams=[]
    for y,pins in TEAM_PINS.items():
        files=[m.pinned(args.seasons/str(y)/"period"/(n+".json"),d) for n,d in zip(("period_credit_plays","period_team_games"),pins)]
        teams.extend(team_rows(y,*files))
    predictions=calculate(people,teams,cases);del cases
    args.out.mkdir(parents=True,exist_ok=True)
    private=args.out/"tail-cases.ndjson.gz"
    h=sha256()
    with private.open("wb") as fp,gzip.GzipFile(fileobj=fp,mode="wb",filename="",mtime=0) as z:
        for r in predictions:
            data=m.canonical(r);z.write(data);h.update(data)
    result=summarize(predictions)
    result.update(registration_sha256=REG_SHA,original_cases_sha256=CASE_SHA,team_input_sha256=TEAM_PINS,
                  team_sides_eligible=len(teams),team_sides_complete=sum(r["plays"] is not None for r in teams),
                  private_cases_sha256=h.hexdigest(),private_gzip_sha256=sha256(private.read_bytes()).hexdigest(),
                  cases=len(predictions),experimental_scope="Development-exposed historical comparison. No fit, issuance, or venue settlement.")
    (args.out/"tail-results.json").write_bytes(m.canonical(result))
    print(h.hexdigest(),len(predictions),[(r["season"],r["target"],r["threshold"],r["delta"]) for r in result["primary"]])


if __name__=="__main__":
    main()
