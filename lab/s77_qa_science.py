"""Independent Section 77 eligibility, chronology and statistical scoring checks."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from functools import lru_cache
from fractions import Fraction
from pathlib import Path
from statistics import median

import numpy as np

from .s77_qa import ROOT, checked_json, check, outcome, packed, read_ndjson, sha, unique


def has_number(x):
    return type(x) in (int, float) and math.isfinite(x)


def median_three(history):
    if len(history) < 3 or any(not has_number(r["snaps"]) for r in history[-3:]):
        return None
    return median(r["snaps"] for r in history[-3:])


class PriorReference:
    """Array reductions by distinct (NFL game, defense) with no historical method code."""

    def __init__(self, people, schedule):
        games = unique(
            (s for s in schedule if s["season"] == 2026), lambda s: s["game"]
        )
        self.own = defaultdict(list)
        self.people = []
        self.snap = []
        self.expected = []
        self.game_team = []
        self.clubs = sorted({s[k] for s in games.values() for k in ("home", "away")})
        self.events = sorted(
            (s["game"], s[k]) for s in games.values() for k in ("home", "away")
        )
        codes = {k: i for i, k in enumerate(self.events)}
        ordered = sorted(
            (r for r in people if r["season"] == 2026),
            key=lambda r: (games[r["game"]]["kickoff"], r["gsis"]),
        )
        seen = set()
        for row in ordered:
            check(
                row["appearance"] == "Positive offensive participation",
                "Ineligible historical participation",
            )
            sc = games[row["game"]]
            check(
                sc["week"] == row["week"]
                and {row["team"], row["opponent"]} == {sc["home"], sc["away"]},
                "Role source game/opponent mismatch",
            )
            gkey = (row["game"], row["gsis"])
            check(gkey not in seen, "Duplicate GSIS game")
            seen.add(gkey)
            history = self.own[row["gsis"], row["role"], row["team"]]
            check(
                not history or history[-1]["week"] < row["week"],
                "Multiple player events in target week",
            )
            self.expected.append(median_three(history))
            self.snap.append(row["snaps"])
            self.people.append(row)
            history.append(row)
            self.game_team.append(codes[row["game"], row["opponent"]])
        self.game_team = np.array(self.game_team)
        self.week = np.array([r["week"] for r in self.people])
        self.role = np.array([r["role"] for r in self.people])
        self.work = {
            "realized": np.array(self.snap, dtype=float),
            "expected": np.array(self.expected, dtype=float),
        }
        self.club_idx = np.array([self.clubs.index(t) for g, t in self.events])
        self.sizes = [len(self.events), len(self.clubs)]
        self.values = {}
        self.role_ok = {}
        for cat in self.people[0]["stats"]:
            self.values[cat] = np.array(
                [r["stats"].get(cat) for r in self.people], dtype=float
            )
            self.role_ok[cat] = np.array(
                [r["group_qualified"].get(cat, False) for r in self.people], dtype=bool
            )

    def mask(self, w, role, category, estimate, basis):
        exposure = self.work[basis]
        return (
            (self.week < w)
            & (self.role == role)
            & self.role_ok[category]
            & np.isfinite(self.values[category])
            & (exposure >= estimate / 2)
            & (exposure <= estimate * 2)
        )

    @lru_cache(maxsize=24000)
    def opponent_stats(self, w, role, cat, line, estimate, basis, side):
        i = self.mask(w, role, cat, estimate, basis)
        y = self.values[cat][i]
        gids = self.game_team[i]
        n = np.bincount(gids, minlength=self.sizes[0])
        success = y > line if side == "over" else y < line
        hits = np.bincount(gids, weights=success, minlength=self.sizes[0])
        supported = n > 0
        team = self.club_idx[supported]
        ng = np.bincount(team, minlength=self.sizes[1])
        rates = np.full(self.sizes[1], np.nan)
        mass = np.bincount(
            team, weights=hits[supported] / n[supported], minlength=self.sizes[1]
        )
        np.divide(mass, ng, where=ng > 0, out=rates)
        tested = ng >= 3
        return ng, rates, tested

    def verify_witness(
        self, donor_games, w, role, cat, line, estimate, basis, side, opponent
    ):
        mask = self.mask(w, role, cat, estimate, basis)
        mask &= self.club_idx[self.game_team] == self.clubs.index(opponent)
        expected = defaultdict(list)
        for idx in np.flatnonzero(mask):
            person = self.people[idx]
            expected[person["game"]].append(
                (person["gsis"], float(self.work[basis][idx]), person["stats"][cat])
            )
        check(len(donor_games) == len(expected), "Witness games differ")
        examined = 0
        for game, n, gt, lt, eq, donors in donor_games:
            group = expected.pop(game)
            check(
                sorted(tuple(k) for k in donors)
                == sorted((p, work) for p, work, val in group),
                "Official peer membership or workload changed",
            )
            check(
                (n, gt, lt, eq)
                == (
                    len(group),
                    sum(v > line for _, _, v in group),
                    sum(v < line for _, _, v in group),
                    sum(v == line for _, _, v in group),
                ),
                "Peer-game credits differ",
            )
            examined += n
        return examined


def audit_pilot(root, pub, intake_receipt=None):
    ir = checked_json(intake_receipt or pub / "intake.json")["private_projections"]
    read = lambda name: read_ndjson(
        root / "intake" / (name + ".ndjson.gz"), ir[name]["gzip_sha256"]
    )
    offers = unique(read("offers"), lambda o: o["offer_id"])
    engine = PriorReference(read("history"), read("schedule"))
    scores = checked_json(root / "pilot/pilot-scores.json")
    ds = read_ndjson(
        root / "pilot/pilot-diagnostics.ndjson.gz",
        scores["private_diagnostics"]["gzip_sha256"],
    )
    quals = read_ndjson(
        root / "pilot/pilot-eligible.ndjson.gz",
        scores["private_qualifiers"]["gzip_sha256"],
    )
    m = lambda r: (r["offer_id"], r["first_week"], r["peer_basis"])
    selected = unique(quals, m)
    expected = set()
    rational_orders = {}
    for k, o in offers.items():
        if o["primary"]:
            for start in (5, 6):
                if o["week"] >= start:
                    for basis in ("realized", "expected"):
                        expected.add((k, start, basis))
    check(set(unique(ds, m)) == expected, "Missing or extra diagnostic")
    census = Counter()
    masks = defaultdict(Counter)
    for r in ds:
        oid, start, basis = m(r)
        o = offers[oid]
        k = o["category"]
        w = o["week"]
        line = o["line"]
        club = o["opponent"]
        nmin = start - 1
        check(
            r["run_minimum"] == nmin
            and r["edition"] == o["edition"]
            and w == r["week"],
            "Wrong lookback or edition",
        )
        if (
            not o["gsis"]
            or o["role"] not in ("QB", "RB", "TE", "WR")
            or k in ("anytime_td", "fpts")
        ):
            check(
                not r["qualified"] and m(r) not in selected,
                "Unqualified identity/category included",
            )
            continue
        hist = [p for p in engine.own[o["gsis"], o["role"], o["team"]] if p["week"] < w]
        recorded = [
            {
                "game": h["game"],
                "week": h["week"],
                "snaps": h["snaps"],
                "actual": h["stats"].get(k),
            }
            for h in hist
        ]
        check(
            recorded == r["player_games"],
            "Prior player games include different event, category, or snaps",
        )
        observed = [p["stats"].get(k) for p in hist if has_number(p["stats"].get(k))]
        n = len(observed)
        est = median_three(hist)
        check(
            (r["estimate_snaps"], r["player_n"], r["player_unknown"])
            == (est, n, len(hist) - n),
            "Prior history size or median differs",
        )
        v = [o["provider"], o["full"]]
        side = (
            ("under" if max(v) < line else "over" if min(v) > line else None)
            if all(has_number(z) for z in v)
            else None
        )
        check(side == r["side"], "Source base/full direction differs")
        good = False
        if side and est is not None:
            pred = lambda a: (a > line if side == "over" else a < line)
            hits = sum(pred(a) for a in observed)
            last = sum(
                pred(h["stats"][k]) for h in hist[-3:] if has_number(h["stats"].get(k))
            )
            check(r["last3_hits"] == last, "Last three chronology differs")
            ng, rates, valid = engine.opponent_stats(
                w, o["role"], k, line, est, basis, side
            )
            ti = engine.clubs.index(club)
            rate = rates[ti]
            g = int(ng[ti])
            rank = (1 + int(np.sum(rates[valid] > rate + 1e-12))) if g >= 3 else None
            check(
                r["defense_games"] == g
                and r["rankable_defenses"] == int(sum(valid))
                and rank == r["defense_rank"],
                "Independent distinct-game support or rank differs",
            )
            check(
                (not g and r["defense_rate"] is None)
                or abs(rate - r["defense_rate"]) < 1e-12,
                "Game-equal defensive rate differs",
            )
            side_count = 2 if side == "over" else 3
            fractional_hits = sum(
                (Fraction(x[side_count], x[1]) for x in r["defense_game_evidence"]),
                Fraction(),
            )
            meets = (5 * fractional_hits >= 3 * g) if g else False
            good = (
                int(line * 2) == line * 2
                and int(line * 2) % 2 == 1
                and n >= nmin
                and est >= 15
                and last >= 2
                and hits / n >= 0.6
                and g >= 3
                and valid.sum() >= 16
                and meets
                and 2 * rank <= valid.sum()
            )
            if r["qualified"] or int(oid[:6], 16) % 239 == 0:
                census["explicit_peer_game_witnesses"] += len(
                    r["defense_game_evidence"]
                )
                census["explicit_peer_player_game_witnesses"] += engine.verify_witness(
                    r["defense_game_evidence"],
                    w,
                    o["role"],
                    k,
                    line,
                    est,
                    basis,
                    side,
                    club,
                )
            if good:
                a = Fraction(hits + 2, n + 4)
                b = (fractional_hits + 2) / (g + 4)
                rational_orders[m(r)] = (
                    -min(a, b),
                    -(a + b) / 2,
                    -n,
                    -g,
                    o["event"],
                    o["player"],
                    k,
                    o["book"],
                    o["line"],
                    o["edition"],
                )
                check(
                    abs(r["rank_score"] - min(a, b)) <= 1e-12
                    and abs(r["rank_mean"] - (a + b) / 2) <= 1e-12,
                    "Beta smoothing or minimum support score differs",
                )
        check(
            bool(good) == r["qualified"] == (m(r) in selected),
            "Independently reconstructed eligibility differs",
        )
        if good:
            key = o["edition"], start, basis
            cohort = masks[key]
            cohort["selected"] += 1
            cohort["independently_identified_literal_provider"] += int(
                o["literal_provider"] is not None
            )
            cohort["confirmed_weekly_roster"] += int(
                o["identity_status"] == "weekly roster confirmed"
            )
        census["checked_eligible_or_abstained"] += 1
    # Label bodies are first opened after every earlier-only eligibility decision is verified.
    labs = unique(read("labels"), lambda r: r["offer_id"])
    rational_comparison = Counter()
    for p in scores["panels"]:
        start = p["first_week"]
        side = p["side"]
        cap = p["capacity"]
        basis = p["peer_basis"]
        pool = [
            s
            for s in selected.values()
            if (s["first_week"], s["peer_basis"], s["edition"])
            == (start, basis, p["edition"])
        ]
        byweek = []
        outcomes = Counter()
        empty = allhit = 0
        for w in range(start, 13):
            seq = sorted(
                (
                    s
                    for s in pool
                    if s["week"] == w
                    and (side in ("all", "mixed") or s["side"] == side)
                ),
                key=lambda s: s["sort_key"],
            )
            used = set()
            legs = []
            weekwin = 0
            for s in seq:
                if cap is not None and s["gsis"] in used:
                    continue
                used.add(s["gsis"])
                oid = s["offer_id"]
                legs.append(oid)
                label = labs[oid]
                y = outcome(
                    s["side"], label["actual"], offers[oid]["line"], label["state"]
                )
                outcomes[
                    {"statistical_dnp": "dnp", "unknown": "unresolved"}.get(y, y)
                ] += 1
                weekwin += int(y == "win")
                if cap is not None and len(legs) == cap:
                    break
            rational_seq = sorted(seq, key=lambda s: rational_orders[m(s)])
            rational_legs = []
            distinct = set()
            for q in rational_seq:
                if cap and q["gsis"] in distinct:
                    continue
                distinct.add(q["gsis"])
                rational_legs.append(q["offer_id"])
                if cap and len(rational_legs) == cap:
                    break
            rational_comparison["orders_compared"] += 1
            if legs != rational_legs:
                rational_comparison[
                    "uncapped_order_differences"
                    if cap is None
                    else "capped_order_differences"
                ] += 1
            if set(legs) != set(rational_legs):
                rational_comparison["membership_differences"] += 1
            byweek.append(legs)
            if cap:
                empty += cap - len(legs)
                allhit += int(cap == 6 and weekwin == cap)
        check(
            dict(outcomes) == p["outcome_counts"]
            and empty == p["empty_slots"]
            and (allhit if cap == 6 else None) == p["all_hit_sixes"]
            and sha(packed(byweek) + b"\n") == p["ordered_membership_sha256"],
            "Pilot order, grade, empty capacity or ticket changed",
        )
    return dict(
        offer_fields_excluding_prices_sha256=sha(
            b"".join(
                packed(
                    {
                        k: v
                        for k, v in o.items()
                        if k not in ("under_price", "over_price")
                    }
                )
                + b"\n"
                for _, o in sorted(offers.items())
            )
        ),
        checks=dict(census),
        external_groups=len(offers),
        feature_rows=len(ds),
        supported_memberships=len(quals),
        grade_rows=len(labs),
        scored_policies=len(scores["panels"]),
        exact_rational_untied_scores_and_tiebreaks=dict(rational_comparison),
        peer_bases=[
            "previously realized offensive snaps",
            "three earlier same-team and same-role player appearances",
        ],
        source_masks=[
            dict(edition=e, first_week=w, basis=b, **counts)
            for (e, w, b), counts in sorted(masks.items())
        ],
        grade_separation="No label body is read before rechecking admission. Source historical credits remain later-retained research evidence.",
        pilot_private_inputs=scores["private_diagnostics"]
        | {"qualifiers_gzip_sha256": scores["private_qualifiers"]["gzip_sha256"]},
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--public", type=Path, required=True)
    p.add_argument("--intake-receipt", type=Path)
    a = p.parse_args()
    res = audit_pilot(
        a.evidence / "section77", ROOT / "reports/section77", a.intake_receipt
    )
    a.public.write_bytes(packed(res) + b"\n")
    print(
        json.dumps(
            {
                k: res[k]
                for k in (
                    "feature_rows",
                    "supported_memberships",
                    "scored_policies",
                    "checks",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
