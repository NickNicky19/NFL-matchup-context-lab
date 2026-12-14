"""Explicit projections of registered public reports for the comparative history browser."""

from pathlib import Path

from . import s77_grade
from .evaluate import instant
from .s77_site import interval
from .s78_site import comparison, projection


def ratios(row):
    wins, losses = row.get("wins"), row.get("losses")
    if wins is not None and losses is not None and wins + losses:
        row["observed_hit"] = wins/(wins+losses)
    if row.get("eligible") and "supported" in row:
        row["coverage"] = row["supported"]/row["eligible"]
    return row


def put_grid(read, emit):
    summary_name = "grid-results.json"
    summary = read(summary_name)
    for name in ["grid-panels.ndjson.gz", "grid-weekly.ndjson.gz"]:
        for raw in read(name):
            row = ratios(projection(raw))
            for source_name, mappings in [
                ("matched_all", {"n":"n_all", "baseline_brier":"matched_all_brier", "delta_brier":"delta_brier_all"}),
                ("matched_player", {"n":"n_player","delta_brier":"delta_brier_player"}),
                ("matched_provider", {"n":"n_provider","baseline_mae":"matched_provider_mae","delta_mae":"delta_mae_provider"}),
            ]:
                s=raw.get(source_name, {})
                row.update({dest:s[key] for key,dest in mappings.items() if s.get(key) is not None})
            emit("history_interactions", name, {"season":2026, **row})
    name="grid-pairs.ndjson.gz"
    for raw in read(name):
        emit("history_axes",name,dict(projection(raw),season=2026,matched=raw["n"]))
    name="grid-components.ndjson.gz"
    for raw in read(name):
        emit("history_components", name, dict(ratios(projection(raw)), method=raw["component"], season=2026))
    name="grid-stability.ndjson.gz"
    for raw in read(name):
        r=projection(raw)
        if raw["candidate_brier"] is not None:
            r["binary_brier"]=raw["candidate_brier"]
        emit("history_stability",name,dict(r,role_group=raw["snap_change"],season=2026))
    name="grid-bands.ndjson.gz"
    rules={"player_exact":"player","defense_comparable":"defense","mixed":"mixed",
           "defense_same_role":"same_role","production_allowance_mean":"production_mean",
           "literal_provider":"provider","provider_mixed_agreement":"agreement","provider_dispersion_gate":"dispersion"}
    for group in read(name):
        base=projection(group)
        for band, vector in zip(summary["band_order"], group["cells"], strict=True):
            cell=dict(zip(summary["band_columns"],vector,strict=True))
            # Empty cells remain in the downloadable file. Every complete window including an
            # empty one is represented independently in the full interaction matrix.
            if cell["eligible"]==0:
                continue
            row={k:cell[k] for k in ("eligible","known","dnp","unknown","actual_over","actual_under")}
            for rule,prefix in rules.items():
                for field in ("decided","wins"):
                    row[f"{prefix}_{field}"]=cell[f"{rule}_{field}"]
            left,right=(band.split("/") if "/" in band else (band,band))
            emit("history_matchups",name,dict(base,**row,player_band=left,defense_band=right,season=2026))
    for raw in summary["primary"]:
        r=projection(raw)
        for block,prefix in [("game_block","game"),("week_block","week")]:
            bounds=raw.get(block) or {}
            interval(r,bounds.get("family95"),"family_"+prefix+"_low","family_"+prefix+"_high")
            interval(r,bounds.get("marginal95"),"ci_low" if prefix=="game" else "week_ci_low",
                     "ci_high" if prefix=="game" else "week_ci_high")
        emit("history_grid_contrasts",summary_name,dict(r,reference="All earlier player and defense history",
             value=raw["binary_brier_candidate"],reference_value=raw["binary_brier_baseline"],metric="Binary Over Brier", season=2026))


def add_mixture_weights(raw):
    row=projection(raw)
    method = row.get("method","")
    window, sep, fraction = method.partition("-p")
    if sep and fraction in {"000","025","050","075","100"}:
        row["window"] = "All earlier weeks" if window=="all" else "Eight earlier calendar weeks"
        row["player_weight"] = int(fraction)/100
        row["defense_weight"] = 1-row["player_weight"]
    return row


