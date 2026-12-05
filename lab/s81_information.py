"""A same-board, zero-fit variance-only ablation. Replays from minimized owner inputs."""

import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
from fractions import Fraction as F
import json
from pathlib import Path
from statistics import median

from .s77_windows import digest, gz_records, put
from .s79_residual import ResidualBank, frac, read_donors
from .s81_information_inputs import INPUTS, REG_SHA, REPORT, instant, prepare, registration
from .s81_information_scores import evaluate


def sign(x):
    return (x > 0) - (x < 0)


def crossing(error, center, threshold, scale_squared):
    """Compare center + sqrt(scale_squared)*(error - center) with threshold exactly."""
    if scale_squared <= 0:
        raise ValueError("Invalid positive variance ratio")
    left, right = error - center, threshold - center
    a, b = sign(left), sign(right)
    if a != b:
        return sign(a - b)
    return a * sign(left * left * scale_squared - right * right)


def hits(errors, center, threshold, scale_squared):
    def compare(v):
        return crossing(v, center, threshold, scale_squared)

    lo = bisect_left(errors, 0, key=compare)
    hi = bisect_right(errors, 0, key=compare)
    return len(errors) - hi + F(hi - lo, 2)


def laws(bank, offer, ratio):
    n = len(bank.errors)
    raw = frac(offer["literal_provider"])
    if n < 20 or bank.games < 4 or raw is None:
        return None
    if bank.season != offer["season"] or bank.last_week >= offer["week"]:
        raise ValueError("Future or wrong-season outcome donor")
    snaps = frac(offer["target_expected_snaps"])
    mag = max(abs(raw), 1)
    local = sorted(
        d.error
        for d in bank.by_role.get(offer["role"], [])
        if snaps is not None
        and d.snaps is not None
        and abs(d.snaps - snaps) <= 15
        and mag <= 2 * max(abs(d.raw), 1) <= 4 * mag
    )
    center = (sum(local) + 16 * bank.mean) / (len(local) + 16)
    gap = frac(offer["line"]) - raw

    def at(s):
        category = (hits(bank.errors, center, gap, s) + 1) / (n + 2)
        probability = (hits(local, center, gap, s) + 16 * category) / (len(local) + 16)
        return F(1, 4) + probability / 2

    base = at(F(1))
    changed = at(ratio) if ratio is not None and ratio != 1 else base
    pt = raw + center
    return dict(
        base=base,
        changed=changed,
        earlier=bank.prevalence,
        point=pt,
        local_donors=len(local),
        category_donors=n,
    )


def volumes(boards):
    history = defaultdict(list)
    contexts = {}
    order = sorted(boards, key=lambda r: (r["season"], r["week"], r["event"], r["team"]))
    for r in order:
        k = (r["season"], r["week"], r["event"], r["team"])
        if k in contexts:
            raise ValueError("Duplicate offensive team-game")
        qualified = instant(r["issued_at"]) <= instant(r["commit_at"]) < instant(r["kickoff"])
        prior = [
            v
            for v in history[r["season"], r["team"]]
            if v["week"] < r["week"] and instant(v["commit_at"]) < instant(r["issued_at"])
        ]
        if len({v["week"] for v in prior}) != len(prior):
            raise ValueError("Multiple distinct earlier team-games in one NFL week")
        usable = qualified and r["qb_attempts"] is not None and r["projected_qb"] is not None
        old = median(frac(v["qb_attempts"]) for v in prior) if len(prior) >= 2 else None
        ratio = frac(r["qb_attempts"]) / old if usable and old else None
        reason = (
            "supported"
            if ratio is not None
            else "fewer_than_two_earlier"
            if usable
            else "missing_or_unclocked_qb"
        )
        contexts[k] = (
            r,
            ratio,
            reason,
            len(prior),
            bool(prior) and r["projected_qb"] != prior[-1]["projected_qb"],
        )
        if usable:
            history[r["season"], r["team"]].append(r)
    return contexts


