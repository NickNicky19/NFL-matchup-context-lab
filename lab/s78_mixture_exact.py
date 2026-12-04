"""Source-derived rational empirical tail masses for ranking and threshold comparisons."""

from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import json

import numpy as np

from .s77_windows import ROOT, Timeline, digest, gz_records, history_frame, number, put
from .s78_mixtures import WEIGHTS, law_id

AMEND = ROOT / "reports/section78/mixtures-rational-registration.json"
AMEND_SHA = "c2c9a71646898d86fc6f554ad221a5e8a114083732cb0d989de0efbf7371b542"
AMEND_REV = "f8f85205c83eff64b348255dc08ac4232be72e86"
LEDGER = "exact-scores.ndjson.gz"


def protocol():
    if digest(AMEND) != AMEND_SHA:
        raise ValueError("Exact-rank protocol changed")
    return json.loads(AMEND.read_bytes())


def empirical_over(blocks, line):
    eligible = known = 0
    game_rates = []
    for observations in blocks:
        eligible += len(observations)
        available = [v for v in observations if number(v)]
        if any(int(v) != v for v in available) or Fraction(str(line)).denominator != 2:
            raise ValueError("Expected integer credits at an original half point")
        if available:
            known += len(available)
            game_rates.append(
                Fraction(sum(v > line for v in available), len(available))
            )
    if len(game_rates) < 3 or 5 * known < 4 * eligible:
        return None
    return sum(game_rates, Fraction()) / len(game_rates)


class EarlierCounts:
    def __init__(self, archive):
        source = archive / "materials/section77/intake"
        for fn, sha in protocol()["source_hashes"].items():
            if digest(source / fn) != sha:
                raise ValueError("exact-rank history or schedule changed")
        frame = history_frame(gz_records(source / "history.ndjson.gz"))
        schedule = (
            dict(g, completed=True) for g in gz_records(source / "schedule.ndjson.gz")
        )
        self.t = Timeline(frame, schedule)

    @lru_cache(maxsize=40000)
    def personal(self, s, w, player, role, cat, line, window):
        return empirical_over(
            [
                [r.values.get(cat)]
                for r in self.t.prior(s, w, player, role)
                if not window or r.week >= w - window
            ],
            line,
        )

    @lru_cache(maxsize=40000)
    def defensive(self, s, w, defense, role, cat, line, window, work):
        if not number(work) or work < 15:
            return None
        games = []
        for _, e in self.t.defense_blocks(s, w, defense, "c", window):
            group = self.t.peers[s, defense, role].get(e, ())
            games.append(
                [
                    r.values.get(cat)
                    for r in group
                    if number(r.expected) and 0.5 * work <= r.expected <= 2 * work
                ]
            )
        return empirical_over(games, line)

    def exact(self, row, window):
        s, w, player, role, cat, line = (
            row[k] for k in ("season", "week", "gsis", "role", "category", "line")
        )
        if not player or not self.t.calendar_ok(s, w, window):
            return None, None
        work = self.t.target_work(s, w, player, role)
        return self.personal(s, w, player, role, cat, line, window), self.defensive(
            s, w, row["opponent"], role, cat, line, window, work
        )


def exact_rows(c, archive):
    source = EarlierCounts(archive)
    for i, o in enumerate(c.rows):
        for name, window in (("all", 0), ("c08", 8)):
            personal, defense = source.exact(o, window)
            for weight in WEIGHTS:
                if weight == 100:
                    p = personal
                elif weight == 0:
                    p = defense
                elif personal is None or defense is None:
                    p = None
                else:
                    p = (weight * personal + (100 - weight) * defense) / 100
                method = law_id(name, weight)
                j = c.model_index[method]
                orig = c.probs[i, j, 0]
                if p is None:
                    if np.isfinite(orig):
                        raise ValueError("lost supported empirical mass")
                    continue
                if not np.isfinite(orig) or abs(float(p) - orig) > 1e-11:
                    raise ValueError(
                        "exact over law disagrees with original empirical forecast"
                    )
                q = max(p, 1 - p)
                side = 0 if p == Fraction(1, 2) else (1 if p > Fraction(1, 2) else -1)
                if c.sides[i, j] != side:
                    raise ValueError("a forecast direction changed")
                if side:
                    yield [o["case_id"], method, q.numerator, q.denominator]


def apply_scores(c, path):
    # All valid exact scores sort monotonically by this integer code. No floating
    # comparison is needed for either ordering or boundary qualification.
    by_arm = defaultdict(dict)
    for cid, name, num, den in gz_records(path):
        i = c.by_id[cid]
        if i in by_arm[name]:
            raise ValueError("duplicate exact ranking mass")
        by_arm[name][i] = Fraction(num, den)
    for name, values in by_arm.items():
        j = c.model_index[name]
        if set(values) != set(np.flatnonzero(c.sides[:, j])):
            raise ValueError("lost supported exact selection score")
        unique = sorted(set(values.values()))
        ranks = {v: i for i, v in enumerate(unique)}
        keys = np.full(len(c.offers), -1, dtype=int)
        for i, score in values.items():
            keys[i] = ranks[score]
        c.order_scores[name] = keys
        c.exact_levels[name] = unique


def freeze_scores(c, archive, out):
    put(out / LEDGER, exact_rows(c, archive), immutable=True)
    apply_scores(c, out / LEDGER)
