"""Audit the initial and exact-rational Section 77 ranking issues, without grading them."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from .s77_windows import ROOT, digest, encode, gz_records, put
from .sources import immutable_write


def audit(previous, corrected, public):
    if previous.resolve() == corrected.resolve() or corrected.resolve().is_relative_to(
        ROOT
    ):
        raise ValueError("Give distinct owner-private prediction directories")
    previous_index = digest(previous / "offer-index.ndjson.gz")
    if previous_index != digest(corrected / "offer-index.ndjson.gz"):
        raise ValueError("The compared edition changed the original offer index")
    index = {r["case_id"]: r for r in gz_records(corrected / "offer-index.ndjson.gz")}
    oldfile, newfile = (
        x / "window-predictions.ndjson.gz" for x in (previous, corrected)
    )
    p0, p1 = (
        json.loads((d / "pregrade.json").read_bytes()) for d in (previous, corrected)
    )
    if (
        p0.get("defense_rank_edition") is not None
        or p1.get("defense_rank_edition") != "exact-rational"
    ):
        raise ValueError("Unexpected source ranking editions")
    if p0["predictor_sha256"] != digest(oldfile) or p1["predictor_sha256"] != digest(
        newfile
    ):
        raise ValueError("Forecast manifest hash mismatch")
    counts = Counter()
    arms = defaultdict(Counter)
    editions = defaultdict(Counter)
    cases, gate_cases = set(), set()
    law = (
        "point",
        "p_over",
        "p_under",
        "p_push",
        "rank_score",
        "direction",
        "point_direction",
        "score_kind",
    )

    def changes():
        with gzip.open(oldfile, "rb") as old, gzip.open(newfile, "rb") as new:
            for a, b in zip(old, new, strict=True):
                counts["compared_rows"] += 1
                if a == b:
                    continue
                r0, r1 = json.loads(a), json.loads(b)
                key, arm = r0["case_id"], r0["arm_id"]
                if key != r1["case_id"] or arm != r1["arm_id"] or "-rank" not in arm:
                    raise ValueError("Non-ranking case, law or case identity changed")
                deltas = {k for k in (r0.keys() | r1.keys()) if r0.get(k) != r1.get(k)}
                if "rank_percentile" not in deltas or deltas - set(law) - {
                    "rank_percentile",
                    "reason",
                }:
                    raise ValueError(
                        "Unexpected change to donors or original pregrade fields"
                    )
                v0, v1 = r0["point"] is not None, r1["point"] is not None
                status = (
                    "gained_forecast"
                    if v1 and not v0
                    else "removed_forecast"
                    if v0 and not v1
                    else "same_support"
                )
                if status == "same_support" and deltas.intersection(law):
                    raise ValueError(
                        "Two supported laws or abstentions changed their value"
                    )
                cases.add(key)
                if v0 != v1:
                    gate_cases.add(key)
                off = index[key]
                for counter in (counts, arms[arm], editions[off["edition"]]):
                    counter["changed_percentiles"] += 1
                    counter[status] += 1
                    if r0["reason"] != r1["reason"] and not v0 and not v1:
                        counter["abstention_explanation_changed"] += 1
                yield dict(
                    case_id=key,
                    arm_id=arm,
                    edition=off["edition"],
                    week=off["week"],
                    category=off["category"],
                    old_percentile=r0["rank_percentile"],
                    exact_percentile=r1["rank_percentile"],
                    old_side=r0["direction"],
                    new_side=r1["direction"],
                    change=status,
                )

    changefile = corrected / "rank-tie-changes.ndjson.gz"
    put(changefile, changes(), immutable=True)
    if counts["compared_rows"] != len(index) * (p1["window_arms"] + p1["saved_arms"]):
        raise ValueError(
            "Forecast cube did not cover all original case and arm identities"
        )
    report = dict(
        scope="Historical preregistered equal-game defense means and quartile gate; no target outcome or grade read.",
        reason="Binary floating point split exact ties when different distributions of integer player credits had the same equal-game mean. The corrected rank compares rational means and uses the registered tied midpoint.",
        original_forecast_sha256=p0["predictor_sha256"],
        corrected_forecast_sha256=p1["predictor_sha256"],
        stable_offer_index_sha256=previous_index,
        private_differences_sha256=digest(changefile),
        unique_offer_cases_with_changed_percentile=len(cases),
        unique_offer_cases_with_changed_forecast=len(gate_cases),
        counts=dict(counts),
        by_arm=dict(sorted(arms.items())),
        by_edition=dict(sorted(editions.items())),
        other_arms_changed=0,
        changed_common_laws=0,
        original_offer_terms_changed=0,
    )
    public.mkdir(parents=True, exist_ok=True)
    immutable_write(public / "windows-rank-tie-audit.json", encode(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous", "corrected", "public"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args()
    print(
        json.dumps(audit(a.previous, a.corrected, a.public)["counts"], sort_keys=True)
    )


if __name__ == "__main__":
    main()