def predict(offers, boards, donors):
    contexts = volumes(boards)
    banks = {}
    rows = []
    for r in sorted(offers, key=lambda r: (r["week"], r["case_id"])):
        w, cat = r["week"], r["category"]
        key = r["season"], w, cat
        if key not in banks:
            banks[key] = ResidualBank(
                [d for d in donors if d.season == r["season"] and d.category == cat and d.week < w]
            )
        b, ratio, reason, n, changed_qb = contexts[(r["season"], w, r["event"], r["team"])]
        if not instant(b["issued_at"]) <= instant(b["commit_at"]) < instant(b["kickoff"]):
            raise ValueError("Focal board was unavailable at kickoff")
        if (r["source_revision"], r["opponent"], instant(r["issued_at"]), instant(r["kickoff"])) != (
            b["revision"],
            b["opponent"],
            instant(b["issued_at"]),
            instant(b["kickoff"]),
        ):
            raise ValueError("Case and opportunity board identity/clock differ")
        law = laws(banks[key], r, ratio)
        locked = r["original_law"]
        if (law is None) != (locked is None):
            raise ValueError("Changed saved availability")
        if law is not None and (law["base"] != F(locked[0], locked[1]) or law["point"] != F(*locked[2])):
            raise ValueError("Failed exact S79 source-law or point reconstruction")
        row = {
            k: r[k]
            for k in (
                "case_id",
                "week",
                "game",
                "person",
                "category",
                "strict",
                "statistical",
                "line",
                "full",
                "literal_provider",
                "quote_at",
                "injury",
                "report_status",
                "report_clock",
                "issued_at",
                "season",
                "role",
                "team",
                "source_revision",
            )
        }
        row.update(ratio=ratio, reason=reason, prior_games=n, changed_qb=changed_qb, **(law or {}))
        rows.append(row)
    validate_monotonicity(rows)
    return rows


def validate_monotonicity(rows):
    grouped = defaultdict(list)
    for r in rows:
        if "base" in r:
            if not all(0 < r[k] < 1 for k in ("base", "changed")):
                raise ValueError("Noninterior projected probability")
            grouped[
                (
                    r["week"],
                    r["game"],
                    r["person"],
                    r["category"],
                    r["source_revision"],
                    r["literal_provider"],
                    r["point"],
                    r["local_donors"],
                    r["ratio"],
                )
            ].append(r)
    pairs = 0
    for group in grouped.values():
        ordered = sorted(group, key=lambda r: r["line"])
        for a, b in zip(ordered, ordered[1:]):
            for method in ("base", "changed"):
                if b[method] > a[method] or (a["line"] == b["line"] and b[method] != a[method]):
                    raise ValueError("Threshold monotonicity or equal-threshold violation")
            pairs += a["line"] != b["line"]
    return pairs


def pack(row):
    return {k: [v.numerator, v.denominator] if isinstance(v, F) else v for k, v in row.items()}


def capture_evidence():
    path = REPORT.parents[1] / "docs/receipts/play-distribution-2026-w13-allocations.json"
    issue = json.loads(path.read_text())
    assert instant(issue["issued_utc"]) < instant(issue["first_kickoff"])
    body = REPORT.parents[1] / "evidence-public/play-distribution/2026-w13-allocations-v1.json"
    if digest(body) != issue["sha256"]:
        raise ValueError("Frozen opportunity allocation hash mismatch")
    return {
        k: issue[k]
        for k in (
            "cutoff_utc",
            "issued_utc",
            "first_kickoff",
            "groups",
            "version",
            "sha256",
            "model_registration_commit",
        )
    }


def replay(private, out, report):
    registration()
    binding = json.loads((REPORT / "information-inputs.json").read_bytes())
    if binding["registration_sha256"] != REG_SHA:
        raise ValueError("Changed protocol")
    for k in INPUTS:
        if digest(private / (k + ".ndjson.gz")) != binding["minimized"][k]["sha256"]:
            raise ValueError("Changed input " + k)
    boards = list(gz_records(private / "boards.ndjson.gz"))
    offers = list(gz_records(private / "offers.ndjson.gz"))
    preds = predict(offers, boards, list(read_donors(private / "donors.ndjson.gz")))
    out.mkdir(parents=True, exist_ok=True)
    frozen = out / "case-probabilities.ndjson.gz"
    put(frozen, [pack(r) for r in preds], immutable=True)
    grades = list(gz_records(private / "grades.ndjson.gz"))
    stats, ordered = evaluate(preds, grades)
    lists = out / "first-six-orders.ndjson.gz"
    put(lists, ordered, immutable=True)
    stats.update(
        id="s81-same-board-qb-volume-spread-v1",
        registration_sha256=REG_SHA,
        minimized=binding["minimized"],
        case_forecasts_sha256=digest(frozen),
        first_six_orders_sha256=digest(lists),
        adjacent_distinct_threshold_checks=validate_monotonicity(preds),
        original_w13_allocation=capture_evidence(),
        original_board_groups=len(boards),
        original_board_multiple_projected_qbs=sum(r["positive_qbs"] > 1 for r in boards),
        fit_calls=0,
        development_weeks=list(range(5, 13)),
        prospective_s81_issues=0,
    )
    report.write_text(json.dumps(stats, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--private-out", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--prepare-from", type=Path)
    args = parser.parse_args()
    if args.prepare_from:
        prepare(args.prepare_from, args.evidence)
    replay(args.evidence, args.private_out, args.report)


if __name__ == "__main__":
    main()
