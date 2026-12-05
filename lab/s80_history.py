"""Read the saved Section 78 window laws and reconcile order with exact earlier donor counts."""
import argparse
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
from pathlib import Path

import numpy as np

from . import s77_windows as w
from .s78_grid import CLOCKS, SANITIZED_OFFERS
from .s78_mixture_exact import empirical_over

REG = w.ROOT / "reports/section80/history-registration.json"
REG_SHA = "6b668b2a37dfae94ea077630bd75e6262cf738fe8a2c868ad00da391e9796d79"
WINDOWS = (0, *range(4, 18))
WEEKS = tuple(range(5, 13))
CATEGORIES = ("all", *w.CATS)
SIDES = ("over", "under", "mixed")
CAPS = (1, 2, 3, 4, 5, 6, 10, 12, 20)


def checked(path, expected):
    if w.digest(path) != expected:
        raise ValueError(f"Unqualified input revision: {path.name}")
    return path


def config():
    return json.loads(checked(REG, REG_SHA).read_bytes())["inputs"]


def revision_rows(path, locks):
    return list(w.gz_records(checked(path, locks[path.name])))


def reconcile(component, frozen):
    if component is None and not np.isfinite(frozen):
        return
    if component is None or not np.isfinite(frozen) or abs(float(component) - frozen) > 1e-11:
        raise ValueError("Prior donor fraction and frozen component disagree")


def offer_sources(path, locks):
    # The owner transport retains the qualified presence signal used in S78.
    # Neither the order nor the readback includes source multiplier values.
    digest = w.digest(path)
    if digest not in (locks["offers.ndjson.gz"], SANITIZED_OFFERS):
        raise ValueError("Unqualified history offer archive")
    rows = list(w.gz_records(path))
    source_both = []
    for row in rows:
        pair = row["price_type"] == "Source multiplier"
        if digest != SANITIZED_OFFERS:
            present = row["over_price"] is not None and row["under_price"] is not None
            if present != pair:
                raise ValueError("Presence of source-reported sides changed")
        if pair and row["edition"] == "original_preslate":
            source_both.append(row["offer_id"])
    expected = "beaef2f2078780b614fe61ccd8b84c9a1a4d0d014f0a21026087a20b4fc3a065"
    if hashlib.sha256(w.encode(sorted(source_both))).hexdigest() != expected:
        raise ValueError("Source-side set differs from Section 78")
    return rows


class CertifiedLaws:
    def __init__(self, evidence):
        intake = evidence / "section77/intake"
        grid = evidence / "section78/grid"
        lock = config()
        checked(w.ROOT / "reports/section78/grid-registration.json", lock["grid_registration"])
        self.index = revision_rows(grid / "index.ndjson.gz", lock)
        quoted = offer_sources(intake / "offers.ndjson.gz", lock)
        by_id = {r["offer_id"]: r for r in quoted}
        if len(by_id) != len(quoted) or len(by_id) != len(self.index):
            raise ValueError("Offer identities differ")
        self.rows, self.positions = [], []
        for i, row in enumerate(self.index):
            src = by_id.pop(row["offer_id"])
            if any(src[k] != v for k, v in row.items()):
                raise ValueError("Source board binding differs")
            if row["edition"] == "original_preslate":
                self.rows.append(dict(row, source_both=src["price_type"] == "Source multiplier"))
                self.positions.append(i)
        if by_id:
            raise ValueError("Missing index case")
        with np.load(checked(grid / "features.npz", lock["features.npz"]), allow_pickle=False) as f:
            self.features = {k: f[k][:, :, self.positions, 1] for k in ("P", "C")}
        self.timeline = w.Timeline(
            w.history_frame(revision_rows(intake / "history.ndjson.gz", lock)),
            (dict(r, completed=True) for r in revision_rows(intake / "schedule.ndjson.gz", lock)),
        )

    @lru_cache(maxsize=64000)
    def player(self, season, week, pid, role, cat, line, axis, n):
        timeline = self.timeline
        if axis == 0 and not timeline.calendar_ok(season, week, n):
            return None
        earlier = timeline.prior(season, week, pid, role)
        if axis == 1 and n and len(earlier) < n:
            return None
        if axis == 0 and n:
            earlier = [r for r in earlier if r.week >= week - n]
        elif n:
            earlier = earlier[-n:]
        return empirical_over(([r.values.get(cat)] for r in earlier), line)

    @lru_cache(maxsize=64000)
    def defense(self, season, week, opp, role, cat, line, work, axis, n):
        timeline = self.timeline
        if not w.number(work) or work < 15:
            return None
        if axis == 0 and not timeline.calendar_ok(season, week, n):
            return None
        games = timeline.defense_blocks(season, week, opp, "c" if not axis else "g", n)
        if axis and n and len(games) < n:
            return None
        peers = timeline.peers[season, opp, role]
        blocks = ([r.values.get(cat) for r in peers.get(event, ())
                   if w.number(r.expected) and work * 0.5 <= r.expected <= work * 2]
                  for _, event in games)
        return empirical_over(blocks, line)

    def exact(self, row, axis, n):
        s, wk, pid, role, cat, line = (row[k] for k in ("season", "week", "gsis", "role", "category", "line"))
        if not pid:
            return None, None
        work = self.timeline.target_work(s, wk, pid, role)
        return (self.player(s, wk, pid, role, cat, line, axis, n),
                self.defense(s, wk, row["opponent"], role, cat, line, work, axis, n))

    def ledger(self):
        for axis, clock in enumerate(CLOCKS):
            for n in WINDOWS:
                for idx, row in enumerate(self.rows):
                    p, c = self.exact(row, axis, n)
                    reconcile(p, self.features["P"][axis, n, idx])
                    reconcile(c, self.features["C"][axis, n, idx])
                    if p is not None and c is not None:
                        q = (p + c) / 2
                        yield [clock, n, row["offer_id"], q.numerator, q.denominator]


