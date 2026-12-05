"""Grade the separate first-party editorial statistical issue on retained authenticated final sources."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path

from . import s77_grade, rs_source
from . import s77_owner_refresh as github
from . import s82_shadow_grade as shared
from .evaluate import instant
from .peer_identity import team
from .s78_forward import private
from .selection_policy import digest, encoded

REPORT = shared.REPORT
REGISTRATION = "8852c155cfdc3c100d93c0e89596970a322941b5c14aa055cebf72cb14d1b6ca"
COMMITMENT = "a2a3fd26fc29f16d63b5bfc47525460195c5de6eb02d580aadeff9bce56ff813"
WITNESS = "98babb9d8f344aab0949fcb61f21ab2cdc8db124bd39dab7da8ab24eada106e0"
WITNESSED_COMMIT = "c8485c799461af99947eaa4d5133abfbce8585ea"
CATEGORIES = {"pass_yd", "pass_cmp", "rush_yd", "rec_yd", "rec"}
KNOWN = {"known", "statistical DNP", "verified zero offensive snaps"}
require = shared.require


def graded_units(predictions, source, clock, cache, inactive_dir, prepared=None):
    units = [("awaiting final", None) if r["status"] == "supported" else (r["status"], None) for r in predictions]
    indices = [n for n,r in enumerate(predictions) if r["status"] == "supported" and r["event"] in source["events"]]
    if not indices:
        return units, [], []
    require(all(instant(predictions[n]["kickoff"]) < instant(clock) for n in indices), "Final before kickoff")
    assets,data=shared.official_snapshot(source,clock,cache,prepared)
    def source_rows(label):
        with rs_source.records(assets[label][1], rs_source.src.LOCK[label]) as rows:
            yield from rows
    games = {predictions[n]["event"] for n in indices}
    schedule = {}
    for r in source_rows(rs_source.src.SCHEDULE):
        if r["game_id"] in games:
            require(r["game_id"] not in schedule,"Duplicate official event")
            schedule[r["game_id"]] = r
    controls = []
    for n in indices:
        r = predictions[n]
        g = schedule.get(r["event"],{})
        sides = r["event"].split("_")
        require(len(sides)==4 and bool(g) and (team(g["away_team"]),team(g["home_team"]))==
                (team(sides[2]),team(sides[3])) and {team(r["team"]),team(r["opponent"])}==
                {team(sides[2]),team(sides[3])}, "Frozen game and official teams differ")
        require(type(r["statistical_period"]) is str and r["category"] in CATEGORIES and r["positive_offense_required"],
                "Unsupported conditional case")
        controls.append(dict(game=r["event"],event=g["espn"],kickoff=r["kickoff"],gsis=r["athlete"],
                     role=r["position"],team=team(r["team"]),opponent=team(r["opponent"]),category=r["category"],
                     line=Fraction(str(r["line"]))))
    labels, finals, withheld = s77_grade.outcome_units(data,schedule,controls,clock)
    role_roster = list(source_rows(rs_source.src.ROLE)) if (inactive_dir/"w13-receipt.json").exists() else []
    people = {(r["event"],team(r["team"]),r["gsis_id"]):r for r in data["period_player_games"] if r["event"] in finals}
    personnel = {}
    for game,club,player,position,state in data["sequence_personnel"]:
        if game not in finals:
            continue
        key=(game,team(club),player)
        require(key not in personnel, "Duplicate personnel status")
        personnel[key]=(position,state)
    inactive_hashes=set()
    for n, (_, value) in zip(indices,labels,strict=True):
        r=predictions[n]
        if r["event"] in withheld:
            units[n]=("unresolved final identity",None)
            continue
        require(r["event"] in finals, "Unbound terminal outcome")
        side=team(r["team"])
        key=(r["event"],side,r["athlete"])
        g=schedule[r["event"]]
        first=dict(player=r["athlete"],game=dict(team=side,opponent=team(r["opponent"]),home=team(g["home_team"])==side))
        evidence=shared.inactive_evidence(inactive_dir,role_roster,first,clock,role=r["position"])
        if evidence:
            require(key not in people, "Official inactivity conflicts with offensive use")
            inactive_hashes.add(evidence)
            units[n]=("statistical DNP",None)
        elif type(value) is int:
            require(r["category"] not in {"rec","pass_cmp"} or value >= 0, "Negative official count")
            units[n]=("known",value)
        elif key in people and people[key]["position"]==r["position"]:
            units[n]=("unresolved credit",None)
        elif personnel.get(key) == (r["position"],"observed_zero_offense"):
            units[n]=("verified zero offensive snaps",None)
        else:
            units[n]=("unknown participation or role",None)
    return units,finals,sorted(inactive_hashes)


def score(r, value):
    threshold=Fraction(str(r["line"]))
    index=0 if value<threshold else 2 if value>threshold else 1
    result={}
    for name,law in r["laws"].items():
        masses=tuple(map(Fraction,law))
        require(len(masses)==3 and min(masses)>=0 and sum(masses)==1, "Invalid Less/Equal/More mass")
        stats={}
        if name in r["points"] and r["points"][name] is not None:
            error=Fraction(r["points"][name])-value
            stats.update(signed_error=float(error),absolute_error=float(abs(error)),squared_error=float(error**2))
        if threshold.denominator==2:
            require(masses[1]==0, "Impossible tie mass on half-point line")
            stats["binary_brier"]=float((masses[2]-int(index==2))**2)
        else:
            require(threshold.denominator==1, "Unregistered threshold")
            stats["multiclass_sum_brier"]=float(sum((p-int(i==index))**2 for i,p in enumerate(masses)))
        stats["natural_log_loss"]=-math.log(masses[index]) if masses[index] else "Infinity"
        result[name]=stats
    if threshold.denominator == 2:
        result["neutral-reference"] = dict(binary_brier=0.25, natural_log_loss=math.log(2))
    return ("under","tie","over")[index], result


def mean_metric(values):
    if any(v=="Infinity" for v in values):
        return "Infinity"
    return math.fsum(values)/len(values)


def diagnostics(predictions, units, orders):
    cases={r["case"]:(r,x) for r,x in zip(predictions,units,strict=True)}
    require(len(cases)==len(units), "Duplicate editorial case identity")
    grouped=defaultdict(lambda:defaultdict(list))
    for r,x in cases.values():
        for name,scores in x["scores"].items():
            metrics=grouped[r["category"],name]
            for metric,v in scores.items():
                metrics[metric].append(v)
    panels=[]
    for (category,model),metrics in sorted(grouped.items()):
        panel=dict(category=category,model=model)
        for metric,vals in metrics.items():
            name={"squared_error":"mse","absolute_error":"mae","signed_error":"bias"}.get(metric,metric)
            panel[name]=mean_metric(vals)
            panel[name+"_n"]=len(vals)
        if "mse" in panel:
            panel["rmse"]=math.sqrt(panel["mse"])
        panels.append(panel)
    lists=[]
    for order in orders:
        model,side,keys=order["method"],order["statistical_side"],order["members"]
        require(order["requested"]==6 and order["unfilled"]==6-len(keys) and order["selectable_venue_slots"]==0,
                "Registered capacity or venue status changed")
        require(len(keys)<=6 and len(keys)==len(set(keys)) and
                len({cases[k][0]["athlete"] for k in keys})==len(keys),"Unbound or duplicate editorial list member")
        states=Counter()
        for key in keys:
            r,x=cases[key]
            if x["state"]!="known":
                states[x["state"]]+=1
            else:
                states["tie" if x["side"]=="tie" else "win" if x["side"]==side else "loss"]+=1
        decided=states["win"]+states["loss"]
        lists.append(dict(method=model,side=side,requested=6,filled=len(keys),unfilled=6-len(keys),states=dict(states),
                    confirmed_per_requested=states["win"]/6,decided_accuracy=states["win"]/decided if decided else None,
                    fully_decided=len(keys)==decided==6,all_hit=states["win"]==6,
                    ordered_membership_sha256=digest(keys)))
    return panels,lists


def assemble(packet, issue_hash, private_hash, src, at, observations, finals, inactive, previous=None):
    revision=digest([src["revision"],inactive])
    rows=[];carried=[]
    for i,(case,(state,actual)) in enumerate(zip(packet["predictions"],observations,strict=True)):
        key=digest(case)
        side,metrics=score(case,actual) if state=="known" else (None,{})
        row=dict(case=case["case"],case_commitment=key,state=state,actual=actual,side=side,scores=metrics,
                 qualified_at_revision=revision)
        if previous:
            old=previous["private_rows"][i]
            require(old["case_commitment"]==key and old["case"]==row["case"],"Changed frozen editorial membership")
            if old["state"] in KNOWN and state not in KNOWN:
                row=old
                carried.append(key)
        rows.append(row)
    marks=sorted(r["case_commitment"] for r in rows if r["state"] in KNOWN)
    panels,lists=diagnostics(packet["predictions"],rows,packet["statistical_orders"])
    return dict(forecast_issue_sha256=issue_hash,grade_input_sha256=private_hash,eligible=len(rows),
                source_revision=revision,official_revision=src["revision"],source_assets=src["assets"],observed_at=at,
                private_rows=rows,known=len(marks),known_case_commitments=marks,qualified_final_games=finals,
                retained_prior_known=carried,official_inactivity_receipts=inactive,score_panels=panels,
                statistical_lists=lists)


def public(grade):
    return dict(schema="section82-editorial-pregame-statistical-grade/1",
                original_issue_sha256=grade["forecast_issue_sha256"],original_private_commitment=grade["grade_input_sha256"],
                grade_sha256=digest(grade),previous_grade_sha256=grade["previous_grade_sha256"],
                source_revision=grade["official_revision"],statistical_grade_revision=grade["source_revision"],
                source_observed_utc=grade["observed_at"],original_terms=grade["eligible"],
                outcome_states=dict(Counter(r["state"] for r in grade["private_rows"])),
                qualified_final_games=len(grade["qualified_final_games"]),retained_known=len(grade["retained_prior_known"]),
                graded_model_case_laws=sum(len(set(r["scores"])-{"neutral-reference"}) for r in grade["private_rows"]),
                statistical_lists=grade["statistical_lists"],venue_picks=0,venue_settlements=0,section79_or_80_weeks=0,
                metrics_scope="Full numerical and proper scores per case and per category, including small groups, are retained in the bound owner-private grade. Public list counts concern only the frozen editorial statistical order.")


def frozen(folder):
    witness_body=(REPORT/"editorial-issue-readback.json").read_bytes()
    issue_body=(REPORT/"editorial-shadow-commitment.json").read_bytes()
    private_body=(private(folder)/"issue.json").read_bytes()
    reg_body=(REPORT/"editorial-shadow-registration.json").read_bytes()
    witness=json.loads(witness_body)
    commit=json.loads(issue_body)
    packet=json.loads(private_body)
    record,=witness["files"]
    require(sha256(witness_body).hexdigest()==WITNESS and witness["commit"]==WITNESSED_COMMIT and
            sha256(issue_body).hexdigest()==record["sha256"]==COMMITMENT and record["git_blob"]==shared.git_blob(issue_body)
            and record["path"]=="reports/section82/editorial-shadow-commitment.json"
            and sha256(reg_body).hexdigest()==packet["registration"]==commit["registration_sha256"]==REGISTRATION
            and sha256(private_body).hexdigest()==commit["private_issue_sha256"]
            and packet["probability_order"]==["less","equal","more"]
            and digest(packet["statistical_orders"])==commit["statistical_order_sha256"],"Changed original editorial issue")
    require(instant(packet["issued_at"])<=instant(witness["readback_utc"])<instant(commit["earliest_kickoff"])
            and commit["issued_utc"]==packet["issued_at"] and len(packet["predictions"])==commit["source_terms"]==23
            and all(instant(r["kickoff"])>=instant(commit["earliest_kickoff"]) and not r["venue_sides"] and
                    r["statistical_period"]=="full-game" for r in packet["predictions"])
            and sum(r["status"]=="supported" for r in packet["predictions"])==commit["forecast_terms"]==20,
            "Invalid editorial issue clock or population")
    return packet,commit,witness


def grade(folder,directory,cache,trace=None,prepared=None):
    packet,commit,witness=frozen(folder)
    source,at=shared.intake(directory,trace)
    require(instant(witness["readback_utc"])<=instant(at),"Source observation predates editorial witness")
    out=private(folder)/"grades"
    observations,finals,inactives=graded_units(packet["predictions"],source,at,cache,out/"inactives",prepared)
    private_hash=commit["private_issue_sha256"]
    with s77_grade.locked_folder(out/"lock"):
        _,old,_=s77_grade.reopen(out/"editions",issue_sha=COMMITMENT,input_sha=private_hash)
        result=assemble(packet,COMMITMENT,private_hash,source,at,observations,finals,inactives,old)
        saved=s77_grade.persist(out/"editions",result,issue_sha=COMMITMENT,input_sha=private_hash)
    return public(saved)


def observe(folder,cache,*,resolved=None,prepared=None):
    directory,trace=shared.persist_intake(folder/"grades",resolved or github.resolve(github.fetch))
    return grade(folder,directory,cache,trace,prepared)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("cache",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--intake",type=Path,help="Replay a retained, authenticated source edition")
    a=p.parse_args()
    result=grade(a.folder,a.intake,a.cache) if a.intake else observe(a.folder,a.cache)
    a.output.write_bytes(encoded(result))


if __name__=="__main__":
    main()
