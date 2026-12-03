"""Run the registered no-fit workload, defensive and fixed statistical-threshold comparison."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from .reproduce_inputs import BOARD_REF, PANEL_REF, Inputs
from .reproduce_rates import observations, team_code
from .workload_study import (CATEGORIES, MEAN, PEER, PER_OPP, PREREG_COMMIT, RAW, RECENT, RESID, SPLIT,
                             SeasonState, grade_label, offensive_use)
from .workload_study_scores import Pair, StudyScores

ROOT=Path(__file__).resolve().parents[1]
REGISTRATION=ROOT/"docs/registrations/workload-defense-threshold-v1.json"
REGISTERED_SHA="545af9956e8eac7a46c4730200fc7a87323be32b172ad34c85e988a88ae09ee7"
DB_SHA="3ec0229bf6edfd21ed3e8f7465671fd05f16b8d8f3197da8b6929d5074e82139"
REG_URL=f"https://github.com/NickNicky19/NFL-matchup-context-lab/blob/{PREREG_COMMIT}/docs/registrations/workload-defense-threshold-v1.json"
PUBLIC_TIME="2026-12-03"  # date of this completed retrospective evaluation, UTC


def dump(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def file_hash(path):
    with open(path,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def thresholds():
    if file_hash(REGISTRATION)!=REGISTERED_SHA:
        raise ValueError("preregistered workload definitions differ from the frozen protocol")
    return {tuple(k.split()):v for k,v in json.loads(REGISTRATION.read_bytes())["thresholds"].items()}


def validate_db(db):
    lock=json.loads((ROOT/"registry/environment-sources.json").read_bytes())
    locked={r["sha256"] for r in lock["releases"].values()}
    actual={r[0] for r in db.execute("select distinct source_hash from player_game")}
    if len(actual)!=10 or not actual <= locked or db.execute("pragma integrity_check").fetchone()[0]!="ok":
        raise ValueError("multiseason source database is corrupt or unpinned")
    return sorted(actual)


def source_by_week(db,season):
    games=defaultdict(list)
    rows=defaultdict(list)
    for g in db.execute("select season, week, game_id, kickoff, home, away from games where season=? order by week,game_id",(season,)):
        if season!=2026 or g["week"]<=12:
            games[g["week"]].append(dict(g))
    sql="""SELECT g.week, p.* FROM player_game p JOIN games g USING(game_id)
             WHERE g.season=? ORDER BY g.week,p.game_id,p.gsis_id,p.team"""
    counts=Counter()
    for r in db.execute(sql,(season,)):
        if season==2026 and r["week"]>12:
            continue
        counts["source_player_games"]+=1
        if r["position"] in CATEGORIES:
            counts["within_role"]+=1
            row=dict(r)
            rows[r["week"]].append(row)
            counts["offensive_use"]+=int(offensive_use(row))
    return games,rows,counts


def run_history(database,private):
    th=thresholds()
    scores=StudyScores()
    counts=Counter()
    seasonal=[]
    cases_hash=hashlib.sha256()
    mask_states=Counter()
    db=sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    src=validate_db(db)
    private.mkdir(exist_ok=True,parents=True)
    # mtime=0 makes both private case bytes and the audit hash reproducible.
    with (private/"player-week-cases.jsonl.gz").open("wb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as out:
        for season in range(2017,2027):
            state=SeasonState(season,th)
            games,rows,coverage=source_by_week(db,season)
            for wk in sorted(games):
                roster=rows[wk]
                indexed={(r["game_id"],r["gsis_id"],r["team"]):r for r in roster}
                if len(indexed)!=len(roster):
                    raise ValueError("duplicate source revision within a player/game/team")
                preds=state.forecast_week(wk,games[wk])
                rostered={(p["event"],p["player"],p["team"]) for p in preds}
                positive={(r["game_id"],r["gsis_id"],r["team"]) for r in roster if offensive_use(r)}
                coverage["generated_player_games"]+=len(rostered)
                coverage["positive_player_games_outside_prior_roster"]+=len(positive-rostered)
                for p in preds:
                    y,mask=grade_label(p,indexed)
                    mask_states[mask]+=1
                    scores.observe(p,y,mask)
                    b=dump(dict(**p,actual=y,outcome_state=mask))+b"\n"
                    cases_hash.update(b)
                    out.write(b)
                state.learn(wk,games[wk],roster)
            seasonal.append(dict(season=season,**coverage))
            counts.update(coverage)
    db.close()
    return scores.tables(th),dict(source_counts=dict(counts),season_coverage=seasonal,
                                  scoring_masks=dict(mask_states),source_player_stats_sha256=src,
                                  canonical_case_sha256=cases_hash.hexdigest(),database_sha256=file_hash(database))


NATIVE_STATS={
    "attempts":"pass_att","completions":"pass_cmp","passing_yards":"pass_yd",
    "carries":"rush_att","rushing_yards":"rush_yd","targets":"rec_tgt",
    "receptions":"rec","receiving_yards":"rec_yd",
}


def provider_comparison(cache):
    inputs=Inputs(cache)
    state=SeasonState(2026,thresholds())
    groups=defaultdict(Pair)
    counts=Counter()
    key_mapping={v:k for k,v in NATIVE_STATS.items()}
    for wk in range(1,13):
        board=inputs.read(BOARD_REF,f"2026_w{wk:02}.json")
        games=[dict(week=wk,season=2026,game_id=str(g["id"]),kickoff=g["kickoff"],home=team_code(g["home"]),
                    away=team_code(g["away"])) for g in board["games"]]
        rows=[dict(game_id=r.event,gsis_id=r.player,position=r.position,team=r.team,opponent=r.opponent,
                   **{key:r.stats.get(field) for key,field in NATIVE_STATS.items()}) for r in observations(board,2026,wk)]
        made={(p["event"],p["player"],p["category"]):p for p in state.forecast_week(wk,games)}
        if wk>=6:
            points=inputs.read(PANEL_REF,f"W{wk:02}_POINTS.json")
            native=inputs.read(PANEL_REF,f"W{wk:02}_NATIVE.json")
            for point,answer in zip(points,native,strict=True):
                if point[:3]!=answer[:3]:
                    raise ValueError("unaligned original provider and native outcome")
                counts["opportunities"]+=1
                if point[3]!="ok":
                    counts["nonliteral"]+=1
                    continue
                counts["literal"]+=1
                event,pid,provider_key=point[:3]
                cat=key_mapping.get(provider_key)
                pred=made.get((event,pid,cat))
                if pred is None:
                    counts["outside_prior_roster_or_registered_role_objective"]+=1
                    continue
                counts["identity_and_registered_objective_matched"]+=1
                # Native explicit grades are retained independently. Score all arms on
                # exactly the same explicit, source-participating player-game keys.
                actual=answer[4] if answer[3]=="explicit_native" else None
                for arm in (RECENT,MEAN,SPLIT):
                    candidate=pred["points"].get(arm)
                    if cat not in ("passing_yards","rushing_yards","receiving_yards","receptions") and arm==SPLIT:
                        continue
                    for base,i in (("provider-unchanged-v1",6),("saved-half-Classic",7),("saved-full-Classic",8)):
                        for period in (wk,None):
                            groups[period,pred["role"],cat,arm,base].add(pred,actual,point[i],candidate,"point")
        state.learn(wk,games,rows)
    summaries=[]
    for (wk,role,cat,arm,base),pair in groups.items():
        summaries.append(dict(season=2026,week=wk,position=role,category=cat,model=arm,baseline=base,
                              period=f"W{wk}" if wk else "W6–12 mixed historical controls",**pair.summary("point")))
    return summaries,dict(counts)


TITLES={
 "workload_experiments":("Player and defense point comparisons","point"),
 "workload_thresholds":("Fixed statistical thresholds","statistical threshold"),
 "workload_reliability":("Reliability of empirical threshold estimates","statistical threshold"),
 "workload_coverage":("Player roster and outcome eligibility","coverage"),
 "workload_role_sensitivity":("Results by prior workload restriction proxy","sensitivity"),
 "workload_weekly":("Weekly matched errors and abstentions","weekly evaluation"),
 "workload_provider_comparison":("Unchanged provider and historical workload controls","provider comparison"),
}
DESCRIPTIONS={
 "workload_experiments":"Regressors are fixed before scoring. Compare candidate and earlier player means in the same role, objective and cohort. Negative paired MAE delta favors the candidate. For 2023–25, intervals resample whole games and whole season-weeks separately.",
 "workload_thresholds":"Brier and natural-log loss grade a prespecified half-integer statistical threshold on a linked, observed offensive appearance. Probabilities concern statistical outcomes under this research population. No bookmaker action contract is established.",
 "workload_reliability":"Each bin compares the mean forecast with the observed frequency at a fixed statistical threshold. Both empirical methods use only earlier same-season weeks. Empty bins retain zero cases.",
 "workload_coverage":"Target players are generated from earlier team, role and workload. Missing player-game joins, role conflicts, unknown participation, unavailable components and observed zeros are counted separately.",
 "workload_role_sensitivity":"A reduced-role flag uses only the last earlier volume and three preceding earlier volumes. It is a workload proxy. Injury diagnoses, inactive status and early exits require separate evidence.",
 "workload_weekly":"All evaluated weeks and pairs with eligible or abstaining forecasts are retained. Case counts and matched errors use the same outcome mask across compared methods.",
 "workload_provider_comparison":"W6–12 later-retained Website histories joined to the unchanged pre-slate literal provider only by exact event, player and statistical category. Historical input availability and selection clocks differ. Treat deltas as descriptive.",
}
PREFERRED=("period","season","week","position","category","model","baseline","cohort","prior_group","threshold","matched",
           "attempted","base_mae","candidate_mae","base_brier","candidate_brier","paired_delta","game_ci_low","game_ci_high",
           "week_ci_low","week_ci_high","probability_bin","cases","mean_probability","observed_fraction")
LABELS={"base_mae":"Baseline MAE","candidate_mae":"Candidate MAE","base_rmse":"Baseline RMSE",
        "candidate_rmse":"Candidate RMSE","paired_delta":"Paired MAE / Brier change","game_ci_low":"Game lower 95%",
        "game_ci_high":"Game upper 95%","week_ci_low":"Week lower 95%","week_ci_high":"Week upper 95%",
        "joint_points":"Both estimates issued","known_verified_zero":"Observed zero on linked active row"}


def export(tables,folder):
    folder.mkdir(exist_ok=True,parents=True)
    index={"schema_version":1,"datasets":[],"as_of":PUBLIC_TIME}
    for name in TITLES:
        rows=tables[name]
        by_partition=defaultdict(list)
        fields=set().union(*(r.keys() for r in rows))
        keys=[k for k in PREFERRED if k in fields]+sorted(fields-set(PREFERRED))
        d=dict(id=name,title=TITLES[name][0],description=DESCRIPTIONS[name],status="development-exposed retrospective",
               source_url=REG_URL,columns=[dict(key=k,label=LABELS.get(k,k.replace("_"," ").capitalize())) for k in keys],
               row_count=len(rows),partitions=[])
        for r in rows:
            by_partition[r.get("season"),r.get("week")].append(r)
        for (season,week),items in sorted(by_partition.items(),key=lambda kv:tuple(i or 0 for i in kv[0])):
            # Group each source season for the weekly explorer. Displayed week remains
            # a row field; week-specific partitions support direct links and loading.
            fn=f"{name}/{season or 'period'}-{week or 'all'}.json"
            payload=dump(items)+b"\n"
            dest=folder/fn
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(payload)
            d["partitions"].append(dict(path=fn,rows=len(items),bytes=len(payload),season=season,week=week,
                                        sha256=hashlib.sha256(payload).hexdigest()))
        index["datasets"].append(d)
    (folder/"index.json").write_bytes(dump(index)+b"\n")
    return index


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--database",type=Path,required=True)
    ap.add_argument("--provider-cache",type=Path,required=True)
    ap.add_argument("--public",type=Path,required=True)
    ap.add_argument("--private",type=Path,required=True)
    ap.add_argument("--report",type=Path,required=True)
    a=ap.parse_args()
    if a.private.resolve().is_relative_to(ROOT):
        ap.error("case ledger must remain outside the public repository")
    tables,receipt=run_history(a.database,a.private)
    tables["workload_provider_comparison"],receipt["provider_scope"]=provider_comparison(a.provider_cache)
    index=export(tables,a.public)
    receipt.update(registration_sha256=REGISTERED_SHA,registration_commit=PREREG_COMMIT,
                   expected_checkpoint_database_sha256=DB_SHA,
                   index_sha256=file_hash(a.public/"index.json"),
                   public_rows={d["id"]:d["row_count"] for d in index["datasets"]},
                   models_fitted=0,calibrators_fitted=0)
    a.report.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:receipt[k] for k in ("source_counts","scoring_masks","provider_scope","public_rows")},indent=2))


if __name__=="__main__":
    main()
