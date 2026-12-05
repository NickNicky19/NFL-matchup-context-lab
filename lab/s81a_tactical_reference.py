"""Independent team analog, propagation and fixed-side/complete-order checks on the sealed rows."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction as F
import json
from math import isclose
from pathlib import Path
from statistics import fmean
from .s77_windows import digest, gz_records


def f(raw):
    return F(*raw) if isinstance(raw, list) else F(str(raw))


def audit(inputs, output):
    teams = list(gz_records(inputs / "teams.ndjson.gz"))
    team_forecasts = list(gz_records(output / "team-forecasts.ndjson.gz"))

    def fractions(row):
        d = row["pass_play"] + row["sack_play"] + row["scramble_play"]
        return {
            "neutral_dropback_share": row["neutral_dropback"] / row["neutral"]
            if row["neutral"]
            else None,
            "ordinary_dropback_share": d / (d + row["other_rush"])
            if d + row["other_rush"]
            else None,
            **{
                k: row[k]
                for k in (
                    "pass_att",
                    "rec_tgt",
                    "other_rush",
                    "sack_play",
                    "scramble_play",
                )
            },
        }

    for r in teams:
        r["met"] = fractions(r)
    history = {}

    def avg(h, endpoint, minn):
        vals = [x["met"][endpoint] for x in h if x["met"][endpoint] is not None]
        return fmean(vals) if len(vals) >= minn else None

    for r in teams:
        early = [
            q
            for q in teams
            if q["team"] == r["team"]
            and q["season"] == r["season"]
            and q["week"] < r["week"]
        ]
        history[r["event"], r["team"]] = (
            early,
            {k: avg(early, k, 2) for k in r["met"]},
        )
    counts = Counter()
    for r in team_forecasts:
        own, averages = history[r["event"], r["team"]]
        donors = [
            q
            for q in teams
            if q["season"] == r["season"]
            and q["week"] < r["week"]
            and q["opponent"] == r["opponent"]
        ]
        ownstyle = averages["ordinary_dropback_share"]
        eligible = []
        for q in donors:
            dh, dm = history[q["event"], q["team"]]
            style = dm["ordinary_dropback_share"]
            if style is None or ownstyle is None:
                continue
            eligible.append((q, dm, 1 / (1 + 4 * abs(ownstyle - style))))
        assert {q["event"] for q, m, w in eligible} == {
            d["event"] for d in r["donor_games"]
        }
        for k, got in r["forecasts"].items():
            chosen = [
                (q["met"][k] - dm[k], wt)
                for q, dm, wt in eligible
                if q["met"][k] is not None and dm[k] is not None
            ]
            base = avg(own, k, 3)
            inc = (
                sum(w * x for x, w in chosen) / (4 + sum(w for x, w in chosen))
                if len(chosen) >= 2
                else 0.0
            )
            value = max(0, base + inc)
            if k.endswith("share"):
                value = min(value, 1)
            assert isclose(value, float(f(got["analog"])), rel_tol=0, abs_tol=1e-12)
            counts["independent_analog_numeric_checks"] += 1
        counts["all_eligible_donor_memberships"] += len(eligible)
    preds = list(gz_records(output / "reception-forecasts.ndjson.gz"))
    by_week = defaultdict(list)
    laws = defaultdict(list)
    for r in preds:
        if r["player_supported"]:
            assert (f(r["targets_changed"]) - f(r["targets_base"])) * f(
                r["earlier_rate"]
            ) == f(r["shift"])
            counts["individual_propagation_checks"] += 1
        if "base" in r:
            assert 0 < f(r["changed"]) < 1 and 0 < f(r["base"]) < 1
            laws[
                r["game"],
                r["person"],
                r["source_revision"],
                r["literal_provider"],
                tuple(r["shift"]),
                r["role"],
            ].append((r["line"], f(r["changed"])))
            by_week[r["week"]].append(r)
    for comparable in laws.values():
        pairs = sorted(comparable)
        for (a, p), (b, q) in zip(pairs, pairs[1:]):
            if a != b:
                assert p >= q
                counts["monotone_distinct_thresholds"] += 1
    for order in gz_records(output / "ranked-orders.ndjson.gz"):
        candidates = []
        for r in by_week[order["week"]]:
            if order["population"] == "supported" and not (
                r["player_supported"] and r["analog_supported"]
            ):
                continue
            if (
                order["mask"] == "s80-broad"
                and not r["statistical"]
                or order["mask"] == "s80-strict-both-side"
                and not r["strict"]
            ):
                continue
            p = f(r[order["method"]])
            s = (p > F(1, 2)) - (p < F(1, 2))
            if order["mode"] == "fixed-website-side":
                a, b = r["full"], r["line"]
                s = 0 if a is None else (a > b) - (a < b)
            if not s:
                continue
            side = "over" if s == 1 else "under"
            if order["side"] not in ("mixed", side):
                continue
            candidates.append((p if s == 1 else 1 - p, r["case_id"], r["person"], side))
        chosen = {}
        for mass, cid, person, side in sorted(candidates, key=lambda v: (-v[0], v[1])):
            if person not in chosen:
                chosen[person] = [cid, side]
            if len(chosen) == 6:
                break
        assert list(chosen.values()) == order["members"]
        counts["ordered_rank_lists_reconstructed"] += 1
    for r in gz_records(output / "allocated-target-budgets.ndjson.gz"):
        assert f(r["remaining_share"]) + f(r["named_share"]) == 1
        counts["conserved_team_budgets"] += 1
    return dict(
        scope="Producer independent implementation of team analog point estimates, donor membership, individual propagation, rank lists, monotonicity and budget arithmetic; no independent upstream or external-recipient verification.",
        counts=counts,
        team_forecasts=len(team_forecasts),
        forecast_sha256=digest(output / "team-forecasts.ndjson.gz"),
        all_passed=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--private-out", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    a = p.parse_args()
    a.receipt.write_text(
        json.dumps(audit(a.evidence, a.private_out), sort_keys=True, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
