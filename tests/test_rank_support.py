"""Qualification, bound, chronology and real public-frame checks for defensive support v2."""

from collections import defaultdict
import hashlib
import itertools
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lab import rank_support as rs
from lab.release import validate_pack


ROOT = Path(__file__).resolve().parents[1]


def case(**changes):
    row = dict(
        corrected=None,
        independent_value=0,
        source_conflict=False,
        gsis="bound-id",
        participation_state="Offensive snaps",
        category="pass_int",
        corrected_den=None,
        exposure_conflict=False,
    )
    row.update(changes)
    return row


class QualificationTests(unittest.TestCase):
    def test_verified_zero_requires_bound_participation(self):
        self.assertEqual(rs.qualifier(case(), 31)[:2], (0, 31))
        self.assertEqual(rs.qualifier(case(participation_state="Nonoffensive snaps only"), 0)[:2], (0, None))
        for label in ("Documented statistical DNP", "Unknown offensive participation", "Unbound person"):
            self.assertEqual(rs.qualifier(case(participation_state=label), 22)[:2], (None, None))
        self.assertEqual(rs.qualifier(case(gsis=None), 22)[:2], (None, None))
        self.assertEqual(rs.qualifier(case(independent_value=None), 31)[:2], (None, None))

    def test_conflicting_values_unknown_and_independent_denominator(self):
        self.assertEqual(rs.qualifier(case(corrected=2), 10)[:2], (None, None))
        self.assertEqual(rs.qualifier(case(source_conflict=True), 10)[:2], (None, None))
        self.assertEqual(rs.qualifier(case(independent_value=4), 2)[:2], (4, None))
        self.assertEqual(rs.qualifier(case(independent_value=-4, category="rush_yd"), 1)[:2], (-4, 1))
        r = case(independent_value=None, corrected=3, corrected_den=20, gsis=None)
        self.assertEqual(rs.qualifier(r, None)[:2], (3, 20))
        r["exposure_conflict"] = True
        self.assertEqual(rs.qualifier(r, None)[:2], (3, None))

    def test_broad_role_requires_all_three_sources(self):
        self.assertEqual(rs.confirmed_role("RB", "HB", {"RB"}), "RB")
        for b, s, r in (
            ("RB", "HB", set()),
            ("RB", "HB", {"RB", "WR"}),
            ("CB", "WR", {"WR"}),
            ("RB", "FB", {"RB"}),
        ):
            self.assertIsNone(rs.confirmed_role(b, s, r))

    def test_signed_ambiguous_credit_bounds(self):
        claims = [("RB", {"RB"}, 7), (None, {"RB", "FB"}, -3), (None, {"CB", "WR"}, 22)]
        self.assertEqual(rs.role_bounds("RB", 10, claims), (None, 14, 17))
        self.assertEqual(rs.role_bounds("TE", 10, claims), (None, 10, 10))
        self.assertEqual(rs.role_bounds("WR", 10, claims), (None, 10, 32))
        self.assertEqual(rs.role_bounds("RB", 10, [("RB", {"RB"}, 7), (None, {"WR", "CB"}, 0)]), (17, 17, 17))

    def test_rank_bounds_match_all_assignments_and_handle_interceptions(self):
        options = {"A": (2, 3), "B": (3, 3), "C": (1, 4), "D": (2, 2)}
        for desc in (False, True):
            outputs = [
                rs.rank(dict(zip(options, v)), desc)
                for v in itertools.product(*(range(lo, hi + 1) for lo, hi in options.values()))
            ]
            expected = {k: (min(r[k] for r in outputs), max(r[k] for r in outputs)) for k in options}
            self.assertEqual(rs.rank_bounds(options, desc), expected)
        self.assertEqual(rs.rank({"A": 1, "B": 1, "C": 0}, True), {"A": 1, "B": 1, "C": 3})

    def test_game_deletion_removes_both_opponents_and_preserves_row_order(self):
        observations = [
            ("A", "X", 1, 100),
            ("B", "X", 1, 200),
            ("A", "Y", 2, 10),
            ("B", "Z", 2, 5),
            ("C", "Q", 1, 18),
            ("C", "R", 2, 22),
        ]

        def compute(raw):
            totals = defaultdict(lambda: [0, 0])
            for t, e, w, v in raw:
                rs.add(totals, ("QB", "pass_yd"), t, e, w, "native", v)
            return rs.all_ranks(
                ("A", "B", "C"), ("QB", "pass_yd"), "native", totals, {"game": ["X"], "week": [1]}
            )

        a = compute(observations)
        self.assertEqual(a, compute(reversed(observations)))
        self.assertEqual(a["A"]["native_rank"], 2)
        self.assertEqual(a["A"]["native_game_min_rank"], 2)
        self.assertEqual(a["B"]["native_game_max_rank"], 1)
        self.assertEqual(a["C"]["native_week_min_rank"], 3)

    def test_separate_sql_readback_rejects_changed_reconciled_rank(self):
        c = dict(case(), opponent="A", position="QB", native=None, native_den=18, qualified_den=18)
        g = dict(opponent="A", position="QB", category="pass_int", original=2, strict=2)
        row = dict(team="A", position="QB", category="pass_int")
        for m in (
            "native",
            "native_rate",
            "overlay",
            "overlay_rate",
            "zero_only",
            "reconciled",
            "reconciled_rate",
            "group_v1",
            "group_v2",
        ):
            row[m] = None if m.startswith(("native", "overlay")) else 2 if m.startswith("group") else 0
            row[m + "_rank"] = 1 if row[m] is not None else None
        self.assertEqual(rs.reference_ranks([row], [c], [g]), 9)
        row["reconciled_rank"] = 2
        with self.assertRaisesRegex(ValueError, "SQL rank reference differs"):
            rs.reference_ranks([row], [c], [g])

    def test_reject_duplicate_and_future_records(self):
        base = dict(
            nflverse_game="2026_13_XXX_YYY", team="XXX", player_id="person", category="pass_yd", week=13
        )
        with self.assertRaisesRegex(ValueError, "out-of-scope"):
            rs.aggregate([base], [], [], None)
        native = dict(
            base,
            nflverse_game="game",
            event="bound",
            week=2,
            opponent="YYY",
            position="QB",
            gsis=None,
            appearance=False,
        )
        ledger = SimpleNamespace(
            espn={"bound": "game"}, games={"game": {"week": 2}}, sleeper={}, side=lambda *_: True
        )
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            rs.aggregate([native, native], [], [], ledger)
        with self.assertRaisesRegex(ValueError, "binding"):
            rs.aggregate([dict(native, event="wrong")], [], [], ledger)
        totals = dict(
            team="A",
            position="RB",
            category="rush_yd",
            event="game",
            provisional_sum=10,
            group_total=10,
            withheld=[],
        )
        with self.assertRaisesRegex(ValueError, "certified group total changed"):
            rs.game_revision(
                totals,
                {
                    ("game", "A"): [
                        dict(confirmed="RB", candidate_roles=["RB"], official_credits={"rush_yd": 1})
                    ]
                },
            )
        totals["withheld"] = ["unassigned team credit"]
        self.assertEqual(rs.game_revision(totals, {}), (None, None, None))


