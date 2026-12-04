"""Combine already witnessed weekly editions on the preregistered common-case endpoints."""

import argparse
import gzip
import json
from pathlib import Path

from . import s77_grade
from .s78_forward import MODEL, private, verified_issue
from .s78_forward_grade import authenticate_documents, primary
from .selection_policy import digest


def combine(weekly):
    seen = set()
    all_cases = []
    units = []
    weeks = set()
    sources = []
    for private_path, public_path, witness_path, ledger_path in weekly:
        authenticate_documents(public_path, witness_path)
        packet, pub, _ = verified_issue(private_path, public_path, witness_path)
        key = (pub["season"], pub["week"])
        if key in weeks or pub["id"] != MODEL:
            raise ValueError("Repeated weekly origin or incompatible registered model")
        weeks.add(key)
        grade_path = private(ledger_path) / "grades"
        with s77_grade.locked_folder(grade_path):
            grade_key, stored, dangling = s77_grade.reopen(
                grade_path,
                issue_sha=digest(pub),
                input_sha=pub["private_packet_sha256"],
            )
        if not stored or dangling:
            raise ValueError("Incomplete weekly grade ledger")
        data = gzip.decompress(
            (
                ledger_path / "labels" / (stored["labels_sha256"] + ".json.gz")
            ).read_bytes()
        )
        if s77_grade.hashed(data) != stored["labels_sha256"]:
            raise ValueError("Weekly statistical labels have changed")
        labels = json.loads(data)
        if [r["offer_id"] for r in labels] != [r["offer_id"] for r in packet["cases"]]:
            raise ValueError("Original issued cases and outcomes differ")
        if seen & {r["offer_id"] for r in labels}:
            raise ValueError("Same original statistical opportunity entered twice")
        seen.update(r["offer_id"] for r in labels)
        all_cases.extend(packet["cases"])
        units.extend((r["state"], r["actual"]) for r in labels)
        sources.append(
            dict(
                season=key[0],
                week=key[1],
                forecast_issue_sha256=digest(pub),
                grade_sha256=grade_key,
                source_revision=stored["source_revision"],
                known=stored["known"],
            )
        )
    scores = primary(all_cases, units)
    gates = all(
        x["distinct_weeks"] >= 4 and x["distinct_games"] >= 40 and x["decided"] >= 300
        for x in scores
    )
    favorable = gates and all(
        scores[0][name][1] < 0 and scores[1][name][0] > 0
        for name in ("game_interval_975", "week_interval_975")
    )
    return dict(
        schema="s78-fixed-weekly-confirmation/1",
        id=MODEL,
        weekly_sources=sources,
        eligible=len(all_cases),
        distinct_scheduled_weeks=len(weeks),
        primary=scores,
        minimum_support_met=gates,
        prespecified_paired_improvement_met=favorable,
        independent_scientific_review_required=True,
        venue_settlements_verified=0,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--week",
        type=Path,
        nargs=4,
        metavar=("PRIVATE", "PUBLIC", "WITNESS", "OWNER_LEDGER"),
        action="append",
        required=True,
    )
    a = p.parse_args()
    print(json.dumps(combine(a.week), sort_keys=True, allow_nan=False))
