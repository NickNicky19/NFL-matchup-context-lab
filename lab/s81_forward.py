"""Reopen the original prospective evidence and measure common-origin capacity without outcomes."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess

from . import s77_owner_refresh as github, s78_forward as shared, s79_forward, s79_forward_review
from . import s80_forward, selection_policy
from .evaluate import instant
from .s77_grade import hashed
from .s77_windows import CATS
from .selection_policy import digest, encoded
from .sources import immutable_write

ROOT = s79_forward.ROOT
REGISTRATIONS = {
    "reports/section79/forward-registration.json": (s79_forward.REG_COMMIT, s79_forward.REG),
    "reports/section80/registration.json": (s80_forward.REG_COMMIT, s80_forward.REG),
}
WITNESS_ROOTS = ("section79", "section80")


def read(path):
    return json.loads(path.read_bytes())


def registration_checks(out):
    receipt = out / "registration-requests.json"
    if receipt.exists():
        check_registrations(read(receipt))
        return
    records = []
    for path, (ref, expected) in REGISTRATIONS.items():
        raw, contents, trace = s80_forward.live_bytes(path, ref)
        if hashed(raw) != expected or raw != (ROOT / path).read_bytes():
            raise ValueError("Registration identity changed")
        records.append(dict(path=path, commit=ref, sha256=expected, contents=contents, raw=trace))
    check_registrations(records)
    immutable_write(receipt, encoded(records))


def check_registrations(records):
    if len(records) != len(REGISTRATIONS) or {r["path"] for r in records} != REGISTRATIONS.keys():
        raise ValueError("Missing original registration")
    for row in records:
        path, contents, raw = row["path"], row["contents"], row["raw"]
        ref, expected = REGISTRATIONS[path]
        data = (ROOT / path).read_bytes()
        if not (
            ref == row["commit"]
            and expected == row["sha256"] == hashed(data) == raw["response_sha256"] == contents["document_sha256"]
            and contents["git_blob"] == github.git_blob(data)
            and contents["url"] == f"{github.API}/contents/{path}?ref={ref}"
            and raw["url"] == f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{ref}/{path}"
            and all(x["http_status"] == 200 and instant(x["read_started"]) <= instant(x["read_completed"]) for x in (raw,contents))
        ):
            raise ValueError("Invalid registration readback")
    return [{"path":r["path"], "commit":r["commit"], "sha256":r["sha256"], "observed_at":r["raw"]["read_completed"]} for r in records]


def preflight_record(pre, requests):
    """A real board for another week is an unavailable source, even if the capture succeeded."""
    if len(requests) != 2:
        raise ValueError("Invalid source request chain")
    lookup, board = requests
    if (lookup["http_status"] != 200 or board["http_status"] != 200
        or lookup["url"] != "https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/commits?path=output%2Fdata%2Fweek.json&sha=main&per_page=1"
        or board["url"] != f"https://raw.githubusercontent.com/NickNicky19/nicks-expert-nfl-picks/{pre['board_revision']}/output/data/week.json"
        or board["response_sha256"] != pre["board_sha256"]
        or not instant(lookup["read_completed"]) <= instant(board["read_started"]) <= instant(board["read_completed"]) == instant(pre["observed_at"])
        or pre["qualified"] != ((pre["requested_season"], pre["requested_week"]) == (pre["observed_season"],pre["observed_week"]))):
        raise ValueError("Mismatched board request, identity, clock or qualification")
    if pre["qualified"]:
        raise ValueError("Matching board available; advance the registered weekly operators and obtain actual issue and witness")
    return pre


def project_availability(evidence, out):
    """Use only originally frozen sources, never a later grade, realization or source board."""
    pub = read(ROOT / "reports/section77/forward-issue.json")
    receipt = pub["observations"]["inputs"]["website-board"]
    board_bytes = gzip.decompress((evidence / "section77/forward/website-board.json.gz").read_bytes())
    if hashed(board_bytes) != receipt["sha256"]:
        raise ValueError("Changed original board")
    board = json.loads(board_bytes)
    packets = []
    for section in ("section77","section78"):
        raw = gzip.decompress((evidence / section / "forward/issued.json.gz").read_bytes())
        committed = read(ROOT / "reports" / section / "forward-issue.json")
        witness = read(ROOT / "reports" / section / "forward-witness.json")
        if hashed(raw) != committed["private_packet_sha256"] or hashed(raw) != witness.get("private_packet_sha256",witness.get("private_content_sha256")):
            raise ValueError("Changed original forecast packet")
        packets.append(json.loads(raw))
    parent, mixture = packets
    source = mixture["source"]
    ref = source["upstream_revision"]
    if ref != pub["observations"]["revision"] or board["generated_at"] != source["provider_issued_at"]:
        raise ValueError("Mixed source vintages")
    # Uses the registered model/engine hashes and reproduces published lists, athlete,
    # role, teams and kickoff for every intersecting exact term on the original board.
    s79_forward.native_view(board,ref,mixture["cases"])
    terms = selection_policy.compile_cases(board,ref)
    by_key = {(r["event"],r["player_id"],r["category"],r["book"],r["line"]): r for r in terms}
    if len(by_key) != len(terms):
        raise ValueError("Repeated source identity")
    rows = []
    for original, r in zip(parent["cases"],mixture["cases"],strict=True):
        if shared.make_case(original) != r:
            raise ValueError("Original case, offered sides or forecast input changed")
        c = by_key.get(tuple(r[k] for k in ("event","player","category","book","line")))
        quote = r["source_updated_ms"] / 1000
        if not quote <= instant(r["source_observed"]).timestamp() <= instant(parent["issued_at"]).timestamp() < instant(r["kickoff"]).timestamp():
            raise ValueError("Missing or late source term")
        raw = (r["methods"]["raw"] or {}).get("point")
        held_side = c["arms"]["full"]["margin"] if c and c["arms"]["full"]["score_gate"] else None
        rows.append(dict(case=r["offer_id"], athlete=digest(r["gsis"]), game=digest(r["game"]), category=r["category"],
                         native=c is not None,primary=bool(c and c["primary"]),gated=bool(c and all(c["top_gates"].values())),
                         timely=quote <= instant(board["generated_at"]).timestamp(),literal=raw is not None,
                         website_side=held_side if held_side in ("under","over") else None))
    if digest([r["case"] for r in rows]) != pub["case_identity_sha256"]:
        raise ValueError("Original case identities or order changed")
    immutable_write(out / "coverage-projection.json.gz", gzip.compress(encoded(rows),mtime=0))


def summarize_coverage(rows):
    if len({r["case"] for r in rows}) != len(rows):
        raise ValueError("Duplicate offer in capacity census")
    result = []
    for category in ("all", *CATS):
        group = [r for r in rows if category=="all" or r["category"]==category]
        common = [r for r in group if r["native"] and r["primary"] and r["gated"] and r["timely"] and r["literal"]]
        counts = Counter((r["website_side"] or "abstain") for r in common)
        athletes = {side:len({r["athlete"] for r in common if r["website_side"]==side}) for side in ("over","under")}
        result.append(dict(category=category,witnessed_terms=len(group),distinct_athletes=len({r["athlete"] for r in group}),
            distinct_games=len({r["game"] for r in group}),native_exact=sum(r["native"] for r in group),
            matched_primary=sum(r["primary"] for r in group),literal=sum(r["literal"] for r in group),
            native_gates=sum(r["gated"] for r in group),quote_precedes_provider_issue=sum(r["timely"] for r in group),
            common_before_side=len(common),common_athletes=len({r["athlete"] for r in common}),common_games=len({r["game"] for r in common}),
            eligible_website_over=counts["over"],eligible_website_under=counts["under"],website_abstain=counts["abstain"],
            first_six_capacity_ceiling={s:min(6,n) for s,n in athletes.items()}))
    return result


def witnessed_files(revision):
    result={}
    for section in WITNESS_ROOTS:
        root=f"releases/{section}/forward/"
        paths=subprocess.check_output(["git","-C",str(ROOT),"ls-tree","-r","--name-only",revision,"--",root],text=True).splitlines()
        commits=[p for p in paths if p.endswith("/witness.json") and len(p[len(root):].split("/"))==3]
        issues=[p for p in paths if p.endswith("/issue.json") and len(p[len(root):].split("/"))==3]
        if issues or commits:
            raise ValueError("New persisted prospective issue or witness exists; run its live grader before reporting")
        result[section]=dict(issues=0,witnessed_weeks=0,requested_slots=0,selected_slots=0,graded_decisions=0)
    return result


def replay(out):
    w13=read(out/"grade-review.json")
    proof=s79_forward_review.verify_portable(out/"grade-chains",out/"grade-review.json")
    rows=json.loads(gzip.decompress((out/"coverage-projection.json.gz").read_bytes()))
    if (any(r["gated"] and not r["primary"] or r["primary"] and not r["native"] for r in rows)
        or any(r["category"] not in CATS or r["website_side"] not in (None,"over","under") for r in rows)
        or any(type(r[k]) is not bool for r in rows for k in ("gated","primary","native","timely","literal"))):
        raise ValueError("Inconsistent coverage projection")
    if digest([r["case"] for r in rows])!=w13["cases_sha256"]:
        raise ValueError("Capacity rows have different cohort or order")
    pre=preflight_record(read(out/"week14-preflight.json"),read(out/"week14-source-requests.json"))
    if pre!=w13["prospective_preflight"]:
        raise ValueError("Wrong board preflight")
    counted=summarize_coverage(rows)
    if len(rows)!=w13["eligible_unique_offers"] or counted[0]["distinct_games"]!=w13["eligible_games"] or counted[0]["distinct_athletes"]!=w13["eligible_players"]:
        raise ValueError("Selection capacity refers to a different population")
    regs=check_registrations(read(out/"registration-requests.json"))
    return dict(schema="s81-original-issues-and-feasibility/1",qualification="W13 outcome-blind capacity audit of original terms. W14 requested board unavailable. No new forecast issue or candidate selection.",
        original_registrations=regs,requested_week=pre,registrations_and_sides="Two S79 endpoints (Brier; fixed-side Under first six) and four S80 complete-policy endpoints. Original gates retained.",
        checked_at=w13["checked_at"],canonical_lab_revision=w13["canonical_commit"],outcome_source_revision=w13["source_revision"],
        existing_w13_grade_proof=proof,existing_w13_grade_sha256=digest(w13),w13_official_completed_games=w13["source_completed_games"],
        w13_unique_eligible=w13["eligible_unique_offers"],w13_shared_outcomes=w13["shared_outcomes"],w13_completed_scope=w13["source_completed_games_in_cohort"],
        w13_earliest_kickoff=w13["earliest_kickoff"],w13_issues=[{k:r[k] for k in ("name","issue_sha256","membership_sha256","features_sha256","grade_editions","grade_sha256","known")} for r in w13["issues"]],
        requested_confirmation=witnessed_files(w13["canonical_commit"]),w13_source_board=read(ROOT/"reports/section77/forward-issue.json")["observations"]["inputs"]["website-board"]["sha256"],
        coverage_projection_sha256=hashed((out/"coverage-projection.json.gz").read_bytes()),coverage=counted,
        source_interpretation="Native terms match the exact source athlete, role, team, opponent, event, kickoff, category, full-game period, book and half-point threshold. Both offered sides are bound to the original registered source. Common requires a primary book, all native pre-direction gates, a literal provider point, and quote update by producer issuance. A matching term does not prove that a later roster update or external forecast was available at the earlier H1 cutoff.",
        w14_feasibility="Unavailable slate. No requested denominator counted. Actual qualified witnessed zero-fill slates retain their six requested slots. No Section 81 shadow issue.",
        common_future="At first qualified W14-or-later H1 board, exchange one cutoff, board and ordered offer digest before any game. A/B/C must supply original model/fit and receipt identities, exact offer, conditional action/settlement, both offered sides, source availability at or before that common cutoff, and pregame persistence. Later H2 predictions require a separately witnessed equally late reference. Unavailable among-owner comparisons remain empty.",
        annual="W14–18 provides at most five weeks. Later regular seasons require qualification of annual assets, identities and case contracts before issuance and keep the original confirmation family. New-season source qualification has no current receipt.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("project","replay"))
    parser.add_argument("evidence",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    out=args.evidence/"section81/forward"
    if args.action=="project":
        registration_checks(out)
        project_availability(args.evidence,out)
    args.output.write_bytes(encoded(replay(out)))


if __name__=="__main__":
    main()
