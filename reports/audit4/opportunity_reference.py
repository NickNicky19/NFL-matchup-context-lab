"""Independent closed-form check of the paired opportunity residual, without importing Lab code."""

import argparse
import collections
import hashlib
import json
import math
import pathlib
import statistics


def load(p):
    return json.loads(p.read_bytes())


def verify(inputs, cases, report):
    rows = load(cases)
    summary = load(report)
    assert (
        hashlib.sha256(cases.read_bytes()).hexdigest() == summary["private_case_sha256"]
    )
    teams = load(inputs / "period_team_games.json")
    profiles = load(inputs / "period_player_games.json")
    by = {(r["event"], r["team"], r["gsis_id"]): r["periods"]["FULL"] for r in profiles}
    stats = collections.defaultdict(list)
    deltas = []
    for r in rows:
        if r["status"] != "issued":
            continue
        wk = r["week"]
        cat = r["category"]
        count = {"pass_yd": "pass_att", "rush_yd": "rush_att", "rec_yd": "rec_tgt"}[cat]
        own = sorted(
            (s for s in teams if s["team"] == r["team"] and s["week"] < wk),
            key=lambda z: (z["week"], z["event"]),
        )[-8:]
        opp = sorted(
            (s for s in teams if s["opponent"] == r["opponent"] and s["week"] < wk),
            key=lambda z: (z["week"], z["event"]),
        )[-8:]
        against = [s["periods"]["FULL"].get(count, 0) for s in opp]
        eligible = [s for s in own if s["periods"]["FULL"].get(count, 0) > 0]
        er = en = joint = positive = 0.0
        # Sum the mean exposures algebraically. No simulation of any offense/opponent pair.
        for s in own:
            person = by.get((s["event"], s["team"], r["gsis"]), {})
            n = person.get(count, 0)
            if not n:
                continue
            y = person[cat]
            own_total = s["periods"]["FULL"][count]
            base = 0.5 / len(own)
            exposure = n * (
                base + statistics.mean(against) * 0.5 / (own_total * len(eligible))
            )
            positive_weight = base + 0.5 * sum(x > 0 for x in against) / (
                len(eligible) * len(against)
            )
            en += exposure
            er += positive_weight * y / n
            positive += positive_weight
            joint += exposure * y / n
        d = joint - en * er / positive
        assert math.isclose(d, r["delta"], abs_tol=5e-12)
        deltas.append(abs(d - r["delta"]))
        if r["actual"] is not None:
            stats[cat].append(abs(r["none"] + d - r["actual"]))
    for s in summary["yardage"]:
        if s["model"] == "covariance_residual":
            assert len(stats[s["category"]]) == s["matched"]
            assert math.isclose(
                statistics.mean(stats[s["category"]]), s["mae"], abs_tol=1e-11
            )
    return dict(
        issued_compared=len(deltas),
        eligible=len(rows),
        mae_counts={k: len(v) for k, v in stats.items()},
        largest_absolute_discrepancy=max(deltas),
        case_sha256=summary["private_case_sha256"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "cases", "report"):
        p.add_argument("--" + name, required=True, type=pathlib.Path)
    args = p.parse_args()
    print(json.dumps(verify(args.inputs, args.cases, args.report), sort_keys=True))
