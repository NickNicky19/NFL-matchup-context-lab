"""Reopen the recorded Section 82 operations evidence with no API, fit, or grading credentials."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from . import s79_forward_review, s81_forward, s81a_capture
from .selection_policy import encoded

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def forward(folder):
    regs = s81_forward.check_registrations(read(folder / "registration-requests.json"))
    pre = s81_forward.preflight_record(read(folder / "week14-preflight.json"), read(folder / "week14-source-requests.json"))
    grade = read(folder / "grade-review.json")
    proof = s79_forward_review.verify_portable(folder / "grade-chains", folder / "grade-review.json")
    require(proof == read(folder / "grade-proof.json") and grade["prospective_preflight"] == pre, "Grade scope or preflight changed")
    census = read(folder / "forward-witness-census.json")
    require(census["checked_tree"] == grade["canonical_commit"], "Different witness tree from grade source")
    require(set(census["sections"]) == {"section79", "section80"} and all(
        all(n == 0 for n in row.values()) for row in census["sections"].values()), "A later issue requires separate grading")
    initial = ROOT / "reports/section81a/capture-current.json"
    first = read(initial)
    last = read(folder / "observed-venue-coverage.json")
    signature = s81a_capture.coverage_signature(first)
    ledger = ROOT / "releases/section81a/venue-coverage" / first["origin"] / (signature + ".json")
    require(ledger.read_bytes() == initial.read_bytes() and s81a_capture.coverage_signature(last) == signature
            and last["board_sha256"] == pre["board_sha256"] and last["inspected_at"] == pre["observed_at"]
            and first["origin"] == pre["board_revision"] and s81a_capture.timestamp(first["inspected_at"]) <
            s81a_capture.timestamp(last["inspected_at"]), "Original board or venue ledger changed")
    other = {}
    period_path = ROOT / "releases/period-prediction-grades/2026-w13/current.json"
    period = read(period_path)
    sequence_pointer = ROOT / "releases/ranking-supplement/sequence-w13-grades/current.json"
    sequence_path = sequence_pointer.parent / (read(sequence_pointer)["sha256"] + ".json")
    sequence = read(sequence_path)
    require(sequence_path.stem == digest(sequence_path) and
            period["source_revision"] == sequence["source_revision"] == grade["source_revision"],
            "The retained period and sequence grades use a different official outcome edition")
    for key, path, row in (("period", period_path, period), ("sequence", sequence_path, sequence)):
        other[key] = dict(eligible=row["eligible"], known=row["known"], originally_observed_at=row["observed_at"],
                          receipt_sha256=digest(path), source=path.relative_to(ROOT).as_posix(),
                          graded_games=period["distinct_graded_games"] if key == "period" else len(sequence["qualified_final_games"]),
                          verified_venue_settlements=period["venue_graded"] if key == "period" else sequence["venue_settlements_verified"])
    return dict(registrations=regs, requested_week=pre, confirmation_census=census, grade_reopened_utc=grade["checked_at"],
                coverage_observation=dict(first_utc=first["inspected_at"], reopened_utc=last["inspected_at"],
                    state_sha256=signature, first_file_sha256=digest(ledger), ledger=ledger.relative_to(ROOT).as_posix(),
                    board_terms=last["board_terms"], observed_terms=last["observed_statistical_offers"],
                    qualified_prizepicks=last["qualified_prizepicks_offers"], market_size=last["market_size"]),
                official_source_revision=grade["source_revision"], official_source_receipt=grade["source_receipt_sha256"],
                all_source_terminal_games=grade["source_completed_games"], cohort_terminal_games=grade["source_completed_games_in_cohort"],
                earlier_separate_grades=other, original_issues=grade["issues"], unique_offers=proof["unique_offers"], distinct_games=grade["eligible_games"],
                distinct_players=grade["eligible_players"], shared_outcomes=grade["shared_outcomes"],
                earliest_kickoff=grade["earliest_kickoff"], case_identity_sha256=grade["cases_sha256"])


def fits(folder):
    record = read(folder / "fit-coordination.json")
    stat = read(folder / "canonical-fit-state.json")
    gate = read(ROOT / "reports/section81/fit-authority.json")
    pre = read(ROOT / "reports/section81/fit-preflight.json")
    result = []
    for proposed, key, counter in [("receiving-yardage-residual-ridge-proposal-v1", "ridge", "joint_known"),
                                   ("proposed-reception-provider-error-calibration-v1", "reception_calibration", "positive_use_decisive")]:
        row = gate["fits"][proposed]
        binding, = [b for b in gate["source_proposals_and_prior_review"] if b["sha256"] == row["proposal_sha256"]]
        require(digest(ROOT / binding["path"]) == pre["proposal_sha256"][key] == row["proposal_sha256"] and
                row["owner_authorized"] and row["c_clearance"] is None and row["equivalent_saved_artifact"] is None and
                stat["artifacts_present"][proposed] == [] and row["charged_fits"] == 0 and row["fit_budget"] == 1,
                "New evidence requires separate fit or reuse review")
        result.append(dict(id=proposed, revision=binding["revision"], proposal_sha256=row["proposal_sha256"],
                           input_counts={k:pre[key][k][counter] for k in ("train","diagnostic","historical_replication")},
                           owner_authorized_utc=gate["owner_approved_at"], fit_budget=row["fit_budget"], charged_fits=0,
                           canonical_artifacts=stat["artifacts_present"][proposed], c_disposition=None,
                           next_action="C owner to verify private equivalent or clear the exact single fit."))
    latest = max(record["comments"], key=lambda r:r["updated"])
    expected = gate["coordination"]["issue_1_records"][-1]
    require(latest["id"] == expected["id"] and latest["body_sha256"] == expected["body_sha256"], "New coordination requires separate review")
    return dict(proposals=result, checked_at=record["checked_at"], latest_request=latest, issue_comments=len(record["comments"]),
                c_branch_heads=len(record["C_branches"]), c_unreviewed_private_inventory=True, public_c_main=record["C_main"],
                latest_public_c_review=record["latest_prs"][0], newer_branch_heads=record["C_recent_branches"],
                reviewed_c_trees=record["C_tree_inspections"], owner_drive_search=record["drive"],
                owner_ledger_checked_at=stat["checked_at"], new_candidate="The fixed QB volume uncertainty test did not qualify for advancement. The earlier comparable-opponent playcalling adjustment also failed its side-specific first-six comparisons.")


def scheduled(folder):
    network = read(folder / "hosted-receipts.json")
    latest = read(folder / "latest-writer.json")
    history = read(folder / "schedule-history.json")
    writer, verifier = network["writer"], network["verifier"]
    same_head = read(folder / "same-head-runs.json")
    for workflow, run in (("research", writer), ("verify-refresh", verifier)):
        matches = same_head[workflow]
        require(len(matches) == 1 and all(run[k] == v for k,v in matches[0].items()),
                "Ambiguous writer/follower pairing on checked-out revision")
    secret_check = read(folder / "hosted-secret-capability.json")
    require(secret_check["http_status"] == 403 and not secret_check["write_attempted"],
            "Hosted-secret capability changed; reassess the owner-local path")
    require(len(history) == network["schedule_runs"] and history[0] == writer and
            writer["event"] == "schedule" and writer["head_branch"] == "main" and writer["conclusion"] == "failure"
            and writer["head_sha"] == latest["headSha"] and all(network["ancestry"].values()), "Wrong writer or revision")
    require(verifier["event"] == "workflow_run" and verifier["conclusion"] == "skipped" and
            writer["head_sha"] == verifier["head_sha"] and not network["verifier_artifacts"] and not network["writer_artifacts"],
            "Later verifier evidence requires a new receipt")
    steps = [s for j in network["jobs"] for s in j["steps"]]
    require([s for s in steps if s["conclusion"] == "failure"] == [network["failed"]]
            and "Unbound source observation in the venue coverage ledger" in network["failed_step_error"],
            "Failed-step evidence differs")
    af = folder / "prior-accepted-verifier.zip"
    accepted = network["prior_accepted"]
    with ZipFile(af) as z:
        require(z.namelist() == ["refresh-receipt.json"], "Unexpected verifier members")
        body = z.read("refresh-receipt.json")
    receipt = json.loads(body)
    require(accepted["artifact"]["digest"] == "sha256:" + digest(af) and
            accepted["receipt_json_sha256"] == sha256(body).hexdigest() and receipt["event"] == "schedule" and
            receipt["pages_commit"] == accepted["pages"] and receipt["run"] == accepted["writer"], "Prior verifier mismatch")
    for path, info in network["source_readback"].items():
        local = folder / ("pages-" + path.replace("/", "-"))
        require(digest(local) == info["sha256"], "Live Pages bytes changed in archived readback")
    current = read(folder / "pages-data-status.json")
    require(all(current[k] == v for k,v in network["deployed_status"].items()) and
            network["superseding"]["status"] == "built", "Superseding release readback mismatch")
    return dict(checked_at=network["checked_at"], history_count=len(history), filter=network["filter"],
                writer=writer, verifier=verifier, failed_step=network["failed"], failed_log_line=network["failed_step_error"],
                failed_logs_archive_sha256=network["failed_logs_sha256"], ancestry=network["ancestry"],
                writer_artifacts=network["writer_artifacts"], verifier_artifacts=network["verifier_artifacts"],
                observed_steps=[s for s in steps if s["number"] in (7,12,19,23,24,25,26)],
                unchanged_research_release_at_check=network["superseding"], live_fields=network["deployed_status"],
                live_served_readbacks=network["source_readback"], earlier_accepted=accepted,
                same_head_runs=same_head, hosted_grading_capability=secret_check)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("private", type=Path, help="Archived operations directory")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    result = dict(schema="section82-operations/1", forward=forward(args.private), fits=fits(args.private),
                  scheduled=scheduled(args.private))
    args.output.write_bytes(encoded(result))


if __name__ == "__main__":
    main()