class RealFrameTests(unittest.TestCase):
    def test_public_case_reconciliation_and_all_512_original_ranks(self):
        pack = ROOT / "site/data/rank-support"
        verified = validate_pack(pack / "manifest.json")
        files = verified["datasets"][0]["partitions"]
        rows = [r for f in files for r in json.loads((pack / f["path"]).read_bytes())]
        self.assertEqual(len(rows), 512)
        # This detached digest binds all 512 pairs to the owner's pinned native partition.
        ranks = sorted(
            [r["team"], r["position"], r["category"], r["native_rank"], r["native_rate_rank"]] for r in rows
        )
        body = (json.dumps(ranks, separators=(",", ":")) + "\n").encode()
        self.assertEqual(
            hashlib.sha256(body).hexdigest(),
            "4ee98955b42187337f38582de3b7c2c8dc749820723aba78b63caacba967cd1f",
        )
        for r in rows:
            self.assertLessEqual(r["native_known"], r["overlay_known"])
            self.assertLessEqual(r["overlay_known"], r["reconciled_known"])
            self.assertEqual(r["appearances"], r["reconciled_known"] + r["unknown_after"])
            self.assertLessEqual(r["original_complete_games"], r["strict_complete_games"])
        self.assertEqual(sum(r["native_zeros"] for r in rows), 0)
        self.assertEqual(sum(r["reconciled_zeros"] for r in rows), 4703)
        self.assertEqual(sum(r["unknown_after"] for r in rows), 128)
        for key, expected in (
            (("QB", "pass_int"), (200, 421, 430, 431)),
            (("WR", "rush_rec_yd"), (142, 1551, 1745, 1753)),
        ):
            self.assertEqual(
                tuple(
                    sum(r[k] for r in rows if (r["position"], r["category"]) == key)
                    for k in ("native_known", "overlay_known", "reconciled_known", "appearances")
                ),
                expected,
            )
