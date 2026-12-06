"""Reopen the witnessed Week 13 grades and the original Section 79/80 registration gates."""
import argparse
import json
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

from . import outcome_feed, s77_grade, s77_owner_refresh as source, s78_forward_grade
from . import s78_forward_grid_grade, s78_linked_grades, s79_forward_review, s81_forward
from . import s82_editorial_grade as editorial, s82_shadow_grade as publisher, sources
from .evaluate import instant
from .s78_forward import private
from .selection_policy import digest, encoded

ROOT = s77_grade.ROOT
REPORT = ROOT / "reports"
PRIOR = "7f5a93a27f72ae5728b0798953e9f5977aa0390e"
PERIOD = "releases/period-prediction-grades/2026-w13"
SEQUENCE = "releases/ranking-supplement/sequence-w13-grades"
S82 = (("publisher", "section82/capture", "publisher-issue.json", "shadow-grades/editions", publisher),
       ("editorial", "section82/editorial-shadow", "issue.json", "grades/editions", editorial))


def read(path):
    return json.loads(path.read_bytes())


def require(condition, why):
    if not condition:
        raise ValueError(why)


def run_ledgers(evidence, observation):
    """Use the existing locks, witnessed packets and distinct contracts of seven owner-local graders."""
    evidence = private(evidence)
    source.reopen_observation(observation)
    base = evidence / "section77/forward"
    fam = evidence / "section78/forward"
    pub = REPORT / "section78"
    source.local_run(base / "grade-capsule.b64", base / "owner-live", observation=observation)
    main = [fam / "issued.json.gz", pub / "forward-issue.json", pub / "forward-witness.json"]
    ledger = fam / "ledger"
    s78_forward_grade.run(*main, ledger, observation=observation)
    for model, out in (("transport", fam / "transport-grades"),
                       ("carryover", evidence / "section78/carryover/witness-bound-grades")):
        s78_linked_grades.run(fam, model, ledger, out, current_parent=True)
    s78_forward_grid_grade.run(*main, fam / "grid", pub / "forward-grid-issue.json",
                               pub / "forward-grid-witness.json", ledger, fam / "grid/grades", live=False)
    for _, path, _, _, grader in S82:
        grader.grade(evidence / path, observation, evidence / "section83/grades/asset-cache")


def verified_native(bundle):
    """Prove W13 file absence from four complete byte-verified Git trees at the freshly observed head."""
    check = read(bundle / "native-observation.json")
    require(check["scope"] == outcome_feed.weekly_path(2026, 13), "Wrong native final file")
    head_bytes = (bundle / "website-ref.json").read_bytes()
    ref = json.loads(head_bytes)
    receipt = check["readback"][0]
    require(receipt["url"] == sources.API_ROOT + "/git/ref/heads/main" and receipt["http_status"] == 200
            and receipt["response_sha256"] == s77_grade.hashed(head_bytes) and receipt["response_bytes"] == len(head_bytes)
            and ref["ref"] == "refs/heads/main" and ref["object"]["type"] == "commit"
            and ref["object"]["sha"] == check["head"] and instant(receipt["read_completed"]) <= instant(check["observed_utc"]),
            "Invalid native-source ref or capture clock")
    def offline(url):
        raise ValueError("Missing bound native Git tree: " + url)
    tree, entries, at = outcome_feed.pinned_week_index(check["head"], bundle, offline)
    require(tree == check["root_tree"] and at == check["head_utc"] and instant(at) <= instant(check["observed_utc"])
            and Path(check["scope"]).name not in entries and check["present"] is False
            and check["last_accepted"]["state"] == "FILE_ABSENT" and check["source_final_games"] == check["proposed_editions"] == 0,
            "Native source or retained final support changed; run the ordinary final graders")
    return {k:check[k] for k in ("observed_utc", "head", "root_tree", "scope", "source_final_games", "proposed_editions")} | {
        "original_absent_edition": outcome_feed.digest(outcome_feed.encode(check["last_accepted"])),
        "current_state": "File absent on the observed Website tree"}


