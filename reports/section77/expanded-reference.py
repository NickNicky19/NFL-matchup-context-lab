"""Independent arithmetic and subject-mask replay for the eight primary statistical contrasts."""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import mean

import numpy as np


def actual(row, target):
    if row is None:
        return None
    if target == "rb_first_five":
        carries = row["plays"]["longest_rush"]
        if row["periods"]["FULL"]["rush_att"] != len(carries):
            return None
        return sum(carries[:5]) if len(carries) >= 5 else "not reached"
    catches = row["plays"]["longest_reception"]
    if row["periods"]["FULL"]["rec"] != len(catches):
        return None
    return max(catches) if catches else "not reached"


def threshold(value):
    return int(value != "not reached" and value >= 20)


def projected(own, defense, week, window):
    if window is not None and week <= window:
        return None

    def eligible(w):
        return w < week and (window is None or w >= week - window)

    player = [h for w, h in own if eligible(w)]
    allowed = [mean(hits) for (w, e), hits in defense.items() if eligible(w)]
    if len(player) < 3 or len(allowed) < 3:
        return None
    return (mean(player) + mean(allowed)) / 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--expanded", required=True, type=Path, help="Audit 4 expanded derived inputs"
    )
    parser.add_argument("--private", required=True, type=Path)
    parser.add_argument("--public", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    players = json.loads((args.expanded / "derived_players.json").read_bytes())
    sched = json.loads((args.expanded / "derived_schedule.json").read_bytes())
    results = json.loads((args.public / "expanded-primary.json").read_bytes())
    home_names = {
        "LA": "LAR",
        "OAK": "LV",
        "SD": "LAC",
        "STL": "LAR",
        "JAC": "JAX",
        "WSH": "WAS",
    }

    def team(t):
        return home_names.get(t, t)

    summary = []
    for year in (2025, 2026):
        year_rows = [
            r
            for r in players
            if r["season"] == year
            and r["appearance"] == "Positive offensive participation"
        ]
        individuals = defaultdict(list)
        for r in year_rows:
            individuals[r["gsis_id"]].append(r)
        for target, roles in [
            ("rb_first_five", {"RB"}),
            ("receiver_longest", {"RB", "WR", "TE"}),
        ]:
            own = defaultdict(list)
            defense = defaultdict(lambda: defaultdict(list))
            actuals = {}
            for r in year_rows:
                if r["position"] not in roles:
                    continue
                label = actual(r, target)
                if label is None:
                    continue
                p, i, t, w, e = (
                    r["gsis_id"],
                    r["position"],
                    r["team"],
                    r["week"],
                    r["event"],
                )
                own[p, i, t].append((w, threshold(label)))
                defense[i, r["opponent"]][w, e].append(threshold(label))
                key = w, e, t, r["opponent"], i, p
                if key in actuals:
                    raise ValueError("duplicate independently graded subject")
                actuals[key] = label
            expected = set()
            for w in range(5, 19 if year == 2025 else 13):
                sides = {}
                for event, g in sched.items():
                    if (int(g["season"]), int(g["week"])) == (year, w):
                        away, home = team(g["away_team"]), team(g["home_team"])
                        sides[home] = (event, away)
                        sides[away] = (event, home)
                for p, hist in individuals.items():
                    pri = [r for r in hist if r["week"] < w]
                    if not pri:
                        continue
                    last = max(r["week"] for r in pri)
                    latest = {
                        (r["team"], r["position"]) for r in pri if r["week"] == last
                    }
                    if len(latest) != 1 or w - last > 4:
                        continue
                    ((tm, role),) = latest
                    if (
                        tm not in sides
                        or role not in roles
                        or sum((r["team"], r["position"]) == (tm, role) for r in pri)
                        < 3
                    ):
                        continue
                    e, op = sides[tm]
                    expected.add((w, e, tm, op, role, p))
            d = np.load(args.private / f"{year}-{target}-FULL.npz", allow_pickle=False)
            keys = [(int(k[1]), *k[2:]) for k in d["keys"]]
            if len(set(keys)) != len(keys) or set(keys) != expected:
                raise ValueError("Independent eligibility differs")
            outs, all_preds = d["outcomes"], d["forecast"]
            armids = {
                n: int(np.flatnonzero(d["arms"] == n)[0])
                for n in ("cal4", "cal8", "all_mix")
            }
            calc = defaultdict(list)
            compared = 0
            for key, o, f in zip(keys, outs, all_preds, strict=True):
                w, e, tm, op, role, p = key
                y = actuals.get(key)
                if y is None:
                    assert not np.isfinite(o).any()
                else:
                    assert o[1] == threshold(y) and o[2] == int(y != "not reached")
                    assert np.isnan(o[0]) if y == "not reached" else o[0] == y
                pred = {
                    n: projected(own[p, role, tm], defense[role, op], w, win)
                    for n, win in [("cal4", 4), ("cal8", 8), ("all_mix", None)]
                }
                for n, z in pred.items():
                    claimed = f[armids[n], 1]
                    if z is None:
                        assert np.isnan(claimed)
                    else:
                        assert math.isclose(z, claimed, rel_tol=0, abs_tol=1e-12)
                    compared += 1
                for n in ("cal4", "cal8"):
                    if (
                        y is not None
                        and pred[n] is not None
                        and pred["all_mix"] is not None
                    ):
                        calc[n].append(
                            (
                                (pred[n] - threshold(y)) ** 2,
                                (pred["all_mix"] - threshold(y)) ** 2,
                                p,
                                e,
                                w,
                            )
                        )
            for n, vals in calc.items():
                x, y, p, e, w = zip(*vals)
                repo = next(
                    row
                    for row in results["rows"]
                    if (row["season"], row["target"], row["model"]) == (year, target, n)
                )
                assert (len(vals), len(set(p)), len(set(e)), sorted(set(w))) == (
                    repo["matched"],
                    repo["players"],
                    repo["games"],
                    repo["weeks"],
                )
                for k, v in (
                    ("model_value", mean(x)),
                    ("reference_value", mean(y)),
                    ("difference", mean(x) - mean(y)),
                ):
                    assert abs(repo[k] - v) < 5.1e-9
            summary.append(
                dict(
                    season=year,
                    target=target,
                    independent_eligible=len(expected),
                    basis_forecasts_reopened=compared,
                    scored_contrasts=len(calc),
                )
            )
    audit = dict(
        schema="s77-expanded-independent-reference/1",
        scope="Direct independent reconstruction against original player and schedule rows. All primary case identities, known and undefined outcome states, both window and reference probability estimates, score masks, means and differences. Does not independently repeat bootstrap intervals or original source acquisition.",
        input_sha256=results["source_locks"],
        panels=summary,
    )
    args.out.write_text(json.dumps(audit, sort_keys=True, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    main()
