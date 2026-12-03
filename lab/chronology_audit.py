"""Counterfactual data-order and time-boundary checks on real retained NFL seasons."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import random
import sqlite3

from .workload_study import CATEGORIES, SeasonState
from .workload_study_run import dump, source_by_week, thresholds
from .reproduce_inputs import BOARD_REF, Inputs
from .reproduce_rates import POSITION_CATEGORIES, TEAMS, Observation, RateDiagnostic, observations


def digest(rows):
    return hashlib.sha256(dump(rows)).hexdigest()


def scrub(rows):
    return [dict(r,attempts=20,carries=6,targets=4,receptions=2,completions=16,
                  rushing_yards=-2,receiving_yards=19,passing_yards=44) for r in rows]


def real_workload_check(database,season=2024,week=10):
    db=sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    weeks,players,_=source_by_week(db,season)
    db.close()
    def rerun(at,changes,permuted=False):
        rng=random.Random(1026)
        state=SeasonState(season,thresholds())
        for wk in range(1,at):
            rows=list(changes.get(wk,players[wk]))
            gs=list(weeks[wk])
            if permuted:
                rng.shuffle(rows)
                rng.shuffle(gs)
            state.learn(wk,gs,rows)
        gs=list(weeks[at])
        if permuted:
            rng.shuffle(gs)
        return state.forecast_week(at,gs)
    baseline=rerun(week,{})
    # Include mutations to kickoff-week results for every player and every later result.
    changes={wk:scrub(rows) for wk,rows in players.items() if wk>=week}
    same=digest(rerun(week,changes))
    shuffled=digest(rerun(week,{},True))
    expected=digest(baseline)
    if same!=expected or shuffled!=expected:
        raise AssertionError("current/future results or input ordering changed earlier features")
    earlier_change=digest(rerun(week+1,{week:changes[week]}))
    next_normal=digest(rerun(week+1,{}))
    if earlier_change==next_normal:
        raise AssertionError("earlier eligible input positive control has no effect")
    newcomer=dict(players[week][0],gsis_id="AUDIT_NEW_PLAYER",position="QB")
    inserted=rerun(week,{week:[*players[week],newcomer]})
    if digest(inserted)!=expected or any(p["player"]=="AUDIT_NEW_PLAYER" for p in baseline):
        raise AssertionError("new player inferred from same-week roster or labels")
    return dict(year=season,week=week,target_rows=len(baseline),eligible_point_values=sum(len(p["points"]) for p in baseline),
                eligible_probability_values=sum(len(p["probabilities"]) for p in baseline),
                model_coverage=dict(Counter(m for p in baseline for m in p["points"])),
                baseline_sha256=expected,permutation_sha256=shuffled,
                same_week_and_future_labels_mutated_sha256=same,added_new_target_to_outcomes_sha256=digest(inserted),
                next_week_unmodified_sha256=next_normal,next_week_after_prior_mutation_sha256=earlier_change)


def real_factor_check(cache,week=10):
    inputs=Inputs(cache)
    history={wk:observations(inputs.read(BOARD_REF,f"2026_w{wk:02}.json"),2026,wk) for wk in range(1,13)}
    # Preserve the workbook's explicitly later-retained target membership for this
    # forensic comparison. Only snap/yardage/attempt fields are perturbed.
    targets=list(history[week])
    probe=Observation(week,targets[0].event,"AUDIT_NEW_PLAYER","QB",targets[0].team,targets[0].opponent,{})
    def replay(weeks,permute):
        targets = weeks[week]
        rng=random.Random(20261203)
        results={}
        for method in ("OAR-DIAG-v1","opportunity-rate-exploratory-v0"):
            state=RateDiagnostic(method)
            for wk in range(1,week):
                rr=list(weeks[wk])
                if permute:
                    rng.shuffle(rr)
                state.learn_week(wk,rr)
            factors=[]
            for t in sorted([*targets,probe],key=lambda o:(o.event,o.player)):
                for cat in POSITION_CATEGORIES[t.position]:
                    e=state.player(t,cat)
                    if t.player==probe.player and e.factor is not None:
                        raise AssertionError("newcomer received a historical rate")
                    factors.append([t.event,t.player,cat,e.factor,e.peer_games,e.peer_rows,e.prior_games,e.eligible])
            defense=[[t,pos,c,e.factor,e.peer_games,e.peer_rows,e.eligible] for t in TEAMS
                     for pos,cats in POSITION_CATEGORIES.items() for c in cats if (e:=state.estimate(t,pos,c))]
            results[method]=dict(players=digest(factors),defense=digest(defense),targets=len(factors),team_rows=len(defense))
        return results
    baseline=replay(history,False)
    changed={wk: ([Observation(o.week,o.event,o.player,o.position,o.team,o.opponent,{"off_snp":9,"pass_att":1,"pass_yd":1})
                    for o in rows] if wk>=week else rows) for wk,rows in history.items()}
    if replay(changed,False)!=baseline or replay(history,True)!=baseline:
        raise AssertionError("existing player or defense replay changed under illegal time or ordering perturbation")
    return baseline


def real_snap_check(database, extension, season=2024,week=10):
    from .workload_study_snaps import joined_rows, SnapScores
    db=sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    ext=sqlite3.connect(extension.resolve().as_uri()+"?mode=ro",uri=True)
    ext.row_factory=sqlite3.Row
    games,rows,_=joined_rows(db,ext,season)
    db.close()
    ext.close()
    block={w:g for w,g in games.items() if w<=week+1}
    def replay(data,schedule):
        result=SnapScores()
        result.season(season,schedule,data)
        return result.feature_hashes
    hashes=replay(rows,block)
    changed=dict(rows)
    changed[week]={k:dict(v,snap=15,attempts=6,passing_yards=150,
                          targets=4,receptions=2,carries=2) for k,v in rows[week].items()}
    poisoned=replay(changed,block)
    reordered=replay({w:dict(reversed(list(rs.items()))) for w,rs in rows.items()},
                     {w:list(reversed(gs)) for w,gs in block.items()})
    k=f"nflverse/{season}/{week}"
    next_k=f"nflverse/{season}/{week+1}"
    if hashes!=reordered or hashes[k]!=poisoned[k] or hashes[next_k]==poisoned[next_k]:
        raise AssertionError("snap prior cutoff or positive control failed")
    return dict(week=week,season=season,feature_sha256=hashes[k],permuted_sha256=reordered[k],
                current_week_mutation_sha256=poisoned[k],following_week_sha256=hashes[next_k],
                following_week_after_prior_change_sha256=poisoned[next_k])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database",type=Path,required=True)
    parser.add_argument("--cache",type=Path,required=True)
    parser.add_argument("--receipt",type=Path,required=True)
    parser.add_argument("--extension",type=Path)
    args=parser.parse_args()
    report=dict(workload=real_workload_check(args.database),prior_rate_factors=real_factor_check(args.cache),
                scope="Fixed weekly source membership for inherited rate methods; new study generates its roster only from earlier weeks. Held-out state mutations change zero preceding feature hashes.")
    if args.extension:
        report["prior_snaps"]=real_snap_check(args.database,args.extension)
    args.receipt.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report["workload"],indent=2))
