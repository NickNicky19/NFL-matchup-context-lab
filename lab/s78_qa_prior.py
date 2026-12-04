"""Independent cross-season recipient-side support, weight, and paired-score checks."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path
from functools import lru_cache

from .s77_qa import check, packed, unique
from .s78_qa_grid import digest, rows


def check_prior(private, public):
    pre = json.loads((private / "freeze.json").read_text())
    for filename, sha in pre["inputs"].items():
        check(digest(private / filename) == sha, "Different normalized source")
    for filename, field in [
        ("forecasts", "forecast_sha256"),
        ("grades", "grade_sha256"),
    ]:
        check(
            digest(private / (filename + ".ndjson.gz")) == pre[field],
            "Changed case evidence",
        )
    reports = json.loads((public / "carryover-results.json").read_text())
    observations = rows(private / "history.ndjson.gz")
    games = unique(rows(private / "schedule.ndjson.gz"), lambda x: x["game"])
    by_player = defaultdict(list)
    leagues = defaultdict(list)
    for h in unique(observations, lambda h: (h["game"], h["player"])).values():
        check(
            h["game"] in games
            and h["team"] in (games[h["game"]]["home"], games[h["game"]]["away"])
            and (h["season"], h["week"])
            == (games[h["game"]]["season"], games[h["game"]]["week"]),
            "Incorrect donor game, team or week",
        )
        by_player[h["player"], h["role"]].append(h)
        leagues[h["season"], h["role"]].append(h)
    floor = min(h["season"] for h in observations)
    labels = unique(rows(private / "grades.ndjson.gz"), lambda label: label["id"])
    tests = Counter()
    sums = defaultdict(lambda: [0, 0.0, 0.0, set(), set(), set()])
    total = Counter()

    @lru_cache(maxsize=4096)
    def league(year, week, role, cat, line):
        ys = [
            r["values"][cat]
            for r in leagues[year, role]
            if r["week"] < week and r["values"].get(cat) is not None
        ]
        return (
            []
            if not ys
            else [sum(ys) / len(ys), sum(v > line for v in ys) / len(ys), len(ys)]
        )

    def specs(case):
        y, w, cat, line, role = (
            case[k] for k in ("season", "week", "category", "line", "role")
        )
        seasons = defaultdict(list)
        for h in by_player[case["player"], role]:
            credit = h["values"].get(cat)
            if (
                credit is None
                or h["season"] > y
                or h["season"] == y
                and (h["team"] != case["team"] or h["week"] >= w)
            ):
                continue
            seasons[h["season"]].append(credit)
        current = seasons[y]
        if tuple(case["counts"]) != tuple(
            len(seasons[i]) for i in range(y, floor - 1, -1)
        ):
            raise ValueError("Different source support by season")
        methods = {"neutral": [None, 0.5, None]}
        if case.get("provider") is not None:
            methods["provider"] = [case["provider"], None, None]
        baseline = league(y, w, role, cat, line)
        if baseline:
            methods["league"] = baseline

        def add(key, years, weights):
            n = sum(len(seasons[j]) * v for j, v in zip(years, weights))
            a = sum(sum(seasons[j]) * v for j, v in zip(years, weights))
            s = sum(
                sum(i > line for i in seasons[j]) * v for j, v in zip(years, weights)
            )
            sq = sum(len(seasons[j]) * v * v for j, v in zip(years, weights))
            methods[key] = [a / n, s / n, n * n / sq]

        if len(seasons[y - 1]) >= 4:
            add("last_only", [y - 1], [1])
        if len(current) >= 4:
            add("current", [y], [1])
            for k in (1, 2, 3):
                ys = list(range(y, y - k - 1, -1))
                counts = [len(seasons[z]) for z in ys[1:]]
                n = sum(counts)
                if min(counts) < 1 or n < 4:
                    continue
                add("pooled_" + str(k), ys, [1] * len(ys))
                add("decay_" + str(k), ys, [Fraction(1, 2**i) for i in range(len(ys))])
                add("shrink4_" + str(k), ys, [1] + [Fraction(4, n)] * k)
            ys = list(range(y, floor - 1, -1))
            n = sum(len(seasons[z]) for z in ys[1:])
            if n >= 4:
                add("long_all", ys, [1] + [Fraction(4, n)] * (len(ys) - 1))
        return methods

    with gzip.open(private / "forecasts.ndjson.gz", "rt") as f:
        for line in f:
            c = json.loads(line)
            total[c["frame"]] += 1
            sample = int(hashlib.sha256(c["id"].encode()).hexdigest()[:8], 16) % 97 == 0
            if not sample and not (
                c["frame"] == "original_external" and c["category"] == "rec"
            ):
                continue
            tests["independently_reconstructed_cases"] += 1
            expected = specs(c)
            check(
                set(expected) == set(c["predictions"]),
                "Different eligible seasonal arms",
            )
            for arm, vector in expected.items():
                tests["eligible_reference_predictions"] += 1
                for value, actual in zip(vector, c["predictions"][arm]):
                    check(
                        actual is None
                        if value is None
                        else actual is not None
                        and math.isclose(
                            float(value), actual, rel_tol=1e-11, abs_tol=1e-11
                        ),
                        "Cross-season probability, point or effective support differs",
                    )
            a = labels[c["id"]]["actual"]
            if (
                c["frame"] == "original_external"
                and c["category"] == "rec"
                and a is not None
            ):
                for k in (1, 2, 3):
                    arm = "shrink4_" + str(k)
                    if arm not in expected:
                        continue
                    a1 = expected[arm][1]
                    a2 = expected["current"][1]
                    z = sums[arm]
                    z[0] += 1
                    z[1] += float((a1 - (a > c["line"])) ** 2)
                    z[2] += float((a2 - (a > c["line"])) ** 2)
                    z[3].add(c["game"])
                    z[4].add(c["player"])
                    z[5].add(c["week"])
    verified = {}
    for arm, (n, a, b, game, player, week) in sums.items():
        pairs = [
            r
            for r in reports["pairs"]
            if (r["frame"], r["category"], r["method"], r["baseline"])
            == ("original_external", "rec", arm, "current")
            and "brier" in r["metric"]
        ]
        check(len(pairs) == 1, "Missing reception paired reference")
        row = pairs[0]
        check(
            (row["matched"], row["games"], row["players"], row["weeks"])
            == (n, len(game), len(player), len(week)),
            "Different paired reception mask",
        )
        check(
            abs(a / n - row["method_value"]) < 1e-12
            and abs(b / n - row["baseline_value"]) < 1e-12,
            "Different paired Brier",
        )
        verified[arm] = dict(
            paired=n, candidate=a / n, baseline=b / n, games=len(game), weeks=len(week)
        )
    return dict(
        checked=dict(tests),
        entire_panel=dict(total),
        source_games=len(games),
        donor_games_with_players=len(set(h["game"] for h in observations)),
        receptions=verified,
        case_sha256=pre["forecast_sha256"],
        scope="All original reception cases and SHA256(case ID) prefix modulo 97 sample of the original and statistical frames. Known credits, time boundaries, own-team and role, complete specified prior seasons, ESS and paired scores independently rebuilt from normalized donors. Upstream historical source publication clocks remain retrospective.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--public", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    v = check_prior(a.private, a.public)
    a.out.write_bytes(packed(v) + b"\n")
    print(v)
