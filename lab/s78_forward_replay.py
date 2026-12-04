"""Offline W13 reproduction from the authorized minimal S77 packet and authenticated source projections."""

import argparse
import gzip
import json
from pathlib import Path

from . import s77_owner_refresh as source, s77_grade as grade
from .evaluate import instant
from .s78_forward import ROOT, REPORT, freeze, private, read_w13, verified_issue
from .s78_forward_grade import authenticate_documents, score
from .selection_policy import digest, encoded


def replay(parent, evidence):
    original, previous = read_w13(private(parent))
    published = REPORT / "forward-issue.json"
    witness = REPORT / "forward-witness.json"
    authenticate_documents(published, witness)
    packet, public, w = verified_issue(evidence / "issued.json.gz", published, witness)
    schedule = json.loads((evidence / "schedule-projection.json").read_bytes())
    schedule_receipt = json.loads(
        (evidence / "espn-scoreboard.receipt.json").read_bytes()
    )
    reg_readback = json.loads((evidence / "registration-readback.json").read_bytes())
    original_witness = json.loads(
        (ROOT / "reports/section77/forward-witness.json").read_bytes()
    )
    if (
        digest(schedule) != public["schedule_projection_sha256"]
        or schedule_receipt != public["schedule_receipt"]
        or not instant(reg_readback["read_completed"]) <= instant(packet["issued_at"])
        or public["source"]["source_witness_sha256"] != grade.WITNESS_SHA
        or public["source"]["publication_sha256"] != grade.ISSUE_SHA
        or public["source"]["case_identity_sha256"] != previous["case_identity_sha256"]
        or public["source"]["observed_at"] != original_witness["observed_utc"]
        or public["source"]["upstream_issued_at"] != original["issued_at"]
        or public["source"]["parent_source_lock_sha256"]
        != original["source_lock_sha256"]
    ):
        raise ValueError("Unverified weekly source projection or timing")
    regenerated, republic = freeze(
        original["cases"],
        public["source"],
        schedule,
        schedule_receipt,
        packet["issued_at"],
        2026,
        13,
    )
    if (
        encoded(regenerated) != encoded(packet)
        or encoded(republic) != published.read_bytes()
    ):
        raise ValueError("Rebuilt forecasts or memberships differ from original")
    captured = json.loads((REPORT / "forward-grade.json").read_bytes())
    revision = captured["source_revision"]
    drv = evidence / "ledger" / "intakes" / revision
    src = source.validate_source(
        json.loads((drv / "pointer.json").read_bytes()),
        (drv / "source.json").read_bytes(),
    )
    at = captured["observed_at"]
    if (
        any(instant(r["updated_at"]) > instant(at) for r in src["assets"].values())
        or not instant(w["observed_at"])
        <= instant(at)
        < instant(public["cohort_first_kickoff"])
        or set(src["events"]) & {r["game"] for r in packet["cases"]}
    ):
        raise ValueError(
            "Prefinal replay cannot establish an empty qualified final population"
        )
    summary, labels = score(
        regenerated,
        republic,
        [("unresolved", None)] * len(packet["cases"]),
        [],
        {},
        src,
        at,
    )
    if summary | {"previous_grade_sha256": None} != captured:
        raise ValueError("Replayed first-grade eligibility or scores changed")
    private_labels = (
        evidence / "ledger" / "labels" / (summary["labels_sha256"] + ".json.gz")
    )
    if encoded(labels) != gzip.decompress(private_labels.read_bytes()):
        raise ValueError("Original private statistical labels changed")
    return dict(
        cases=len(packet["cases"]),
        methods=len(public["coverage"]),
        ordered_lists=len(packet["lists"]),
        public_issue_sha256=digest(republic),
        ordered_membership_sha256=digest(regenerated["lists"]),
        public_witness_sha256=grade.hashed(witness.read_bytes()),
        first_grade_sha256=digest(captured),
        known=captured["known"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.parent, args.evidence), sort_keys=True))