def two_shadows(bundle, observation):
    summaries = {}
    with TemporaryDirectory() as tmp:
        for name, _, packet, folder, grader in S82:
            saved = bundle / name
            work = Path(tmp) / name
            work.mkdir()
            copy2(saved / packet, work / packet)
            packet_raw = (work / packet).read_bytes()
            expected = read(saved / "editions/current.json")["grade"]
            recorded, grade, pending = s77_grade.reopen(saved / "editions", issue_sha=grader.COMMITMENT,
                                                       input_sha=s77_grade.hashed(packet_raw))
            require(recorded == expected and not pending, "Incomplete shadow grade chain")
            old_id = grade["previous_grade_sha256"]
            target = work / folder
            target.mkdir(parents=True)
            for file in (saved / "editions").glob("*.json"):
                if file.name not in ("current.json", expected + ".json"):
                    copy2(file, target / file.name)
            before = read(target / (old_id + ".json"))
            (target / "current.json").write_bytes(encoded(dict(grade=old_id, known=before["known"], source_revision=before["source_revision"])))
            result = grader.grade(work, observation, Path(tmp) / "cache")
            require(result["grade_sha256"] == expected and (saved / "editions" / (expected + ".json")).read_bytes()
                    == (target / (expected + ".json")).read_bytes(), "New shadow edition does not reproduce")
            summaries[name] = {k:v for k,v in result.items() if k not in ("statistical_lists","metrics_scope")} | {
                "known": grade["known"], "newly_qualified": grade["known"]-before["known"],
                "distinct_supported_lists":len(grade.get("statistical_lists", []))}
    return summaries


def previous_grades(bundle, src):
    """Verify address and change counts for every intervening public early-sequence and period edition."""
    results = {}
    for name, field, parent in (("sequence","sha256","previous_grade_sha256"), ("period","revision","previous")):
        folder = bundle / name
        old = read(folder / "prior-pointer.json")[field]
        tip = read(folder / "current-pointer.json")[field]
        editions = []
        seen = set()
        key = tip
        while True:
            body = (folder / (key + ".json")).read_bytes()
            require(s77_grade.hashed(body) == key and key not in seen, "Broken public grade address or cycle")
            seen.add(key)
            d = json.loads(body)
            editions.append(d)
            if key == old:
                break
            key = d[parent]
        first, last = editions[-1], editions[0]
        require(last["source_revision"] == src["revision"], "Stale public grade")
        if name == "sequence":
            for d in editions:
                require(d["original_forecast_sha256"] == first["original_forecast_sha256"] and d["case_grades"] == first["case_grades"],
                        "Early sequence grade/forecast amendment needs case-level qualification")
            details = dict(original_issue_sha256=last["original_forecast_sha256"], states=last["outcome_states"],
                           eligible=last["eligible"],known=last["known"],games=last["qualified_final_games"])
        else:
            require(all(d["origin_sha256"] == first["origin_sha256"] and d["candidate_sha256"] == first["candidate_sha256"]
                        and not d["changed_statistical_grades"] and d["summary"] == first["summary"] for d in editions),
                    "Period case or score amendment needs qualification")
            summary = last["summary"]
            details = dict(original_issue_sha256=last["origin_sha256"],states=last["current_source_states"],
                           eligible=summary["eligible"],known=summary["known"],games=last["source_final_games"],verified_zeros=summary["zero_outcomes"])
        results[name] = details | dict(previous_checkpoint_grade_sha256=old,grade_sha256=tip,source_editions_since_checkpoint=len(editions)-1,
                                      source_observed_utc=last["observed_at"],newly_qualified=0,corrected_known=0)
    return results