def mixtures(read, emit):
    for stem, table in [("panels","history_mixtures"),("ranked","history_top_picks"),("reliability","history_confidence")]:
        name=f"mixtures-{stem}.ndjson.gz"
        for raw in read(name):
            if raw["week"] and raw["category"]!="all":
                continue
            if table=="history_confidence" and raw["week"]:
                continue
            r=add_mixture_weights(raw)
            if table=="history_confidence":
                r["group"]=raw["kind"]
                r["scored"]=raw["known"]
                interval(r,raw["game_95"])
                interval(r,raw["week_95"],"week_ci_low","week_ci_high")
            emit(table,name,dict(r,season=2026))
    name="mixtures-side-support.json"
    sides=read(name)
    for table, group in [("history_mixtures","ordinary"),("history_top_picks","weekly_ranks")]:
        for raw in sides[group]:
            r=add_mixture_weights(raw)
            emit(table,name,dict(r,season=2026,cohort="Both side multipliers reported by source"))
    name="mixtures-pairs.json"
    pairs=read(name)
    for r in pairs["comparisons"]:
        row=comparison(r)
        emit("history_mixture_contrasts",name,dict(row,season=2026,value=r.get("candidate_mean"),
            reference_value=r.get("baseline_mean"),difference=r.get("delta"), comparison="Primary family" if r.get("primary") else "Exploratory matched contrast"))
    for r in pairs["rank_wins_per_scheduled_slot"]:
        row=comparison(r)
        emit("history_mixture_contrasts",name,dict(row,season=2026,metric="Wins per scheduled slot",
            value=r.get("candidate_wins_per_slot"),reference_value=r.get("baseline_wins_per_slot"),difference=r.get("delta"),comparison="Same-capacity ranked selections"))
    name="mixtures-portfolios.json"
    for r in read(name)["panels"]:
        a=r["aggregate"]
        emit("history_portfolios", name,dict(season=2026,mask=r["mask"],method=r["method"],policy=r["policy"],
             portfolio=r["policy"],schedule=r["schedule"],side=r["side"],entries=a["entries"],tickets_won=a.get("all_hit",0),
             tickets_lost=a.get("guaranteed_loss",0),tickets_unresolved=a.get("unresolved",0),unfilled=a.get("unfilled",0),
             unfilled_entries=a.get("unfilled_entries",0),
             distinct_winning_memberships=r["distinct_winning_memberships"],weeks_with_a_hit=r["weeks_with_hit"]))


def seasons(read, emit):
    name="carryover-results.json"
    d=read(name)
    for raw in d["summary"]+d["subgroups"]:
        r=projection(raw)
        r.pop("reason",None)  # numerical missing count here, textual blocker in the contracts record
        r.update(known=raw["decided"],unknown=raw["missing"],dnp=raw["statistical_dnp"],zero_mass=raw["zero_mass_events"],
                 losses=raw["decisions"]-raw["hits"],over_wins=raw["over_hits"],under_wins=raw["under_hits"],
                 points_scored=raw["numeric_graded"],probabilities_scored=raw["probability_graded"],
                 over_issued=raw["overs"],under_issued=raw["unders"])
        method,season=raw["method"],raw["season"]
        if method=="current" or method=="league":
            history=str(season)
        elif method=="last_only":
            history=str(season-1)
        elif method=="long_all":
            history=f"2017–{season} (available seasons)"
        elif method.rpartition("_")[2] in {"1","2","3"}:
            history=f"{season-int(method.rpartition('_')[2])}–{season}"
        else:
            history="External forecast" if method=="provider" else "Constant reference"
        emit("history_seasons",name,dict(r,history_seasons=history,role_group=raw.get("subgroup","All eligible players")))
    for raw in read("carryover-depth-results.json")["pairs"]:
        r=comparison(raw)
        interval(r,raw["adjusted_game"],"family_game_low","family_game_high")
        interval(r,raw["adjusted_week"],"family_week_low","family_week_high")
        emit("history_prior_contrasts","carryover-depth-results.json",dict(r,value=raw.get("method_value"),reference_value=raw.get("baseline_value"),comparison="Differing numbers of prior seasons"))
    for raw in d["pairs"]:
        r=comparison(raw)
        emit("history_prior_contrasts",name,dict(r,value=raw.get("method_value"),reference_value=raw.get("baseline_value")))
    for r in d["contracts"]:
        emit("history_contracts",name,dict(projection(r),objective="Original external offer and scoring contract"))
    name="expanded-grid.ndjson.gz"
    for r in read(name):
        emit("history_football_grid",name,dict(comparison(r),cohort="Credited statistical targets",points_scored=r["numerical_matched"],scored=r["matched"]))


