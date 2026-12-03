"""Bound paired forecast loss differences without filling missing outcomes."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = "missing-outcome-comparison-bounds-v1"
COUNT = {"pass_cmp", "pass_att", "pass_td", "pass_int", "rec", "rush_att"}
ARMS = ("0_cal", "0.5_cal", "1_cal", "1_raw", "prior_w6_7_category")


def envelope(known, unresolved):
    """Allow any subset of the unresolved cases to be decided."""
    if not known:
        raise ValueError("A known denominator is required")
    total = math.fsum(known)
    avg = total / len(known)
    endpoints = []
    for idx, reverse, choose in ((0, False, min), (1, True, max)):
        extremes = sorted((pair[idx] for pair in unresolved), reverse=reverse)
        means = [avg]
        running = total
        for n, loss in enumerate(extremes, 1):
            running += loss
            means.append(running / (len(known) + n))
        endpoints.append(choose(means))
    return [avg, *endpoints]


def point_extremes(candidate, base, count):
    # Piecewise linear difference of two absolute losses is flat outside the
    # predictions. Integer neighbors cover fractional projections exactly.
    values = {math.floor(min(candidate, base)), math.ceil(max(candidate, base))}
    if count:
        values = {max(v, 0) for v in values}
    diffs = [abs(candidate - y) - abs(base - y) for y in values]
    return min(diffs), max(diffs)


def binary_losses(p, metric):
    if not 0.0 < p < 1.0:
        raise ValueError("Separate zero-mass loss accounting required for this edition")
    return (
        (p * p, (1 - p) ** 2)
        if metric == "binary_brier"
        else (-math.log1p(-p), -math.log(p))
    )


def summarize(groups):
    result = []
    for (category, arm, metric), rows in sorted(groups.items()):
        known = [a for _, _, _, a, _ in rows if isinstance(a, (int, float))]
        missing = [b for _, _, _, a, b in rows if a == "unknown"]
        observed, lo, hi = envelope(known, missing)
        scored = [r for r in rows if isinstance(r[3], (int, float))]
        result.append(
            dict(
                category=category,
                challenger=arm,
                metric=metric,
                eligible=len(rows),
                available=sum(r[3] != "absent_forecast" for r in rows),
                abstentions=sum(r[3] == "absent_forecast" for r in rows),
                scored=len(scored),
                unknown=len(missing),
                statistical_dnp=sum(r[3] == "dnp" for r in rows),
                scored_games=len({r[0] for r in scored}),
                scored_players=len({r[1] for r in scored}),
                scored_weeks=len({r[2] for r in scored}),
                observed_delta=observed,
                lower=lo,
                upper=hi,
            )
        )
    return result


def build(points, cases, amendment):
    groups = defaultdict(list)
    if len({tuple(r["key"]) for r in points}) != len(points):
        raise ValueError("Duplicate provider forecast identity")
    for r in points:
        w, g, p, k = r["key"]
        for arm in ("half", "full"):
            a, b = r[arm], r["none"]
            y = r["new_actual"]
            if r["after"] == "numeric":
                if y is None or not math.isfinite(y):
                    raise ValueError("Missing known outcome")
                delta = abs(a - y) - abs(b - y)
            elif r["after"] in ("unknown", "dnp") and y is None:
                delta = r["after"]
            else:
                raise ValueError("Unqualified grade")
            groups[k, arm, "mae"].append(
                (g, p, w, delta, point_extremes(a, b, k in COUNT))
            )
    point_rows = summarize(groups)
    groups.clear()
    rows = cases["evaluation"]
    updates = {r["id"]: r for r in amendment["rows"]}
    if (
        len(updates) != len(amendment["rows"])
        or len({r["id"] for r in rows}) != len(rows)
        or not set(updates) <= {r["id"] for r in rows}
    ):
        raise ValueError("Missing or duplicate original H1 identity")
    from .selection_sensitivity import canonical_hash

    edition = []
    for r in rows:
        y = r["later"]
        actual = r["actual_later"]
        if r["id"] in updates:
            u = updates[r["id"]]
            if (
                y != "unknown"
                or u["previous_statistical_verdict"] != "UNKNOWN"
                or actual != u["previous_statistic"]
            ):
                raise ValueError("Amendment does not bind original outcome and offer")
            actual = u["final_statistic"]
            y = {"OVER": 1, "UNDER": 0, "DNP": "dnp"}[u["final_statistical_verdict"]]
        if y not in (0, 1, "dnp", "unknown"):
            raise ValueError("Unexpected half-point grade")
        edition.append([r["id"], r["offer_sha256"], y, actual])
        for arm in ARMS:
            for metric in ("binary_brier", "natural_log_loss"):
                if r["laws"][arm] is None:
                    for k in ("all", r["k"]):
                        groups[k, arm, metric].append(
                            (r["g"], r["p"], r["week"], "absent_forecast", None)
                        )
                    continue
                b = binary_losses(0.5, metric)
                scores = [
                    s - baseline
                    for s, baseline in zip(binary_losses(r["laws"][arm], metric), b)
                ]
                row = (
                    r["g"],
                    r["p"],
                    r["week"],
                    scores[y] if isinstance(y, int) else y,
                    (min(scores), max(scores)),
                )
                for k in ("all", r["k"]):
                    groups[k, arm, metric].append(row)
    if canonical_hash(edition) != amendment["complete_edition_sha256"]:
        raise ValueError("Amended H1 identities, order, values or grades changed")
    return dict(
        registration=REG,
        registration_commit="2439527c62c3a9eb216df74268c3e58087c796f9",
        point_reference="unchanged raw provider",
        probability_reference="constant 0.50 conditional on decisive statistical outcome",
        scope="Marginal finite-population missing-label intervals. No sampling, cross-category joint feasibility claim, fitting or new grades.",
        point=point_rows,
        probability=summarize(groups),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("grades", "cases", "amendment", "output"):
        parser.add_argument("--" + k, type=Path, required=True)
    a = parser.parse_args()
    reg = json.loads(
        (ROOT / "reports/audit5/unresolved-registration.json").read_bytes()
    )
    data = []
    for p, name in zip(
        (a.grades, a.cases, a.amendment),
        (
            "provider-grades.json",
            "diagnosis-cases.json.gz",
            "owner-h1-final-label-delta-v1.json.gz",
        ),
        strict=True,
    ):
        raw = p.read_bytes()
        if hashlib.sha256(raw).hexdigest() != reg["inputs"][name]:
            raise ValueError("Incorrect study input: " + name)
        data.append(json.loads(gzip.decompress(raw) if name.endswith(".gz") else raw))
    result = build(*data)
    a.output.write_text(
        json.dumps(result, indent=2, allow_nan=False, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()
