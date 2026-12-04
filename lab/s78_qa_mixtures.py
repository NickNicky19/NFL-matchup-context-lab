"""Recheck all original-offer fixed mixtures and selections without producer arithmetic."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import json
import math
from pathlib import Path

from .s77_qa import check, packed, unique
from .s78_qa import ReferenceHistory, outcome_side
from .s78_qa_grid import rows, digest


def side(q):
    return (
        "abstain"
        if q is None or q == Fraction(1, 2)
        else "over"
        if q > Fraction(1, 2)
        else "under"
    )


def mix(p, d, w):
    if w == 100:
        return p
    if w == 0:
        return d
    if p is None or d is None:
        return None
    return tuple((w * pi + (100 - w) * di) / 100 for pi, di in zip(p, d))


def case_law(law):
    return (
        None
        if law is None or law.point is None
        else (law.point, law.over, law.under, law.push)
    )


def cohort(intake, private, aggregate=None):
    o = unique(
        (
            r
            for r in rows(intake / "offers.ndjson.gz")
            if r["edition"] == "original_preslate"
        ),
        lambda r: r["offer_id"],
    )
    history = ReferenceHistory(
        rows(intake / "history.ndjson.gz"), rows(intake / "schedule.ndjson.gz")
    )
    frozen = {}
    items = Counter()
    masks = {}
    for oid, case in o.items():
        for label, n in (("all", 0), ("c08", 8)):
            p = (
                case_law(history.personal(case, "calendar", n))
                if case["gsis"]
                else None
            )
            d = (
                case_law(history.defense(case, "calendar", n, True))
                if case["gsis"]
                else None
            )
            masks[label, oid] = (
                p is not None and d is not None and case["literal_provider"] is not None
            )
            for w in (0, 25, 50, 75, 100):
                name = f"{label}-p{w:03d}"
                frozen[name, oid] = mix(p, d, w)
    order = defaultdict(list)
    seen = set()
    ch1 = defaultdict(set)
    with gzip.open(private / "forecasts.ndjson.gz", "rt") as f:
        for line in f:
            oid, name, pt, ov, un, pu, direction, rank = json.loads(line)
            key = name, oid
            if name in ("saved-c-0_raw", "saved-c-0_cal") and (
                pt is not None or ov is not None
            ):
                ch1[oid].add(name)
            if key not in frozen:
                continue
            check(key not in seen, "Duplicate mixture row")
            seen.add(key)
            law = frozen[key]
            check(
                direction == side(law[1] if law else None),
                "Empirical direction disagrees",
            )
            check(
                law is not None
                and all(
                    abs(float(ref) - num) < 1e-11
                    for ref, num in zip(law, (pt, ov, un, pu))
                )
                or law is None
                and [pt, ov, un, pu] == [None] * 4,
                "Different source-derived mixture",
            )
            if rank is not None:
                rational = max(law[1], law[2])
                check(
                    abs(float(rational) - rank) < 1e-11 and direction != "abstain",
                    "Different selection score",
                )
                order[name, o[oid]["week"]].append((oid, rank, rational, direction))
            items["forecasts_checked"] += 1
    check(len(seen) == len(frozen), "Missing frozen case/arm row")
    sensitivity = Counter()
    window_names = {
        f"{clock}-p{wt:03d}" for clock in ("all", "c08") for wt in (0, 25, 50, 75, 100)
    }
    expected_ledger = {
        (name, oid): max(v[1], v[2])
        for (name, oid), v in frozen.items()
        if v is not None and v[1] != v[2]
    }
    scores = {}
    for oid, name, n, denom in rows(private / "exact-scores.ndjson.gz"):
        key = (name, oid)
        if key in frozen:
            check(key not in scores and denom > 0, "Invalid score key")
            scores[key] = Fraction(n, denom)
    for key, value in expected_ledger.items():
        check(key in scores and scores[key] == value, "Rational score ledger differs")
    corrected = unique(
        rows(private / "ranks.ndjson.gz"),
        lambda r: (r["method"], r["mask"], r["week"], r["category"], r["side"]),
    )
    with gzip.open(private / "float-original/private/ranks.ndjson.gz", "rt") as file:
        for line in file:
            row = json.loads(line)
            name, mask, week, category, s = (
                row[k] for k in ("method", "mask", "week", "category", "side")
            )
            if name not in window_names:
                continue
            fixed = corrected[name, mask, week, category, s]["members"]
            group = [
                v
                for v in order[name, week]
                if (s == "mixed" or v[3] == s)
                and (category == "all" or o[v[0]]["category"] == category)
                and (
                    mask == "own"
                    or mask == "common-c"
                    and len(ch1[v[0]]) == 2
                    and masks["all", v[0]]
                    or mask.startswith("common-")
                    and mask != "common-c"
                    and masks[mask.removeprefix("common-"), v[0]]
                )
            ]
            for col in (1, 2):
                best = {}
                for x in sorted(group, key=lambda x: (-x[col], x[0])):
                    person = o[x[0]]["gsis"] or o[x[0]]["player"]
                    if person not in best:
                        best[person] = x[0]
                expected = list(best.values())[:20]
                check(
                    (row["members"] if col == 1 else fixed) == expected,
                    "Frozen rank order differs",
                )
            items["original_and_corrected_orders"] += 1
            if row["members"] != fixed:
                sensitivity["changed_orders"] += 1
                sensitivity["changed_first_six_membership"] += int(
                    set(row["members"][:6]) != set(fixed[:6])
                )
                sensitivity["changed_top12_membership"] += int(
                    set(row["members"][:12]) != set(fixed[:12])
                )
    results = {
        "checks": dict(items),
        "original_tie_sensitivity": dict(sensitivity),
        "exact_ledger_checked": len(expected_ledger),
        "original_cases": len(o),
        "frozen_forecasts": digest(private / "forecasts.ndjson.gz"),
        "frozen_ranks": digest(private / "ranks.ndjson.gz"),
        "original_ranks": digest(private / "float-original/private/ranks.ndjson.gz"),
        "scope": "Historically exposed original W5–12 offers, five weights at two horizons. Every original machine-score list and its rational-score correction reconstructed from source, including eligible C overlap. Grades keep original and amended editions distinct.",
    }
    if aggregate:
        lab = unique(rows(intake / "labels.ndjson.gz"), lambda r: r["offer_id"])
        checked = Counter()
        with gzip.open(aggregate, "rt") as file:
            for line in file:
                r = json.loads(line)
                if (
                    r["mask"] != "own"
                    or r["side"] != "mixed"
                    or r["week"] not in (0, "all")
                    or r["category"] == "all"
                    or (r["method"], next(iter(o))) not in frozen
                ):
                    continue
                name = r["method"]
                cases = [c for c in o.values() if c["category"] == r["category"]]
                brier = []
                ae = []
                infeasible = 0
                score = []
                for c in cases:
                    a = lab[c["offer_id"]]
                    s = outcome_side(a, c["line"])
                    law = frozen[name, c["offer_id"]]
                    if law is None or s is None:
                        continue
                    prob = law[1] if s == "over" else law[2] if s == "under" else law[3]
                    if prob == 0:
                        infeasible += 1
                    else:
                        score.append(-math.log(float(prob)))
                    ae.append(abs(float(law[0]) - a["actual"]))
                    brier.append(float((law[1] - (s == "over")) ** 2))
                check(
                    len(brier) == r["binary_n"] == r["points_scored"]
                    and len(cases) == r["eligible"],
                    "Panel scope discrepancy",
                )
                if brier:
                    check(
                        abs(sum(brier) / len(brier) - r["binary_brier"]) < 1e-12
                        and abs(2 * sum(brier) / len(brier) - r["multiclass_brier"])
                        < 1e-12
                        and abs(sum(ae) / len(ae) - r["mae"]) < 1e-10,
                        "Reported score differs",
                    )
                check(
                    infeasible == r["impossible"]
                    and (not infeasible or r["log_loss"] is None),
                    "Zero-probability conversion discrepancy",
                )
                if score and not infeasible:
                    check(
                        abs(sum(score) / len(score) - r["log_loss"]) < 1e-10,
                        "Different natural log score",
                    )
                checked["category_method_panels"] += 1
                checked["proper_score_comparisons"] += len(brier)
        check(checked["category_method_panels"] > 0, "No aggregate labels compared")
        results["grades"] = dict(checked)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intake", required=True, type=Path)
    p.add_argument("--private", required=True, type=Path)
    p.add_argument("--panel", type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    result = cohort(a.intake, a.private, a.panel)
    a.out.write_bytes(packed(result) + b"\n")
    print(result)
