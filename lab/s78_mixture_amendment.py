"""Document precisely where rational tie and threshold comparisons change edition one."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from .s77_windows import digest, encode, gz_records, put
from .s78_mixtures import CAPACITIES, FROZEN, ROOT, WEIGHTS, WINDOWS, law_id, offer_rows
from .s78_mixture_exact import AMEND_REV, LEDGER, protocol
from .s78_mixture_scores import Outcomes, grade_name
from .s78_mixtures import Cube
from .s77_portfolios import ticket_grade


def only(s, exclude):
    return {k: v for k, v in s.items() if k not in exclude}


def increments(piece, old, new, fields):
    for field in fields:
        if old.get(field) != new.get(field):
            piece[field + "_changed_rows"] += 1
            piece[field + "_net_difference"] += new.get(field, 0) - old.get(field, 0)


def audit(archive, private, public, forensic):
    reg = protocol()
    old = forensic / "private"
    baseline = forensic / "public"
    for path, sha in reg["original_public_files"].items():
        fn = baseline / path
        if path == "mixtures-registration.json" and not fn.exists():
            fn = ROOT / "reports/section78" / path
        if digest(fn) != sha:
            raise ValueError("incorrect forensic public source: " + path)
    for path, sha in reg["original_freeze"]["files"].items():
        if digest(old / path) != sha:
            raise ValueError("incorrect forensic private source")
    if (old / FROZEN[0]).read_bytes() != (private / FROZEN[0]).read_bytes():
        raise ValueError("changed forecast values")
    c = Cube(*offer_rows(archive))
    c.read_frozen(private / FROZEN[0])
    y = Outcomes(c, archive)
    active = {law_id(w, wt) for w in WINDOWS for wt in WEIGHTS}
    rank = Counter()
    bycap = {str(k): Counter() for k in CAPACITIES}
    for before, after in zip(
        gz_records(old / FROZEN[1]), gz_records(private / FROZEN[1]), strict=True
    ):
        if only(before, ["members"]) != only(after, ["members"]):
            raise ValueError("changed rank membership key")
        a, b = before["members"], after["members"]
        if a != b and before["method"] not in active:
            raise ValueError("source control ranking was altered")
        rank["all_rows"] += 1
        if before["method"] not in active:
            continue
        rank["amended_rows"] += 1
        rank["changed_order"] += a != b
        rank["changed_membership_at_20"] += set(a) != set(b)
        j = c.model_index[before["method"]]
        for k in CAPACITIES:
            prior_order, new_order = a[:k], b[:k]
            s = bycap[str(k)]
            if prior_order == new_order:
                continue
            s["changed_order"] += 1
            s["changed_membership"] += set(prior_order) != set(new_order)
            prev = Counter(grade_name(c.by_id[x], c, y, j) for x in prior_order)
            new = Counter(grade_name(c.by_id[x], c, y, j) for x in new_order)
            if prev != new:
                s["changed_grade_tallies"] += 1
            for state in ("wins", "losses", "dnp", "unknown", "push"):
                if prev[state] != new[state]:
                    s["changed_" + state + "_rows"] += 1
                    s["net_" + state] += new[state] - prev[state]
            if (prev["wins"] == k) != (new["wins"] == k):
                s["changed_all_hit_lists"] += 1
                s["net_all_hit_lists"] += int(new["wins"] == k) - int(prev["wins"] == k)
    tickets = Counter()
    for before, after in zip(
        gz_records(old / FROZEN[2]), gz_records(private / FROZEN[2]), strict=True
    ):
        if only(before, ["tickets"]) != only(after, ["tickets"]):
            raise ValueError("changed ticket group key")
        j = c.model_index[before["method"]]
        for n, (a, b) in enumerate(
            zip(before["tickets"], after["tickets"], strict=True)
        ):
            tickets["all_entries"] += 1
            if before["method"] not in active:
                if a != b:
                    raise ValueError("changed original comparator ticket")
                continue
            tickets["amended_arm_entries"] += 1
            if a == b:
                continue
            tickets["changed_order"] += 1
            tickets["changed_membership"] += set(a) != set(b)
            size = 6 if n < 3 else 2
            prev = ticket_grade([grade_name(c.by_id[x], c, y, j) for x in a], size)
            new = ticket_grade([grade_name(c.by_id[x], c, y, j) for x in b], size)
            for state in (
                "all_hit",
                "guaranteed_loss",
                "unresolved",
                "unfilled_entries",
            ):
                if prev[state] != new[state]:
                    tickets["changed_" + state] += 1
                    tickets["net_" + state] += new[state] - prev[state]
    reliability = Counter()
    for oldrow, newrow in zip(
        gz_records(baseline / "mixtures-reliability.ndjson.gz"),
        gz_records(public / "mixtures-reliability.ndjson.gz"),
        strict=True,
    ):
        ident = ("method", "mask", "week", "category", "kind", "lower", "upper")
        if any(oldrow[k] != newrow[k] for k in ident):
            raise ValueError("changed reliability key")
        if oldrow != newrow and oldrow["method"] not in active:
            raise ValueError("source reliability changed")
        reliability["rows_checked"] += 1
        increments(
            reliability,
            oldrow,
            newrow,
            ("selected", "known", "wins", "losses", "unknown", "dnp", "proper_hits"),
        )
    old_pairs = json.loads((baseline / "mixtures-pairs.json").read_bytes())
    new_pairs = json.loads((public / "mixtures-pairs.json").read_bytes())
    if old_pairs["comparisons"] != new_pairs["comparisons"] or digest(
        public / "mixtures-panels.ndjson.gz"
    ) != digest(baseline / "mixtures-panels.ndjson.gz"):
        raise ValueError(
            "changed proper score, mean, direction or registered uncertainty"
        )

    def grade_projection():
        for i, row in enumerate(y.records):
            yield dict(
                case_id=c.offers[i].cid,
                source_revision=row["revision"],
                actual=row["actual"],
                source_state=row["state"],
                offensive_appearance=row["offensive_appearance"],
                statistical_side=(
                    "over" if y.side[i] > 0 else "under" if y.side[i] < 0 else "push"
                )
                if y.known[i]
                else ("dnp" if y.dnp[i] else "unknown"),
                verified_venue_action=row["verified_venue_action"],
                venue_disposition=row["venue_disposition"],
            )

    put(private / "grade-join.ndjson.gz", grade_projection(), immutable=True)
    result = dict(
        id="s78-rational-empirical-rank-amendment-v1",
        amendment_revision=AMEND_REV,
        original_forecast_sha256=digest(private / FROZEN[0]),
        exact_score_ledger_sha256=digest(private / LEDGER),
        official_grade_join_sha256=digest(private / "grade-join.ndjson.gz"),
        original_files=reg["original_freeze"]["files"],
        corrected_files={n: digest(private / n) for n in FROZEN},
        weekly_orders=rank,
        by_capacity=bycap,
        portfolio_entries=tickets,
        reliability=reliability,
        unchanged_case_method_forecasts=len(c.names) * len(c.rows),
        unchanged_ordinary_panels_sha256=digest(public / "mixtures-panels.ndjson.gz"),
        unchanged_score_comparisons=len(new_pairs["comparisons"]),
        notes="Counts cover overlapping methods, eligibility masks, category lists, sides and capacities. The units are computational output rows and ticket entries, not independent NFL events. Original Week 13 and saved source memberships and pregrade probabilities were preserved.",
    )
    (public / "mixtures-rational-changes.json").write_bytes(encode(result))
    return result


def main():
    a = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "private", "forensic", "public"):
        a.add_argument("--" + key, type=Path, required=True)
    p = a.parse_args()
    print(json.dumps(audit(p.archive, p.private, p.public, p.forensic), sort_keys=True))


if __name__ == "__main__":
    main()
