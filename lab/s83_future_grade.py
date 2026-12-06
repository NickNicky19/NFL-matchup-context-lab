"""Append owner-local statistical grades to a witnessed Section 83 Sleeper issue."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction
from math import log
from pathlib import Path

from . import rs_source, s77_grade, s77_owner_refresh as canonical, s82_shadow_grade as terminal
from . import s83_future as future
from .evaluate import instant
from .peer_identity import team
from .selection_policy import digest,encoded
from .sources import git_blob,immutable_write

KNOWN={"over","under","push","statistical DNP","verified zero offensive snaps"}
W13_COMMIT="3aa618389f6d9f35db58b0b5bcdb7c3574420db3"
W13_DIGEST="d92f15ed4f5cb54658df28c32855cf56d2ff86e0e87561e959ff1283648c637f"
LOAD=future.load
require=future.require


def witnessed(issue_path,public_path,witness_path):
    issue=LOAD(issue_path)
    pub=LOAD(public_path);proof=LOAD(witness_path)
    binding,=[r for r in proof["files"] if r["path"].endswith("/"+public_path.name)]
    require(future.sha(public_path)==binding["sha256"] and git_blob(public_path.read_bytes())==binding["git_blob"] and
            digest(issue)==pub["issue_sha256"] and issue["registration_sha256"]==pub["registration_sha256"]==future.REG and
            digest(issue["lists"])==pub["membership_sha256"] and digest([r["offer_id"] for r in issue["cases"]])==pub["case_order_sha256"],"Changed issue, membership or readback")
    if (issue["season"],issue["week"])==(2026,13):
        require(proof["commit"]==W13_COMMIT and binding["sha256"]==W13_DIGEST,"Wrong original Week 13 witness")
    require(instant(issue["issued_at"])<=instant(proof["readback_utc"]) and all(instant(proof["readback_utc"])<instant(c["kickoff"]) for c in issue["cases"]),"Late public persistence")
    return issue,pub,proof


def outcome_rows(cases,source,clock,cache,inactive):
    outcomes={r["offer_id"]:["awaiting final",None] for r in cases}
    terminal_cases=[r for r in cases if r["game"] in source["events"]]
    if not terminal_cases:
        return outcomes,[],{}
    require(all(instant(c["kickoff"])<instant(clock) for c in terminal_cases),"Final before kickoff")
    season,week=cases[0]["season"],cases[0]["week"]
    require(season==source["season"]==2026,"Season source needs annual qualification")
    assets,data=terminal.official_snapshot(source,clock,cache)
    def records(key):
        with rs_source.records(assets[key][1],rs_source.src.LOCK[key]) as values:
            yield from values
    schedule={r["game_id"]:r for r in records(rs_source.src.SCHEDULE)}
    rows,finals,withheld=s77_grade.outcome_units(data,schedule,terminal_cases,clock,season=season,week=week)
    personnel={}
    for game,club,gsis,pos,state in data["sequence_personnel"]:
        if game in finals:
            key=game,team(club),gsis
            require(key not in personnel,"Duplicate terminal player identity")
            personnel[key]=pos,state
    roster=list(records(rs_source.src.ROLE)) if week==13 and (inactive/"w13-receipt.json").exists() else []
    for r,(state,val) in zip(terminal_cases,rows,strict=True):
        t=r["team"];key=(r["game"],t,r["gsis"])
        if r["game"] in withheld:
            result=["unresolved game identity",None]
        else:
            side=dict(team=t,opponent=r["opponent"],home=t==team(schedule[r["game"]]["home_team"]))
            dnp=terminal.inactive_evidence(inactive,roster,dict(game=side,player=r["gsis"]),clock,role=r["role"]) if roster else None
            if dnp:
                require(val is None and personnel.get(key)!=(r["role"],"observed_positive_offense"),"Official DNP conflicts with offensive use")
                result=["statistical DNP",None]
            elif state in {"over","under","push"}:
                require(type(val) is int,"Numerical grade missing")
                result=[state,val]
            elif personnel.get(key)==(r["role"],"observed_zero_offense"):
                result=["verified zero offensive snaps",None]
            else:
                result=["unknown participation or credit",None]
        outcomes[r["offer_id"]]=result
    return outcomes,finals,withheld


def preserve(prior,now):
    if prior is None:return now,[]
    require(now.keys()==prior.keys(),"Original outcome identities changed")
    held=[]
    for k,old in prior.items():
        if old[0] in KNOWN and now[k][0] not in KNOWN:
            now[k]=old;held.append(k)
    return now,held


def summary(issue,units):
    cases=issue["cases"]
    results=[]
    for group in issue["lists"]:
        members=group["first6"]
        states=[units[k][0] for k in members]
        side=group["side"];opposite="under" if side=="over" else "over"
        wins,losses=states.count(side),states.count(opposite)
        pred=dict(requested=6,filled=len(members),wins=wins,losses=losses,decided=wins+losses,
                  dnp=states.count("statistical DNP"),zero_offense=states.count("verified zero offensive snaps"),
                  push=states.count("push"),unfilled=6-len(members),unknown=sum(s not in KNOWN for s in states),
                  wins_per_requested=wins/6,decided_accuracy=(wins/(wins+losses)) if wins+losses else None,
                  completely_graded=len(members)==6 and all(s in KNOWN for s in states),
                  all_hit=len(members)==6 and wins==6)
        results.append({k:group[k] for k in ("mode","method","side","comparator","common","side_eligible")}|pred)
    scores=[]
    for m in ("contracted","earlier_prevalence","neutral","rec_shrink4"):
        for mask in ("own","matched contracted"):
            matched=[r for r in cases if r["probability_over"].get(m) is not None and (mask=="own" or r["probability_over"]["contracted"] is not None)]
            by_unit=defaultdict(list)
            for r in matched:
                state=units[r["offer_id"]][0]
                if state in ("over","under"):
                    by_unit[r["game"],r["gsis"],r["category"]].append((float(Fraction(*r["probability_over"][m])),int(state=="over")))
            weights=[(p,y,1/len(v)) for v in by_unit.values() for p,y in v]
            n=len(by_unit)
            reliability=[]
            for i in range(10):
                bucket=[(p,y,w) for p,y,w in weights if min(9,int(p*10))==i]
                if bucket:
                    w=sum(r[2] for r in bucket)
                    reliability.append(dict(bin_floor=i/10,terms=len(bucket),weight=w,predicted=sum(a*c for a,b,c in bucket)/w,observed=sum(b*c for a,b,c in bucket)/w))
            scores.append(dict(model=m,mask=mask,supported=len(matched),decided=len(weights),athlete_game_stats=n,
                               brier=sum((p-y)**2*w for p,y,w in weights)/n if n else None,
                               binary_log_loss=-sum(log(p if y else 1-p)*w for p,y,w in weights)/n if n else None,reliability=reliability))
    points=[]
    for m in ("classic","raw"):
        for mask in ("own","matched raw/classic"):
            matched=[r for r in cases if r[m] is not None and (mask=="own" or (r["classic"] is not None and r["raw"] is not None))]
            pairs=defaultdict(set)
            for r in matched:
                if units[r["offer_id"]][0] in ("over","under","push"):
                    pairs[r["game"],r["gsis"],r["category"]].add((r[m],units[r["offer_id"]][1]))
            require(all(len(x)==1 for x in pairs.values()),"Conflicting repeated target or projection")
            errors=[p-y for values in pairs.values() for p,y in values]
            points.append(dict(method=m,mask=mask,supported=len(matched),decided_targets=len(errors),
                               mae=sum(abs(e) for e in errors)/len(errors) if errors else None,
                               bias=sum(errors)/len(errors) if errors else None))
    return dict(outcomes=dict(Counter(t for t,_ in units.values())),lists=results,probability=scores,points=points)


def grade(issue_path,pub_path,witness_path,intake,cache,inactive,out):
    require(not out.resolve().is_relative_to(future.ROOT),"Private store required")
    issue,pub,proof=witnessed(issue_path,pub_path,witness_path)
    source,clock=terminal.intake(intake)
    require(instant(proof["readback_utc"])<=instant(clock),"Source read predates witness")
    out.mkdir(parents=True,exist_ok=True)
    with s77_grade.locked_folder(out):
        previous=LOAD(out/"current.json") if (out/"current.json").exists() else None
        prev=None
        if previous:
            prev=LOAD(out/"editions"/(previous["edition"]+".json.gz"))
            require(digest(prev)==previous["edition"] and prev["issue_sha256"]==pub["issue_sha256"],"Damaged earlier grade")
            require(instant(prev["observed"])<=instant(clock),"Out-of-order observation")
            if prev["observed"]==clock and prev["source_revision"]==source["revision"]:
                return prev
        units,finals,withheld=outcome_rows(issue["cases"],source,clock,cache,inactive)
        units,held=preserve(prev["units"] if prev else None,units)
        edition=dict(schema="s83-shadow-statistical-grade/1",issue_sha256=pub["issue_sha256"],source_revision=source["revision"],
                     source_sha256=future.sha(intake/"source.json"),readback_sha256=future.sha(intake/"readback.json"),
                     observed=clock,source_finals=len(source["events"]),finals=finals,withheld=withheld,prior=previous["edition"] if previous else None,
                     retained_known=len(held),units=units,summary=summary(issue,units),venue_settlements=0)
        key=digest(edition)
        future.save(out/"editions"/(key+".json.gz"),edition)
        canonical.write_pointer(out/"current.json",dict(edition=key))
        return edition


def public(grade):
    return {k:v for k,v in grade.items() if k not in {"units","finals","withheld"}}|dict(edition_sha256=digest(grade),qualified_target_finals=len(grade["finals"]),withheld_games=len(grade["withheld"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("issue","public","witness","intake","cache","inactive","output","aggregate"):
        parser.add_argument(k,type=Path)
    a=parser.parse_args()
    result=grade(a.issue,a.public,a.witness,a.intake,a.cache,a.inactive,a.output)
    immutable_write(a.aggregate,encoded(public(result)))