def confirmed_rows(issue, witness, grade):
    observed = witness["observed_at"]
    if not (issue["private_packet_sha256"] == witness["private_packet_sha256"]
            and issue["case_identity_sha256"] == witness["case_identity_sha256"]
            and issue["issued_at"] == witness["issued_at"]
            and instant(issue["issued_at"]) <= instant(observed) < instant(witness["first_kickoff"])):
        raise ValueError("Source issue differs from its original pregame witness")
    total = issue.get("case_count", issue.get("eligible"))
    if (grade["eligible"] != total or grade["known"] > total
            or grade["case_identity_sha256"] != issue["case_identity_sha256"]
            or grade["grade_input_sha256"] != issue["private_packet_sha256"]
            or grade["forecast_issue_sha256"] != witness["public_sha256"]):
        raise ValueError("Grade differs from its witnessed issue")
    base = dict(season=issue["season"], week=issue["week"], issued_at=issue["issued_at"],
                witnessed_at=observed, first_kickoff=witness["first_kickoff"],
                issue_hash=issue["private_packet_sha256"], witness_commit=witness["commit"],
                cohort=issue["id"], observed_at=grade["observed_at"], source_revision=grade["source_revision"],
                status="Witnessed prospective")
    for r in issue.get("coverage",[]):
        yield "issue", dict(base, method=r.get("model",r.get("arm")), eligible=total, supported=r["supported"],
                            over=r.get("over",0), under=r.get("under",0),
                            abstentions=total-r.get("over",0)-r.get("under",0), objective="Issued ordinary directions")
    for raw in grade["ordinary"]:
        r = projection(raw)
        if "outcomes" in raw:
            states=raw["outcomes"]
            r.update(known=sum(states.get(state,0) for state in ("over","under","push")),
                     unknown=states.get("unresolved",0), dnp=states.get("dnp",0),
                     wins=raw["correct"], losses=raw["incorrect"], scored=raw["decided_with_probability"],
                     binary_brier=raw["binary_over_brier"], bias=raw["signed_bias"])
        else:
            r.update(dnp=raw["statistical_dnp"], bias=raw["signed_bias"],
                     scored=raw["known_decisions_with_forecast"])
        yield "grade", {**base, **r, "method":raw["model"], "category":raw.get("category","all"), "objective":"Statistical grades"}
    for r in grade["lists"]:
        states = r.get("results", r)
        selected = r["filled"] if "filled" in r else r["selected"]
        yield "grade", dict(base, method=r["model"], side=r["side"], capacity=r["capacity"], selected=selected,
                 unfilled=r["unfilled"], wins=states.get("win",0), losses=states.get("loss",0), pushes=states.get("push",0),
                 dnp=states.get("dnp",0), unknown=states.get("unresolved",0), objective="Frozen selection list",
                 ordered_hash=r.get("ordered_membership_sha256",r.get("membership_sha256")), conclusion=r["ticket"])
    contrasts = grade["primary"] if "primary" in grade else grade["paired"]
    for r in contrasts:
        row=dict(base, method=r.get("candidate",r.get("challenger")), reference=r["reference"], metric=r["metric"],
                 supported=r["common_available"], matched=r["decided"], value=r.get("candidate_score",r.get("challenger_score")),
                 reference_value=r["reference_score"], difference=r.get("delta",r.get("paired_difference")), objective="Matched prospective comparison")
        interval(row,r.get("game_interval_975"))
        interval(row,r.get("week_interval_975",r.get("week_interval")),"week_ci_low","week_ci_high")
        yield "grade",row


def upcoming_grid(read, emit):
    issue=read("forward-grid-issue.json")
    witness=read("forward-grid-witness.json")
    if (issue["case_identity_sha256"] != witness["case_identity_sha256"] or
            issue["private_packet_sha256"] != witness["private_packet_sha256"] or
            issue["issued_at"] != witness["issued_at"] or
            not instant(issue["issued_at"]) <= instant(witness["observed_at"]) < instant(issue["cohort_first_kickoff"])):
        raise ValueError("Prospective grid does not match its pregame witness")
    grade=read("forward-grid-grade.json")
    if (grade["forecast_issue_sha256"] != witness["public_sha256"] or
            grade["grade_input_sha256"] != issue["features_sha256"] or
            witness["feature_array_sha256"] != issue["features_sha256"] or
            grade["eligible"] != issue["case_count"] or grade["designs"] != issue["designs"]):
        raise ValueError("Prospective grid grade differs from witnessed original")
    emit("history_confirmation", "forward-grid-grade.json", dict(
        season=issue["season"],week=issue["week"],category="all",objective="Statistical grades",
        cohort=issue["id"],eligible=grade["eligible"],known=grade["known"],
        unknown=grade["outcome_mask"].get("unresolved",0),dnp=grade["outcome_mask"].get("dnp",0),
        source_revision=grade["source_revision"],observed_at=grade["observed_at"],
        issued_at=issue["issued_at"],witnessed_at=witness["observed_at"],witness_commit=witness["commit"],
        status="Witnessed prospective"))
    name="forward-grid-support.ndjson.gz"
    for r in read(name):
        emit("history_future_grid", name, dict(season=issue["season"], week=issue["week"], category=r["category"],
            clock=r["clock"], player_window=r["player_length"] or "all", defense_window=r["defense_length"] or "all",
            eligible=r["eligible"], player_available=r["player"], defense_available=r["defense"],
            comparable_available=r["comparable_defense"], supported=r["common_expected_workload"],
            common_same_role=r["common_same_role"], issued_at=issue["issued_at"], witnessed_at=witness["observed_at"],
            witness_commit=witness["commit"],cohort=issue["id"],status="Witnessed prospective"))


