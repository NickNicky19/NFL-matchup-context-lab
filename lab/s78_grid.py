"""Factorized earlier-only player and defense windows at archived exact thresholds."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
from fractions import Fraction
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from . import s77_windows as w
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
REGISTRATION = ROOT / "reports/section78/grid-registration.json"
SANITIZED_OFFERS = "55659072b37e6cebc9e149d43b685b98041ea83cd8150cb1255dd3805886b6fa"
CLOCKS = ("calendar", "appearance-game")
LAW_FIELDS = ("mean", "p_over", "known", "eligible", "games", "blocks", "ess", "sd")
BAND_ORDER = ("low", "middle", "high")
INDEX_FIELDS = (
    "offer_id",
    "edition",
    "season",
    "week",
    "event",
    "game",
    "gsis",
    "team",
    "opponent",
    "role",
    "category",
    "line",
    "literal_provider",
)


def designs(clock):
    lengths = (*range(4, 18), 0)
    grid = [(p, d) for p in lengths for d in lengths]
    for n in [2, 3] if clock == "calendar" else [3]:
        grid.extend(((n, n), (n, 0), (0, n)))
    return grid


def exact_band(distribution, value):
    if value is None or len(distribution) < 16:
        return -1
    twice_position = bisect_left(distribution, value) + bisect_right(
        distribution, value
    )
    if 2 * twice_position <= len(distribution):
        return 0
    if 2 * twice_position >= 3 * len(distribution):
        return 2
    return 1


def clip_appearances(seq, clock, n, week):
    if not n:
        return seq
    if clock == "calendar":
        return [r for r in seq if r.week >= week - n]
    return seq[-n:] if len(seq) >= n else ()


class BandPool:
    """S77 band denominators have their own contract, distinct from the empirical laws."""

    def __init__(self, timeline, season, week, role, category):
        self.timeline, self.season, self.week = timeline, season, week
        self.role, self.category = role, category
        self.players = defaultdict(list)
        for s, player, r in timeline.own:
            if (s, r) == (season, role):
                for sample in timeline.prior(s, week, player, r):
                    self.players[player, sample.club].append(sample)
        self.defense = {}
        for team in timeline.clubs[season]:
            games = {}
            peers = timeline.peers[season, team, role]
            for _, event in timeline.defense_blocks(season, week, team, "c", 0):
                values = [
                    row.values[category]
                    for row in peers.get(event, ())
                    if w.number(row.values.get(category))
                ]
                if values:
                    games[event] = Fraction(sum(values), len(values))
            self.defense[team] = games

    def window(self, clock, n):
        t, s, week, cat = self.timeline, self.season, self.week, self.category
        if clock == "calendar" and not t.calendar_ok(s, week, n):
            return {}, {}
        players, defenses = {}, {}
        for key, appearances in self.players.items():
            rows = clip_appearances(appearances, clock, n, week)
            values = tuple(
                row.values[cat] for row in rows if w.number(row.values.get(cat))
            )
            if len(values) >= 3:
                players[key] = (Fraction(sum(values), len(values)), values)
        for team, game_values in self.defense.items():
            blocks = t.defense_blocks(
                s, week, team, "c" if clock == "calendar" else "g", n
            )
            if clock != "calendar" and len(blocks) < n:
                continue
            values = [game_values[event] for _, event in blocks if event in game_values]
            if len(values) >= 3:
                defenses[team] = sum(values, Fraction()) / len(values)
        p_means = sorted(q[0] for q in players.values())
        d_means = sorted(defenses.values())
        return (
            {
                k: (exact_band(p_means, m), float(m), vals)
                for k, (m, vals) in players.items()
            },
            {k: (exact_band(d_means, m), float(m)) for k, m in defenses.items()},
        )


def law_vector(law, line):
    if law.mean is None:
        point = probability = sd = np.nan
    else:
        point, probability, _, push = law.at(line)
        if push != 0.0:
            raise ValueError(
                "Expected exact half-point contract with integer statistical outcomes"
            )
        sd = math.sqrt(
            math.fsum(
                (v - point) ** 2 * (upper - lower)
                for v, upper, lower in zip(law.values, law.cdf, (0.0, *law.cdf[:-1]))
            )
        )
    return (
        point,
        probability,
        law.known,
        law.eligible,
        law.games,
        law.blocks,
        law.ess,
        sd,
    )


def factors(offers, timeline):
    if len({o["offer_id"] for o in offers}) != len(offers):
        raise ValueError("Duplicate source offer identity")
    shape = (len(CLOCKS), 18, len(offers))
    f = {name: np.full((*shape, len(LAW_FIELDS)), np.nan) for name in ("P", "D", "C")}
    f.update({name: np.full(shape, -1, dtype=np.int8) for name in ("PB", "DB")})
    f.update(
        {
            name: np.full(shape, np.nan)
            for name in (
                "band_player_mean",
                "band_defense_mean",
                "band_player_over",
                "band_player_under",
            )
        }
    )
    groups = defaultdict(list)
    for idx, o in enumerate(offers):
        if not isinstance(o["line"], (float, int)) or o["line"] % 1 != 0.5:
            raise ValueError("Unsupported exact line")
        if o["role"] in w.POSITIONS and o["category"] in w.CATS[:10]:
            groups[o["season"], o["week"], o["role"], o["category"]].append((idx, o))
    for (s, week, role, cat), cases in sorted(groups.items()):
        pool = BandPool(timeline, s, week, role, cat)
        for axis, clock in enumerate(CLOCKS):
            unit = "c" if clock == "calendar" else "g"
            limit = week - 1
            if axis:
                limit = max(
                    limit,
                    max(
                        (
                            len(timeline.prior(s, week, o["gsis"], role))
                            for _, o in cases
                        ),
                        default=0,
                    ),
                    max(
                        (
                            len(timeline.defense_blocks(s, week, team, "g", 0))
                            for team in timeline.clubs[s]
                        ),
                        default=0,
                    ),
                    max((len(rows) for rows in pool.players.values()), default=0),
                )
            for n in (0, *range(2 if axis == 0 else 3, min(17, limit) + 1)):
                players, defenses = pool.window(clock, n)
                for idx, o in cases:
                    opp, pid, line = o["opponent"], o["gsis"], o["line"]
                    pp = players.get((pid, o["team"]))
                    dp = defenses.get(opp)
                    if pp:
                        (
                            f["PB"][axis, n, idx],
                            f["band_player_mean"][axis, n, idx],
                            vals,
                        ) = pp
                        f["band_player_over"][axis, n, idx] = sum(
                            v > line for v in vals
                        )
                        f["band_player_under"][axis, n, idx] = sum(
                            v < line for v in vals
                        )
                    if dp:
                        f["DB"][axis, n, idx], f["band_defense_mean"][axis, n, idx] = dp
                    if not pid:
                        continue
                    workload = timeline.target_work(s, week, pid, role)
                    personal = timeline.player(s, week, pid, role, cat, unit, n)
                    generic = timeline.defense(s, week, opp, role, cat, unit, n)
                    comparable = timeline.defense(
                        s, week, opp, role, cat, unit, n, workload, "expected"
                    )
                    for name, law in (
                        ("P", personal),
                        ("D", generic),
                        ("C", comparable),
                    ):
                        f[name][axis, n, idx] = law_vector(law, line)
    return f


def freeze(source: Path, private: Path):
    if private.resolve().is_relative_to(ROOT):
        raise ValueError("Individual records require private storage")
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    expected = json.loads(REGISTRATION.read_text())["source"]
    for name in ("history", "schedule", "offers"):
        actual = w.digest(source / (name + ".ndjson.gz"))
        if actual != expected[name] and not (
            name == "offers" and actual == SANITIZED_OFFERS
        ):
            raise ValueError(f"Unexpected frozen {name} revision")
    offers = sorted(
        w.gz_records(source / "offers.ndjson.gz"),
        key=lambda r: (r["edition"], r["week"], r["offer_id"]),
    )
    timeline = w.Timeline(
        w.history_frame(w.gz_records(source / "history.ndjson.gz")),
        (dict(r, completed=True) for r in w.gz_records(source / "schedule.ndjson.gz")),
    )
    cache = factors(offers, timeline)
    w.put(
        private / "index.ndjson.gz",
        ({k: r[k] for k in INDEX_FIELDS} for r in offers),
        immutable=True,
    )
    path = private / "features.npz"
    with NamedTemporaryFile(dir=private, delete=False) as fh:
        temp = Path(fh.name)
        np.savez_compressed(fh, **cache)
    try:
        try:
            os.link(temp, path)
        except FileExistsError:
            if w.digest(temp) != w.digest(path):
                raise ValueError("Existing factorized predictions differ")
    finally:
        temp.unlink(missing_ok=True)
    receipt = dict(
        model="s78-independent-history-grid-v1",
        registration=w.digest(REGISTRATION),
        cases=len(offers),
        clocks=CLOCKS,
        lengths="index zero is all, unsupported axes are missing",
        dimensions=["clock", "length", "sorted offer", "field (for P,D,C)"],
        law_fields=LAW_FIELDS,
        band_values=["-1 unsupported", "0 low", "1 middle", "2 high"],
        index_sha256=w.digest(private / "index.ndjson.gz"),
        features_sha256=w.digest(path),
    )
    immutable_write(private / "pregrade.json", w.encode(receipt))
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", type=Path, required=True)
    parser.add_argument("--private", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(freeze(args.intake, args.private), sort_keys=True))