def replay(bundle):
    """Portable pre-final checkpoint. A later final requires the credited-statistic source replay."""
    bundle = private(bundle)
    five = read(bundle / "five-review.json")
    checked = s79_forward_review.verify_portable(bundle / "chains", bundle / "five-review.json")
    obs = bundle / "intakes" / checked["source_revision"]
    src, at = publisher.intake(obs)
    head = source.retained_head(obs)
    require(head == five["canonical_commit"] and at == five["checked_at"] and read(obs / "readback.json")["requests"]
            == read(bundle / "chains/canonical-readback.json")["http_evidence"], "Grade readback clocks or evidence diverge")
    w14 = s81_forward.preflight_record(read(bundle / "w14.json"), read(bundle / "w14-requests.json"))
    require(w14 == five["prospective_preflight"], "W14 preflight differs")
    regs = s81_forward.check_registrations(read(bundle / "registration-requests.json"))
    census = read(bundle / "witness-census.json")
    require(census["checked_tree"] == head and set(census["sections"]) == set(s81_forward.WITNESS_ROOTS)
            and all(all(v == 0 for v in row.values()) for row in census["sections"].values()), "W14 witnessed scope changed")
    gates = {s:dict(zero | {"distinct_contributing_games":0,"fully_observed_weeks":0,
                            "finally_qualifiable_per_requested":None}) for s,zero in census["sections"].items()}
    for r in regs:
        section = Path(r["path"]).parts[1]
        original = read(ROOT / r["path"])
        gates[section].update(registration=r, primary_comparisons=len(original["primary"]),
                              support=original.get("support", original.get("coverage")), inference=original["inference"])
    old = read(bundle / "prior-five.json")
    old_by = {r["name"]:r for r in old["issues"]}
    for r in five["issues"]:
        before = old_by[r["name"]]
        require((before["packet_sha256"],before["membership_sha256"],old["cases_sha256"]) ==
                (r["packet_sha256"],r["membership_sha256"],five["cases_sha256"]), "Original packet, case order or membership changed")
        require(before["grade_sha256"] == r["previous_grade_sha256"] and before["known"] == r["known"], "Original grades changed")
    old_issues = [{**r,"newly_qualified":r["known"] - old_by[r["name"]]["known"]} for r in five["issues"]]
    return dict(schema="section83-witnessed-prospective-grades/1", canonical_main=head,source_observed_utc=at,
                official_revision=src["revision"],official_receipt_sha256=five["source_receipt_sha256"],
                official_final_games=len(src["events"]),week13_official_finals=[g for g in src["events"] if g.startswith("2026_13_")],
                hosted_grader=read(bundle/"hosted.json"),grade_readback=dict(unique_offers=checked["unique_offers"],
                unique_games=five["eligible_games"],unique_players=five["eligible_players"],eligible_original_origins=checked["issues"],
                known_unique=checked["known"],unresolved_unique=five["shared_outcomes"]["unresolved"],first_included_kickoff=five["earliest_kickoff"],
                original_case_order_sha256=five["cases_sha256"],origins=old_issues), section82_statistical_issues=two_shadows(bundle, obs),
                public_original_issues=previous_grades(bundle,src),native_week13=verified_native(bundle),
                native_source_obligations=read(bundle/"native-origins.json"), native_expanded_grader_execution={
                    k:read(bundle/(k+".json")) for k in ("expanded-a4","expanded-a5")},
                original_confirmation=gates,week14_preflight=w14,external_settlements=0,
                scope="Owner-local execution and original-order verification. Two Section 82 editions replay against the prior ledger bytes. Five earlier grade chains replay from the original membership projections. Native grading requires the registered Website final file. Independent recipient review and prospective inference remain separate.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode",required=True)
    view = sub.add_parser("replay")
    view.add_argument("bundle",type=Path)
    view.add_argument("output",type=Path)
    run = sub.add_parser("grade")
    run.add_argument("owner_evidence_root",type=Path)
    run.add_argument("observation",type=Path)
    args = parser.parse_args()
    if args.mode == "grade":
        run_ledgers(args.owner_evidence_root,args.observation)
    else:
        args.output.write_bytes(encoded(replay(args.bundle)))


if __name__ == "__main__":
    main()
