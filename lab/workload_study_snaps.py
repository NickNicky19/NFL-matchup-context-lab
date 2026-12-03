"""Independent prior-snap workload comparison registered after the core non-snap study."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import fmean

from .environment_db import franchise
from .reproduce_inputs import BOARD_REF,PANEL_REF,Inputs
from .reproduce_rates import numeric, observations, team_code
from .workload_study import VOLUME, offensive_use, value
from .workload_study_run import ROOT, NATIVE_STATS, dump, file_hash, source_by_week, validate_db
from .workload_study_scores import Pair, period


SUPPLEMENT_REF="5fd8ab5ca1f001caf0595fee2b11957788d8c516"
SUPPLEMENT_SHA="25e36cfd2ba51b726b726724edb3e6c13bb639fc4cb5c3a08913551ac7fb7415"
SUPPLEMENT=ROOT/"docs/registrations/workload-snap-supplement-v1.json"
BASE_S="history-mean-snap-v1"
RECENT_S="recent-three-snap-v1"
BASE_V="history-mean-volume-v1"
RECENT_V="snap-times-usage-v1"


def qualified_snaps(count,share=None,team_snaps=None):
    if not numeric(count) or count<0 or int(count)!=count:
        return None
    if share is not None and (not numeric(share) or not 0<=share<=1):
        return None
    if team_snaps is not None and (not numeric(team_snaps) or team_snaps<count):
        return None
    return count


def objectives(role):
    return ("offensive_snaps",VOLUME[role],"receptions") if role in ("WR","TE") else ("offensive_snaps",VOLUME[role])


def forecasts(priors,role):
    snaps=[r["snap"] for r in priors if r.get("snap") is not None and r["snap"]>0]
    result={}
    if len(snaps)<3:
        return result
    result["offensive_snaps"]=(fmean(snaps),fmean(snaps[-3:]))
    for cat in objectives(role)[1:]:
        pairs=[(r["snap"],y) for r in priors if r.get("snap") is not None and r["snap"]>0
               and (y:=value(r,cat)) is not None and y<=r["snap"]]
        if len(pairs)>=3:
            total=sum(n for n,_ in pairs)
            observed=sum(v for _,v in pairs)
            result[cat]=(fmean(v for _,v in pairs),fmean(snaps[-3:])*observed/total)
    return result


def joined_rows(base,extension,season):
    games,stats_by,_=source_by_week(base,season)
    roster=defaultdict(set)
    for r in extension.execute("select week,team,gsis,position from roster where season=?",(season,)):
        roster[r["week"],franchise(r["team"]),r["gsis"]].add(r["position"])
    facts=defaultdict(list)
    sql="""SELECT e.id,e.week,e.home,e.away,f.team,f.gsis,f.metrics,f.binding FROM player_fact f
           JOIN event e ON e.id=f.event WHERE e.season=? AND f.kind='snap_counts'"""
    coverage=Counter()
    event_lookup={r["game_id"]:r for ls in games.values() for r in ls}
    for r in extension.execute(sql,(season,)):
        if season==2026 and r["week"]>12:
            continue
        source_game=event_lookup.get(r["id"])
        sides={franchise(r["home"]),franchise(r["away"])}
        team=franchise(r["team"])
        if not source_game or sides!={franchise(source_game["home"]),franchise(source_game["away"])} or team not in sides:
            raise ValueError("snap schedule/side mismatch")
        k=(r["week"],r["id"],r["gsis"],team)
        facts[k].append(r)
        coverage["linked_extension_rows"]+=1
        coverage[r["binding"]]+=1
    merged=defaultdict(dict)
    for wk,ls in stats_by.items():
        for row in ls:
            team=franchise(row["team"])
            key=(row["game_id"],row["gsis_id"],team)
            merged[wk][key]=dict(row,team=team,snap=None)
    for (wk,ev,pid,t),ls in sorted(facts.items()):
        roles=roster.get((wk,t,pid),set())
        if len(roles)!=1:
            coverage["ambiguous_or_missing_weekly_role"]+=1
            continue
        role=next(iter(roles))
        if role not in VOLUME:
            continue
        coverage["bound_skill_role"]+=1
        if len(ls)!=1:
            coverage["duplicate_fact"]+=1
            continue
        metrics=json.loads(ls[0]["metrics"])
        snap=qualified_snaps(metrics.get("offense_snaps"),metrics.get("offense_pct"))
        if snap is None:
            coverage["invalid_snap_measurement"]+=1
            continue
        sr=merged[wk].get((ev,pid,t))
        if sr and sr["position"]!=role:
            coverage["role_conflict"]+=1
            continue
        if not sr:
            sr=dict(week=wk,position=role,gsis_id=pid,team=t,game_id=ev)
            merged[wk][ev,pid,t]=sr
            coverage["exact_snap_row_without_skill_stat_record"]+=1
        for cat in objectives(role)[1:]:
            y=value(sr,cat)
            if y is not None and y>snap:
                coverage["volume_exceeds_snaps"]+=1
        sr["snap"]=snap
        coverage["usable_positive_snap" if snap>0 else "usable_zero_snap"]+=1
    return games,merged,coverage


def native_source(cache):
    d=Inputs(cache)
    games,rows,points={},{},{}
    for wk in range(1,13):
        b=d.read(BOARD_REF,f"2026_w{wk:02}.json")
        games[wk]=[dict(game_id=str(g["id"]),home=team_code(g["home"]),away=team_code(g["away"])) for g in b["games"]]
        rows[wk]={}
        for r in observations(b,2026,wk):
            rows[wk][r.event,r.player,r.team]=dict(team=r.team,gsis_id=r.player,game_id=r.event,
                   position=r.position,snap=qualified_snaps(r.stats.get("off_snp"),team_snaps=r.stats.get("tm_off_snp")),
                   **{k:r.stats.get(v) for k,v in NATIVE_STATS.items()})
        if wk>=6:
            panel=d.read(PANEL_REF,f"W{wk:02}_POINTS.json")
            native=d.read(PANEL_REF,f"W{wk:02}_NATIVE.json")
            for p,a in zip(panel,native,strict=True):
                if a[:3]!=p[:3]:
                    raise ValueError("provider/label identity mismatch")
                if p[3]=="ok":
                    points[wk,*p[:3]]=(p[6:9],a[4] if a[3]=="explicit_native" else None)
    return games,rows,points


class SnapScores:
    def __init__(self):
        self.summary=defaultdict(Pair)
        self.provider=defaultdict(Pair)
        self.masks=defaultdict(Counter)
        self.weekly=defaultdict(Pair)
        self.case_hash=hashlib.sha256()
        self.feature_hashes={}
        self.ambiguous_memberships=0

    def season(self,season,games,merged,provider=None):
        priors=defaultdict(list)
        latest={}
        for wk in sorted(games):
            feature_hash=hashlib.sha256()
            fixtures={}
            for g in games[wk]:
                for tm in (g["home"],g["away"]):
                    tm=franchise(tm)
                    if tm in fixtures:
                        raise ValueError("ambiguous team schedule")
                    fixtures[tm]=g["game_id"]
            current=merged.get(wk,{})
            for pid,(team,role,last) in sorted(latest.items()):
                if wk-last>4 or team not in fixtures:
                    continue
                ev=fixtures[team]
                p=dict(season=season,week=wk,event=ev,player=pid)
                current_row=current.get((ev,pid,team))
                pts=forecasts(priors[pid,team,role],role)
                for cat in objectives(role):
                    base,new=pts.get(cat,(None,None))
                    feature_hash.update(dump([season,wk,ev,pid,team,role,cat,base,new])+b"\n")
                    if current_row is None:
                        observed,state=None,"missing source row"
                    elif current_row["position"]!=role:
                        observed,state=None,"current role conflict"
                    elif current_row.get("snap") is None:
                        observed,state=None,"missing qualified snap"
                    elif current_row["snap"]==0:
                        observed,state=None,"zero offensive snaps"
                    elif cat=="offensive_snaps":
                        observed,state=current_row["snap"],"known"
                    else:
                        observed=value(current_row,cat)
                        state="known" if observed is not None else "missing role-count component"
                        if observed is not None and observed>current_row["snap"]:
                            observed,state=None,"role count exceeds snaps"
                    arm=RECENT_S if cat=="offensive_snaps" else RECENT_V
                    if provider is None:
                        self.summary[period(season),role,cat,arm].add(p,observed,base,new,"point",period(season)=="2023–2025")
                        self.weekly[season,wk,role,cat,arm].add(p,observed,base,new,"point")
                        self.masks[season,role,cat][state]+=1
                    elif cat in ("attempts","carries","receptions"):
                        slot=provider.get((wk,ev,pid,NATIVE_STATS[cat]))
                        if slot:
                            control,native=slot
                            y=native if observed is not None and native==observed else None
                            for label,point in zip(("provider-unchanged-v1","saved-half-Classic","saved-full-Classic"),control,strict=True):
                                for period_week in (wk,None):
                                    self.provider[period_week,role,cat,arm,label].add(p,y,point,new,"point")
                    self.case_hash.update(dump([season,wk,ev,pid,team,role,cat,base,new,state,observed])+b"\n")
            source_name="Website" if provider is not None else "nflverse"
            self.feature_hashes[f"{source_name}/{season}/{wk}"]=feature_hash.hexdigest()
            players_this_week=defaultdict(list)
            for (event,pid,team),r in sorted(current.items()):
                role=r["position"]
                if role not in VOLUME or (not offensive_use(r) and not (r.get("snap") is not None and r["snap"]>0)):
                    continue
                players_this_week[pid].append((team,role,r))
            for pid,records in players_this_week.items():
                if len(records)!=1:
                    self.ambiguous_memberships+=1
                    latest.pop(pid,None)
                    continue
                team,role,row=records[0]
                priors[pid,team,role].append(row)
                latest[pid]=(team,role,wk)


def run_snaps(database,extension_file,cache):
    if file_hash(SUPPLEMENT)!=SUPPLEMENT_SHA:
        raise ValueError("snap protocol checksum mismatch")
    db=sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True)
    ext=sqlite3.connect(extension_file.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=ext.row_factory=sqlite3.Row
    validate_db(db)
    lock=json.loads((ROOT/"registry/external-inputs.json").read_bytes())["files"]
    source_hashes={}
    for r in ext.execute("select name,digest from source where name like 'snap_counts_%' or name like 'rosters_weekly_%'"):
        if r["digest"]!=lock[r["name"]]["sha256"]:
            raise ValueError("unrecognized external release input")
        source_hashes[r["name"]]=r["digest"]
    if len([k for k in source_hashes if k.startswith("snap_counts_")])!=10:
        raise ValueError("incomplete historical snap inputs")
    scores=SnapScores()
    source_counts={}
    for season in range(2017,2027):
        games,merged,coverage=joined_rows(db,ext,season)
        scores.season(season,games,merged)
        source_counts[season]=dict(coverage)
    db.close()
    ext.close()
    games,rows,points=native_source(cache)
    scores.season(2026,games,rows,provider=points)
    tables=defaultdict(list)
    for (ph,role,cat,arm),x in sorted(scores.summary.items()):
        tables["workload_snap_study"].append(dict(period=ph,position=role,category=cat,model=arm,
            baseline=BASE_S if cat=="offensive_snaps" else BASE_V,**x.summary("point")))
    for (yr,wk,role,cat,arm),x in sorted(scores.weekly.items()):
        tables["workload_snap_weekly"].append(dict(season=yr,week=wk,position=role,category=cat,model=arm,
            baseline=BASE_S if cat=="offensive_snaps" else BASE_V,**x.summary("point")))
    for (wk,role,cat,arm,baseline),x in scores.provider.items():
        tables["workload_snap_provider"].append(dict(season=2026,week=wk,position=role,category=cat,model=arm,
            baseline=baseline,**x.summary("point")))
    masks={f"{s}/{r}/{c}":dict(n) for (s,r,c),n in sorted(scores.masks.items())}
    return tables,dict(registration_commit=SUPPLEMENT_REF,registration_sha256=SUPPLEMENT_SHA,
                       source_database_sha256=file_hash(extension_file),source_hashes=source_hashes,
                       source_counts=source_counts,outcome_masks=masks,case_sha256=scores.case_hash.hexdigest(),
                       weekly_features=scores.feature_hashes, ambiguous_player_weeks=scores.ambiguous_memberships)


def export_snaps(tables,folder):
    from .workload_study_run import LABELS,PREFERRED
    supplement_url=f"https://github.com/NickNicky19/NFL-matchup-context-lab/blob/{SUPPLEMENT_REF}/docs/registrations/workload-snap-supplement-v1.json"
    idx=json.loads((folder/"index.json").read_bytes())
    idx["datasets"]=[d for d in idx["datasets"] if d["id"] not in tables]
    for k,rows in tables.items():
        fields=set().union(*(r.keys() for r in rows))
        keys=[c for c in PREFERRED if c in fields]+sorted(fields-set(PREFERRED))
        refs=[]
        groups=defaultdict(list)
        for r in rows:
            groups[r.get("season"),r.get("week")].append(r)
        for (yr,wk),items in sorted(groups.items(),key=lambda x:tuple(v or 0 for v in x[0])):
            relative=f"{k}/{yr or 'period'}-{wk or 'all'}.json"
            f=folder/relative
            f.parent.mkdir(exist_ok=True)
            payload=dump(items)+b"\n"
            f.write_bytes(payload)
            refs.append(dict(season=yr,week=wk,path=relative,rows=len(items),bytes=len(payload),
                             sha256=hashlib.sha256(payload).hexdigest()))
        titles={"workload_snap_study":"Role workloads from earlier offensive snaps",
                "workload_snap_weekly":"Weekly prior-snap comparison","workload_snap_provider":"Prior snaps and unchanged provider"}
        idx["datasets"].append(dict(id=k,title=titles[k],description="Only positive, source-linked earlier offensive snaps enter the estimates. The volume arm uses earlier snaps and historical usage per snap. Known zero target outcomes remain zero on qualified offensive appearances. Website provider controls use their own source-native history.",
             status="development-exposed retrospective",source_url=supplement_url,row_count=len(rows),partitions=refs,
             columns=[dict(key=c,label=LABELS.get(c,c.replace("_"," ").capitalize())) for c in keys]))
    (folder/"index.json").write_bytes(dump(idx)+b"\n")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for flag in ("database","extension","provider-cache","public","report"):
        ap.add_argument("--"+flag,type=Path,required=True)
    a=ap.parse_args()
    tables,report=run_snaps(a.database,a.extension,a.provider_cache)
    export_snaps(tables,a.public)
    report["public_rows"]={name:len(rows) for name,rows in tables.items()}
    report["combined_index_sha256"]=file_hash(a.public/"index.json")
    a.report.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report["public_rows"],report["case_sha256"])