def design_pairs():
    return [("own", n, None) for n in WINDOWS] + [
        ("adjacent", n, n-1) for n in range(5, 18)
    ] + [("against-all", n, 0) for n in WINDOWS if n]


def top_twenty(rows, ordered):
    seen = set()
    ids = []
    for i in ordered:
        pid = rows[i]["gsis"]
        if not pid:
            raise ValueError("Missing player on supported forecast")
        if pid not in seen:
            ids.append(i)
            seen.add(pid)
            if len(ids) == 20:
                break
    return ids


def membership(rows, ledger):
    lookup = {r["offer_id"]: i for i, r in enumerate(rows)}
    scores = defaultdict(dict)
    for clock, n, cid, numerator, denominator in w.gz_records(ledger):
        arm = scores[clock, n]
        i = lookup[cid]
        if i in arm:
            raise ValueError("Repeated frozen window law")
        arm[i] = Fraction(numerator, denominator)
    by_week = {week: {i for i,r in enumerate(rows) if r["week"] == week} for week in WEEKS}
    by_category = {category: {i for i,r in enumerate(rows) if r["category"] == category}
                   for category in w.CATS}
    by_category["all"] = set(range(len(rows)))
    quoted = {i for i,r in enumerate(rows) if r["source_both"]}
    for clock in CLOCKS:
        for contrast, window, ref in design_pairs():
            for mask in ("retained-threshold", "reported-both-sides"):
                base = set(range(len(rows))) if mask == "retained-threshold" else quoted
                for week in WEEKS:
                    universe = base & by_week[week]
                    joint = universe & scores[clock, window].keys()
                    if ref is not None:
                        joint &= scores[clock, ref].keys()
                    if not joint:
                        continue
                    for arm in (window,) if ref is None else (window,ref):
                        values = scores[clock, arm]
                        ordered = sorted(joint, key=lambda i: (-abs(values[i] - Fraction(1,2)), rows[i]["offer_id"]))
                        for category in CATEGORIES:
                            pool = joint & by_category[category]
                            possible = sum(i in by_category[category] for i in universe)
                            if not possible and category not in ("fpts", "anytime_td"):
                                continue
                            half = {i for i in pool if 2 * values[i] == 1}
                            selected = [i for i in ordered if i in pool and i not in half]
                            signal = {i: "over" if 2*values[i] > 1 else "under" for i in selected}
                            for side in SIDES:
                                candidates = [i for i in selected if side == "mixed" or signal[i] == side]
                                members = top_twenty(rows, candidates)
                                yield dict(clock=clock, contrast=contrast, window=window, ref=ref, arm=arm,
                                           mask=mask, week=week, category=category, side=side,
                                           eligible=possible, supported=len(pool), tied=len(half),
                                           directed=len(candidates), board_joint=len(joint),
                                           selection=[[rows[i]["offer_id"], signal[i]] for i in members])


def freeze(evidence, out):
    if out.resolve().is_relative_to(w.ROOT):
        raise ValueError("Private history ledgers must remain outside the public repository")
    source = CertifiedLaws(evidence)
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    score = out / "exact-window-masses.ndjson.gz"
    w.put(score, source.ledger(), immutable=True)
    orders = out / "window-orders.ndjson.gz"
    w.put(orders, membership(source.rows, score), immutable=True)
    receipt = {"registration": REG_SHA, "sources": config(),
               "exact_masses": w.digest(score), "orders": w.digest(orders)}
    (out / "pregrade.json").write_bytes(w.encode(receipt))
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("private", type=Path)
    args = parser.parse_args()
    print(json.dumps(freeze(args.evidence, args.private), sort_keys=True))