def prospective(read, emit):
    for prefix in ("forward","transport","carryover"):
        issue_name="carryover-commitment.json" if prefix=="carryover" else prefix+"-issue.json"
        grade_name=prefix+"-grade.json"
        issue=read(issue_name)
        witness=read(prefix+"-witness.json")
        grade=read(grade_name)
        if prefix=="carryover":
            parent=read("forward-issue.json")
            if parent["case_identity_sha256"] != issue["case_identity_sha256"]:
                raise ValueError("Carryover evidence lacks the parent cohort binding")
            issue.update(id=read("carryover-forward-registration.json")["id"],season=parent["season"],week=parent["week"])
        for kind,row in confirmed_rows(issue,witness,grade):
            emit("history_confirmation",issue_name if kind=="issue" else grade_name,row)


def ongoing_editions(root, read, emit):
    """Read append-only public weekly issues with complete pregame witnesses and qualified grade pointers."""
    for issue_path in sorted(root.glob("*/*/issue.json")):
        folder=issue_path.parent
        prefix=Path("releases/section78/forward")/folder.relative_to(root)
        issue_name=(prefix/"issue.json").as_posix()
        issue=read(issue_name)
        witness=read((prefix/"witness.json").as_posix())
        if not (str(issue["season"])==folder.parent.name and folder.name in {f'w{issue["week"]}',f'w{issue["week"]:02d}'}
                and s77_grade.hashed(issue_path.read_bytes())==witness["public_sha256"]
                and issue["private_packet_sha256"]==witness["private_packet_sha256"]
                and issue["case_identity_sha256"]==witness["case_identity_sha256"]
                and instant(issue["issued_at"])<=instant(witness["observed_at"])<instant(witness["first_kickoff"])):
            raise ValueError("Changed future issue, clock or witness")
        grades=folder/"grades"
        if not (grades/"current.json").exists():
            for raw in issue["coverage"]:
                emit("history_confirmation",issue_name,dict(
                    projection(raw),season=issue["season"],week=issue["week"],cohort=issue["id"],
                    method=raw["model"],status="Witnessed prospective",objective="Issued ordinary directions",
                    first_kickoff=witness["first_kickoff"],issued_at=issue["issued_at"],witnessed_at=witness["observed_at"],
                    witness_commit=witness["commit"]))
            continue
        # Owner-only ledgers withhold per-case commitments. Verify the public
        # projection by its exact bytes and link it to the prior private digest.
        import json
        body = (grades / "current.json").read_bytes()
        grade = json.loads(body)
        if "private_grade_sha256" in grade:
            sha = s77_grade.hashed(body)
            if not (grades/(sha+".json")).is_file() or (grades/(sha+".json")).read_bytes()!=body:
                raise ValueError("Missing immutable aggregate")
            previous = grade.get("previous_grade_sha256")
            if previous:
                prior = [v for f in grades.glob("?"*64 + ".json")
                         if (v:=json.loads(f.read_bytes())).get("private_grade_sha256")==previous
                         and f.stem == s77_grade.hashed(f.read_bytes())]
                if (len(prior)!=1 or prior[0]["forecast_issue_sha256"]!=witness["public_sha256"]
                        or prior[0]["known"]>grade["known"] or instant(prior[0]["observed_at"])>instant(grade["observed_at"])):
                    raise ValueError("Broken prior public grade")
        else:
            sha, grade, dangling=s77_grade.reopen(grades,issue_sha=witness["public_sha256"],input_sha=issue["private_packet_sha256"])
            if not sha or dangling:
                raise ValueError("Incomplete public grade pointer")
        name=(prefix/"grades"/(sha+".json")).as_posix()
        if grade!=read(name):
            raise ValueError("Public grade changed during publication")
        for kind,row in confirmed_rows(issue,witness,grade):
            emit("history_confirmation",issue_name if kind=="issue" else name,row)


def extract(read, emit):
    put_grid(read,emit)
    mixtures(read,emit)
    seasons(read,emit)
    prospective(read,emit)
    upcoming_grid(read,emit)
