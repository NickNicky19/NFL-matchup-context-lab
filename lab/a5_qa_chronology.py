"""Adversarial checks on the three registered Audit 5 procedures using their real earlier case frame."""

import argparse
import csv
import gzip
import json
from pathlib import Path

from . import a5_advanced, a5_expanded, a5_probability
from .a5_qa_science import digest, read, readlines, require


def fingerprint(value):
    return digest(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    )


def run(root, evidence):
    f = read(evidence / "audit5/probability/fixed-cases.json.gz")
    h = [
        dict(
            id=r["id"],
            g=r["g"],
            k=r["k"],
            origin=r["origin"],
            probability=r["laws"]["1_cal"],
            week=r["week"],
        )
        for r in f
    ]
    w9 = [r for r in h if r["week"] == 9]
    first = a5_probability.forecast_only(w9)
    changed = h[::-1]
    changed = [
        dict(r, probability=0.999, postgame_truth=100000)
        if r["week"] > 9
        else dict(r, postgame_truth=-234)
        for r in changed
    ]
    all_laws = a5_probability.forecast_only(changed)
    require(
        first == {k: all_laws[k] for k in first},
        "Future H1 issue or row order changed Week 9 laws",
    )
    base = read(evidence / "audit4/expanded/derived_players.json")
    original, _ = readlines(evidence / "audit4/expanded/w13-case-forecasts.ndjson.gz")
    frame = [
        r
        for r in original
        if r["target"] == "longest_reception" and r["period"] == "GAME"
    ]

    def projection(source):
        history = a5_expanded.EarlierEvidence(source)
        return [a5_expanded.forecast(r, history)["forecasts"] for r in frame]

    normal = projection(base)
    added = []
    for i, r in enumerate(frame):
        # Never used in an issue. Fictitiously large official-use fields let the test
        # detect target-week or later-game contamination even when totals happen to tie.
        for week in (13, 14):
            game = r["event"] if week == 13 else f"2026_14_QA_{i}"
            added.append(
                dict(
                    season=2026,
                    week=week,
                    event=game,
                    team=r["team"],
                    opponent=r["opponent"],
                    gsis_id=r["player"],
                    position=r["role"],
                    periods={"FULL": {"rec": 997}},
                    longest_reception=999,
                )
            )
    require(
        normal == projection((base + added)[::-1]),
        "Revised same-week/future exposure changed earlier Week 13 distribution",
    )
    eligible = next(r for r in frame if r["forecasts"])
    fake = dict(eligible, prior_player_events=[eligible["event"]])
    try:
        a5_expanded.forecast(fake, a5_expanded.EarlierEvidence(base + added))
    except ValueError as exc:
        rejection = str(exc)
    else:
        raise ValueError(
            "A target event masquerading as its own historical feature was accepted"
        )
    t = read(evidence / "audit3/result/provider_cases.json")
    p = read(evidence / "audit3/result/role_peer_cases.json")
    g = read(evidence / "audit4/integrity/result/provider-grades.json")
    lock = read(root / "reports/audit5/advanced-results.json")["sources"][
        "games.csv.gz"
    ]
    files = [
        evidence / "external/games.csv.gz",
        evidence / "audit4/expanded/inputs/games.csv.gz",
        evidence / "audit3/revised/games.csv.gz",
    ]
    chosen = next(
        (f for f in files if f.exists() and digest(f.read_bytes()) == lock), None
    )
    require(chosen, "Missing original schedule for numerical chronology check")
    with gzip.open(chosen, "rt") as fp:
        schedule = a5_advanced.schedule_index(csv.DictReader(fp))

    def points(tactical, peer, grade):
        return [
            (r["week"], r["event"], r["player_id"], r["category"], r["median"])
            for r in a5_advanced.combine(tactical, peer, grade, schedule, {})
        ]

    before = points(t, p, g)
    permuted = points(
        t[::-1],
        p[::-1],
        [
            dict(r, new_actual=999999) if r["after"] == "numeric" else dict(r)
            for r in g[::-1]
        ],
    )
    require(
        before == permuted,
        "Altered historical outcomes or row order changed median points/membership",
    )
    # Test a qualified contributor reporting a target-week instead of a prior-week history.
    bad = t.copy()
    i = next(i for i, row in enumerate(bad) if row.get("tactical") is not None)
    bad[i] = dict(bad[i], last_feature_week=bad[i]["week"])
    try:
        points(bad, p, g)
    except ValueError as exc:
        point_rejection = str(exc)
    else:
        raise ValueError("Tactical same-week evidence was accepted")
    return dict(
        schema="matched-chronology-mutation-tests/1",
        scope="Private in-memory mutations on the actual historical and frozen frames. The test performs no collection, issuance, outcome writes or model fit.",
        h1=dict(
            original_week=9,
            week_rows=len(w9),
            all_issue_rows=len(h),
            previous_laws_sha256=fingerprint(first),
            future_issue_and_input_order_invariant=True,
        ),
        expanded=dict(
            original_keys=len(frame),
            supported=sum(bool(laws) for laws in normal),
            mutated_same_week_and_future_rows=len(added),
            whole_earlier_laws_sha256=fingerprint(normal),
            future_and_source_order_invariant=True,
            invalid_target_self_history_rejection=rejection,
        ),
        consensus=dict(
            all_case_rows=len(before),
            supported_rows=sum(r[-1] is not None for r in before),
            original_point_and_identity_sha256=fingerprint(before),
            replaced_historical_numeric_grades=sum(r["after"] == "numeric" for r in g),
            outcome_values_and_source_order_invariant=True,
            same_week_source_rejection=point_rejection,
        ),
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    a.add_argument("--evidence", type=Path, required=True)
    a.add_argument("--report", type=Path, required=True)
    opt = a.parse_args()
    result = run(opt.root, opt.evidence)
    opt.report.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(
        "Three production procedures passed targeted real-frame mutation and rejection checks"
    )
