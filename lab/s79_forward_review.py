"""Read back five original prospective issues and their append-only Week 13 grade chains."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from . import s77_grade, s77_owner_refresh as intake
from .s78_forward import ROOT, private
from .selection_policy import digest, encoded
from .sources import immutable_write

ORIGINS = (
    (
        "s77",
        "section77/forward-issue",
        "section77/forward-witness",
        "section77/forward/issued.json.gz",
        "section77/forward/owner-live/grades",
    ),
    (
        "s78-mixture",
        "section78/forward-issue",
        "section78/forward-witness",
        "section78/forward/issued.json.gz",
        "section78/forward/ledger/grades",
    ),
    (
        "s78-transport",
        "section78/transport-issue",
        "section78/transport-witness",
        "section78/forward/transport-issued.json.gz",
        "section78/forward/transport-grades",
    ),
    (
        "s78-carryover",
        "section78/carryover-commitment",
        "section78/carryover-witness",
        "section78/carryover/forward-issued.json.gz",
        "section78/carryover/witness-bound-grades",
    ),
    (
        "s78-grid",
        "section78/forward-grid-issue",
        "section78/forward-grid-witness",
        "section78/forward/grid/packet.json.gz",
        "section78/forward/grid/grades/receipts",
    ),
)


def read(path):
    return json.loads(path.read_bytes())


def review(evidence, bundle, preflight):
    """Export the actual persisted chain and source receipt; never expose restrictions or terms."""
    evidence, bundle = private(evidence), private(bundle)
    canonical = evidence / "section77/forward/owner-live"
    retained = bundle / "canonical-readback.json"
    if retained.exists():
        trace = read(retained)
        if (
            canonical / "checks" / (digest(trace) + ".json")
        ).read_bytes() != retained.read_bytes():
            raise ValueError("Original HTTP readback evidence differs")
    else:
        trace = max(
            (read(p) for p in (canonical / "checks").glob("*.json")),
            key=lambda r: r["observed_utc"],
        )
    revision = trace["canonical_source_revision"]
    source = canonical / "intakes" / revision
    body = (source / "source.json").read_bytes()
    ptr = read(source / "pointer.json")
    official = intake.validate_source(ptr, body)
    if (
        official["revision"] != revision
        or ptr["receipt_sha256"] != trace["canonical_receipt_sha256"]
    ):
        raise ValueError("Current source trace does not attest the grade source")
    for name, contents in [
        ("canonical-source.json", body),
        ("canonical-pointer.json", encoded(ptr)),
        ("canonical-readback.json", encoded(trace)),
    ]:
        immutable_write(bundle / name, contents)
    issues, master, forecast_games = [], None, None
    projections = {}
    for name, issuefile, witnessfile, packetfile, ledger in ORIGINS:
        pubpath = ROOT / "reports" / (issuefile + ".json")
        pub = read(pubpath)
        witness = read(ROOT / "reports" / (witnessfile + ".json"))
        raw = gzip.decompress((evidence / packetfile).read_bytes())
        packet = json.loads(raw)
        private_hash = s77_grade.hashed(raw)
        if s77_grade.hashed(pubpath.read_bytes()) != witness[
            "public_sha256"
        ] or private_hash != witness.get(
            "private_packet_sha256", witness.get("private_content_sha256")
        ):
            raise ValueError("Original private packet or witness changed")
        if name == "s78-grid":
            keys = packet["ordered_offer_ids"]
            membership = None
            if (
                s77_grade.hashed(
                    (evidence / "section78/forward/grid/features.npz").read_bytes()
                )
                != pub["features_sha256"]
            ):
                raise ValueError("Original 459-design features changed")
        else:
            keys = [r["offer_id"] for r in packet["cases"]]
            membership = digest(packet["lists"])
            if membership != witness.get(
                "ordered_membership_sha256", witness.get("ordered_sha256")
            ):
                raise ValueError("Changed original order or membership")
        if (
            len(set(keys)) != len(keys)
            or digest(keys) != pub["case_identity_sha256"]
            or master is not None
            and keys != master
        ):
            raise ValueError(
                "Five prospective origins must identify identical, unique ordered offers"
            )
        projections[name] = {
            "offer_ids": keys,
            "lists": packet.get("lists"),
            "grid_features_sha256": pub.get("features_sha256"),
        }
        if master is None:
            master = keys
            forecast_games = {r["game"] for r in packet["cases"]}
        path = evidence / ledger
        input_hash = (
            s77_grade.CAPSULE_SHA
            if name == "s77"
            else pub["features_sha256"]
            if name == "s78-grid"
            else private_hash
        )
        key, grade, dangling = s77_grade.reopen(
            path, issue_sha=witness["public_sha256"], input_sha=input_hash
        )
        if (
            dangling
            or grade["eligible"] != len(keys)
            or grade["source_revision"] != revision
        ):
            raise ValueError("Unfinished or inconsistent current grade chain")
        for f in path.glob("*.json"):
            immutable_write(bundle / name / f.name, f.read_bytes())
        issues.append(
            dict(
                name=name,
                eligible=len(keys),
                known=grade["known"],
                observed_at=grade["observed_at"],
                source_revision=revision,
                issue_sha256=witness["public_sha256"],
                packet_sha256=private_hash,
                membership_sha256=membership,
                features_sha256=pub.get("features_sha256"),
                grade_sha256=key,
                previous_grade_sha256=grade["previous_grade_sha256"],
                grade_editions=len(list(path.glob("*.json"))) - 1,
                qualified_final_games=grade["qualified_final_games"],
            )
        )
    immutable_write(
        bundle / "membership-projections.json.gz",
        gzip.compress(encoded(projections), mtime=0),
    )
    overlap = sorted(set(official["events"]) & forecast_games)
    label_sha = read(evidence / ORIGINS[1][-1] / (issues[1]["grade_sha256"] + ".json"))[
        "labels_sha256"
    ]
    labels_blob = (
        evidence / "section78/forward/ledger/labels" / (label_sha + ".json.gz")
    ).read_bytes()
    labels = json.loads(gzip.decompress(labels_blob))
    if [r["offer_id"] for r in labels] != master or digest(labels) != label_sha:
        raise ValueError("Outcome order or values differ from the certified labels")
    immutable_write(bundle / "statistical-labels.json.gz", labels_blob)
    immutable_write(
        bundle / "ordered-case-ids.json.gz", gzip.compress(encoded(master), mtime=0)
    )
    return dict(
        checked_at=trace["observed_utc"],
        canonical_commit=trace["canonical_commit"],
        eligible_unique_offers=len(master),
        eligible_games=len(forecast_games),
        eligible_players=read(ROOT / "reports/section77/forward-issue.json")[
            "distinct_players"
        ],
        earliest_kickoff=trace["first_included_kickoff"],
        source_revision=revision,
        source_receipt_sha256=ptr["receipt_sha256"],
        source_completed_games=len(official["events"]),
        source_completed_games_in_cohort=overlap,
        shared_outcomes=dict(Counter(r["state"] for r in labels)),
        labels_sha256=label_sha,
        cases_sha256=digest(master),
        issues=issues,
        prospective_preflight=read(preflight),
        registration_sha256=s77_grade.hashed(
            (ROOT / "reports/section79/forward-registration.json").read_bytes()
        ),
        hosted_grading="2026-12-04 repository Actions secrets public-key GET returned HTTP 403 (Resource not accessible by integration). Owner-local graders executed. No secret was requested or transferred.",
    )


def verify_portable(bundle, report):
    """Recompute this prefinal edition from five ordered-ID projections, official source and grade chains."""
    bundle = private(bundle)
    r = read(report)
    source = intake.validate_source(
        read(bundle / "canonical-pointer.json"),
        (bundle / "canonical-source.json").read_bytes(),
    )
    trace = read(bundle / "canonical-readback.json")
    if (
        source["revision"] != r["source_revision"]
        or trace["canonical_receipt_sha256"] != r["source_receipt_sha256"]
        or trace["canonical_commit"] != r["canonical_commit"]
        or trace["observed_utc"] != r["checked_at"]
    ):
        raise ValueError("Canonical outcome edition or observation changed")
    ids = json.loads(
        gzip.decompress((bundle / "ordered-case-ids.json.gz").read_bytes())
    )
    labels = json.loads(
        gzip.decompress((bundle / "statistical-labels.json.gz").read_bytes())
    )
    original = s77_grade.binding()
    finals = sorted(set(source["events"]) & set(original["games"]))
    if finals:
        raise ValueError(
            "This prefinal portable proof requires zero in-scope finals; later grades need the official credited-stat replay"
        )
    if (
        finals != r["source_completed_games_in_cohort"]
        or len(ids) != len(set(ids))
        or len(ids) != r["eligible_unique_offers"]
        or digest(ids) != original["case_identity_sha256"]
        or digest(labels) != r["labels_sha256"]
        or ids != [v["offer_id"] for v in labels]
        or any(v["state"] != "unresolved" or v["actual"] is not None for v in labels)
    ):
        raise ValueError("Scope, prefinal labels or original identities changed")
    projections = json.loads(
        gzip.decompress((bundle / "membership-projections.json.gz").read_bytes())
    )
    for (name, issue_file, witness_file, _, _), record in zip(
        ORIGINS, r["issues"], strict=True
    ):
        p = projections[name]
        pubpath = ROOT / "reports" / (issue_file + ".json")
        public = read(pubpath)
        original_hash = s77_grade.hashed(pubpath.read_bytes())
        witness = read(ROOT / "reports" / (witness_file + ".json"))
        private_hash = witness.get(
            "private_packet_sha256", witness.get("private_content_sha256")
        )
        if (
            p["offer_ids"] != ids
            or original_hash != record["issue_sha256"]
            or private_hash != record["packet_sha256"]
        ):
            raise ValueError("Original issue identity changed")
        if p["lists"] is not None:
            if digest(p["lists"]) != witness.get(
                "ordered_sha256", witness.get("ordered_membership_sha256")
            ):
                raise ValueError("Private order projection changed")
        elif p["grid_features_sha256"] != witness["feature_array_sha256"]:
            raise ValueError("Grid features no longer match")
        bind = (
            s77_grade.CAPSULE_SHA
            if name == "s77"
            else public["features_sha256"]
            if name == "s78-grid"
            else private_hash
        )
        key, g, dangling = s77_grade.reopen(
            bundle / name, issue_sha=original_hash, input_sha=bind
        )
        if (
            dangling
            or key != record["grade_sha256"]
            or g["known"] != 0
            or g["qualified_final_games"]
            or g["source_revision"] != source["revision"]
        ):
            raise ValueError("Aggregate grade did not reproduce")
    return {
        "issues": len(ORIGINS),
        "unique_offers": len(ids),
        "in_scope_finals": len(finals),
        "known": 0,
        "source_revision": source["revision"],
        "actual_original_private_sha256_check": "full source verified at capture; portable replay verifies public bindings, projected original orders and outcome editions",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("preflight", type=Path)
    p.add_argument("public", type=Path)
    a = p.parse_args()
    result = review(a.evidence, a.bundle, a.preflight)
    a.public.write_bytes(encoded(result))
    print(
        result["eligible_unique_offers"],
        result["shared_outcomes"],
        result["source_revision"],
    )
