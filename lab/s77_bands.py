"""Fixed earlier production bands and predictive direction at original statistical thresholds."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
import hashlib
import json
from math import isfinite
from pathlib import Path
from fractions import Fraction
from statistics import mean

import numpy as np

from .selection_policy import encoded
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "reports/section77/matchup-bands-registration.json"
OFFENSE = "Positive offensive participation"


def read_rows(path):
    with gzip.open(path, "rt") as source:
        return [json.loads(line) for line in source]


def number(value):
    return type(value) in (float, int) and isfinite(value)


def side(value):
    return "over" if value > 0 else "under" if value < 0 else "abstain"


def band(ordered, value):
    if value is None or len(ordered) < 16:
        return "unsupported", None
    percentile = (bisect_left(ordered, value) + bisect_right(ordered, value)) / (
        2 * len(ordered)
    )
    return (
        "low" if percentile <= 0.25 else "high" if percentile >= 0.75 else "middle"
    ), percentile


class Earlier:
    def __init__(self, history):
        keys = [(r["season"], r["event"], r["gsis"]) for r in history]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate historical player-event")
        self.history = sorted(
            history, key=lambda r: (r["season"], r["week"], r["game"], r["gsis"])
        )

    @lru_cache(maxsize=1200)
    def reference(self, season, week, position, category):
        players = defaultdict(list)
        defenses = defaultdict(lambda: defaultdict(list))
        for r in self.history:
            if (
                r["season"] != season
                or r["week"] >= week
                or r["role"] != position
                or r["appearance"] != OFFENSE
            ):
                continue
            value = r["stats"].get(category)
            if number(value):
                exact = Fraction(str(value))
                players[(r["gsis"], r["team"])].append(exact)
                defenses[r["opponent"]][r["game"]].append(exact)
        players = {p: v for p, v in players.items() if len(v) >= 3}
        defense = {
            team: (mean(mean(v) for v in blocks.values()), len(blocks))
            for team, blocks in defenses.items()
            if len(blocks) >= 3
        }
        return (
            players,
            sorted(mean(v) for v in players.values()),
            defense,
            sorted(x[0] for x in defense.values()),
        )

    def predict(self, row):
        players, means, defenses, allowance = self.reference(
            *(row[k] for k in ("season", "week", "role", "category"))
        )
        prior = players.get((row["gsis"], row["team"]), [])
        defensive, games = defenses.get(row["opponent"], (None, 0))
        personal = mean(prior) if prior else None
        pband, ppercent = band(means, personal)
        dband, dpercent = band(allowance, defensive)
        line = row["line"]
        hits = sum(v > line for v in prior)
        misses = sum(v < line for v in prior)
        of = side(hits - misses) if prior else "abstain"
        raw = row["literal_provider"]
        return {
            k: row[k]
            for k in (
                "offer_id",
                "edition",
                "game",
                "week",
                "gsis",
                "category",
                "role",
                "line",
            )
        } | dict(
            player_band=pband,
            defense_band=dband,
            player_percentile=ppercent,
            defense_percentile=dpercent,
            player_observations=len(prior),
            defense_games=games,
            player_mean=float(personal) if personal is not None else None,
            defense_mean=float(defensive) if defensive is not None else None,
            player_over=hits,
            player_under=misses,
            player_direction=of,
            provider_direction=side(raw - line) if number(raw) else "abstain",
        )


def summarize(rows):
    known = [r for r in rows if r["actual_side"] in ("over", "under")]
    count = Counter(r["actual_side"] for r in rows)
    return dict(
        offers=len(rows),
        decisions=len(known),
        overs=count["over"],
        unders=count["under"],
        pushes=count["push"],
        dnp=count["statistical DNP"],
        unresolved=count["unresolved"] + count["unbound identity"],
        known_use_unconfirmed=count[
            "known statistical outcome; offensive use unconfirmed"
        ],
        athletes=len({r["gsis"] for r in rows if r["gsis"]}),
        games=len({r["game"] for r in rows if r["game"]}),
        weeks=sorted({r["week"] for r in rows}),
        distinct_athlete_game_statistics=len(
            {(r["gsis"], r["game"], r["category"]) for r in known}
        ),
        over_rate=count["over"] / len(known) if known else None,
        under_rate=count["under"] / len(known) if known else None,
    )


def interval(rows, cluster):
    blocks = defaultdict(list)
    for key, delta in rows:
        blocks[key[cluster]].append(delta)
    if len(blocks) < (4 if cluster == "game" else 2):
        return None
    sums = np.array([sum(blocks[k]) for k in sorted(blocks)])
    counts = np.array([len(blocks[k]) for k in sorted(blocks)])
    generator = np.random.default_rng(770304)
    idx = generator.integers(0, len(sums), size=(4000, len(sums)))
    sims = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return dict(
        clusters=len(blocks),
        marginal95=np.quantile(sims, [0.025, 0.975]).tolist(),
        family98_75=np.quantile(sims, [0.00625, 0.99375]).tolist(),
    )


def analyze(cases, labels):
    if len({r["offer_id"] for r in cases}) != len(cases) or set(labels) != {
        r["offer_id"] for r in cases
    }:
        raise ValueError("Prediction and grading populations differ")
    cells = defaultdict(list)
    primary = []
    for c in cases:
        label = labels[c["offer_id"]]
        if label["offensive_appearance"] and number(label["actual"]):
            actual = side(label["actual"] - c["line"])
            state = "push" if actual == "abstain" else actual
        else:
            state = label["state"]
        row = c | {"actual_side": state}
        for split, value in (
            ("all", "all"),
            ("category", c["category"]),
            ("role", c["role"]),
            ("week", c["week"]),
            ("line_signal", c["player_direction"]),
        ):
            cells[
                c["edition"], split, value, c["player_band"], c["defense_band"]
            ].append(row)
    for ed in sorted({c["edition"] for c in cases}):
        for sign, tail in (("over", "high"), ("under", "low")):
            rows = cells[ed, "all", "all", tail, tail]
            for cmp in ("player_direction", "provider_direction"):
                matched = [
                    r
                    for r in rows
                    if r["actual_side"] in ("over", "under")
                    and r[cmp] in ("over", "under")
                ]
                ws = sum(r["actual_side"] == sign for r in matched)
                base = sum(r["actual_side"] == r[cmp] for r in matched)
                dif = [
                    (r, int(r["actual_side"] == sign) - int(r["actual_side"] == r[cmp]))
                    for r in matched
                ]
                primary.append(
                    dict(
                        edition=ed,
                        direction=sign,
                        baseline=cmp,
                        **summarize(rows),
                        matched=len(matched),
                        matched_games=len({r["game"] for r in matched}),
                        matched_weeks=len({r["week"] for r in matched}),
                        matched_athletes=len({r["gsis"] for r in matched}),
                        band_wins=ws,
                        baseline_wins=base,
                        disagreement=sum(d != 0 for _, d in dif),
                        accuracy_difference=(ws - base) / len(matched)
                        if matched
                        else None,
                        game_block=interval(dif, "game"),
                        week_block=interval(dif, "week"),
                    )
                )
    return primary, [
        dict(edition=ed, split=split, value=value, player=p, defense=d, **summarize(r))
        for (ed, split, value, p, d), r in sorted(cells.items())
    ]


def run(source, owner, output):
    if owner.resolve().is_relative_to(ROOT):
        raise ValueError("Use private storage for individual predictions")
    model = Earlier(read_rows(source / "history.ndjson.gz"))
    cases = [model.predict(r) for r in read_rows(source / "offers.ndjson.gz")]
    private = gzip.compress(b"".join(encoded(c) for c in cases), mtime=0)
    immutable_write(owner, private)
    # Open labels only after persisting all original, outcome-blind feature and decision records.
    labels = read_rows(source / "labels.ndjson.gz")
    if len({r["offer_id"] for r in labels}) != len(labels):
        raise ValueError("Duplicate outcome identity")
    results, panels = analyze(cases, {r["offer_id"]: r for r in labels})
    output.write_bytes(
        encoded(
            dict(
                id="s77-player-production-by-defensive-allowance-v1",
                registration_sha256=hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
                inputs={
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (
                        source / (n + ".ndjson.gz")
                        for n in ("history", "offers", "labels")
                    )
                },
                private_predictions_sha256=hashlib.sha256(private).hexdigest(),
                cases=len(cases),
                primary=results,
                panels=panels,
                scope="Development-exposed statistical half-point directions in the earlier positive-offensive-appearance frame. Venue action and settlement unverified.",
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source", "owner", "output"):
        parser.add_argument("--" + k, type=Path, required=True)
    opts = parser.parse_args()
    run(opts.source, opts.owner, opts.output)
