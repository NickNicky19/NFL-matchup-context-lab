import unittest
from fractions import Fraction

from lab.s77_qa import compare, exact, outcome, tally, unique
from lab.s77_qa_bands import label, reference
from lab.s77_qa_portfolios import ticket_count, ticket_reference
from lab.s77_qa_science import PriorReference, median_three
from lab.s77_qa_windows import law


class OriginalSelectionTests(unittest.TestCase):
    def test_later_book_and_threshold_are_independent_contracts(self):
        contract = lambda book, n: exact("g", "p", "pass_yd", book, n, "player_game")
        original = [contract("dk", 75.5), contract("sleeper", 76.5)]
        latest = [contract("sleeper", 75.5), contract("dk", 76.5)]
        self.assertEqual(compare(original, latest, 12)["exact_membership"], 0)

    def test_same_legs_can_change_order_and_first_six(self):
        a = list(range(12))
        b = a.copy()
        b[5], b[6] = b[6], b[5]
        self.assertEqual(
            compare(a, b, 12),
            {
                "left_slots": 12,
                "right_slots": 12,
                "exact_membership": 12,
                "same_ordinal": 10,
            },
        )
        self.assertEqual(compare(a, b, 6)["exact_membership"], 5)

    def test_duplicate_rejection_preserves_grading_denominator(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            compare(["athlete", "athlete"], ["athlete"], 12)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            unique([{"id": "a"}, {"id": "a"}], lambda r: r["id"])

    def test_zero_push_dnp_and_missing_action(self):
        self.assertEqual(outcome("under", 0, 0.5, "numeric"), "win")
        self.assertEqual(outcome("over", 0, 0, "numeric"), "push")
        self.assertEqual(
            outcome("under", None, 0.5, "statistical DNP"), "statistical_dnp"
        )
        self.assertEqual(outcome("under", None, 0.5, "unbound identity"), "unknown")
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            outcome("over", 0, 0.5, "dnp")
        with self.assertRaisesRegex(ValueError, "Invalid actual"):
            outcome("over", float("inf"), 0.5, "numeric")

    def test_whole_tickets_preserve_partial_and_unresolved(self):
        self.assertEqual(tally(["loss", "statistical_dnp"], 2)["whole"], "known_loss")
        self.assertEqual(tally(["statistical_dnp", "win"], 2)["whole"], "unresolved")
        self.assertEqual(tally(["loss"], 2)["whole"], "unfilled")
        self.assertEqual(tally(["win", "win"], 2)["venue_settled"], 0)


class ScientificReferenceTests(unittest.TestCase):
    def test_exact_boundary_keeps_mathematically_tied_fractions(self):
        means = {str(i): [Fraction(i)] * 3 for i in range(16)}
        means["3"] = [Fraction(1, 3), Fraction(2, 3), Fraction(9)]
        means["4"] = [Fraction(10, 3)] * 3
        ranked = reference(means)
        self.assertEqual(ranked["3"][0], ranked["4"][0])
        self.assertEqual(ranked["3"][1], Fraction(1, 4))
        self.assertEqual(label(ranked["4"][1]), "low")
        self.assertEqual(label(Fraction(3, 4)), "high")

    def test_window_law_averages_games_and_keeps_push(self):
        self.assertEqual(
            law([[0, 0, 20], [10], [20]], 10),
            (Fraction(110, 9), Fraction(4, 9), Fraction(2, 9), Fraction(1, 3)),
        )
        self.assertIsNone(law([[1, None], [None], [None], [1]], 0.5))

    def test_missing_snap_is_not_replaced_by_an_older_known_appearance(self):
        self.assertIsNone(
            median_three([{"snaps": 20}, {"snaps": None}, {"snaps": 25}, {"snaps": 35}])
        )
        self.assertEqual(median_three([{"snaps": 55}, {"snaps": 5}, {"snaps": 20}]), 20)

    def test_future_credits_and_input_order_do_not_change_prior_profile(self):
        schedule = []
        staff = []
        for w in range(1, 7):
            g = f"2026_{w:02}_A_B"
            schedule.append(
                dict(
                    season=2026,
                    week=w,
                    game=g,
                    home="B",
                    away="A",
                    kickoff=f"2026-09-{w:02}T12:00Z",
                )
            )
            staff.append(
                dict(
                    season=2026,
                    week=w,
                    game=g,
                    gsis="active",
                    team="A",
                    opponent="B",
                    role="RB",
                    snaps=24,
                    stats={"rush_yd": w},
                    group_qualified={"rush_yd": True},
                    appearance="Positive offensive participation",
                )
            )
        first = PriorReference(staff, schedule)
        changed = [
            r | {"stats": {"rush_yd": 10000}} if r["week"] >= 5 else r
            for r in reversed(staff)
        ]
        replay = PriorReference(changed, list(reversed(schedule)))

        def earlier(engine):
            n, r, _ = engine.opponent_stats(
                5, "RB", "rush_yd", 2.5, 24, "realized", "over"
            )
            i = engine.clubs.index("B")
            return int(n[i]), float(r[i])

        self.assertEqual(earlier(first), (4, 0.5))
        self.assertEqual(earlier(first), earlier(replay))

    def test_rank_first_38_slots_keep_empty_entries(self):
        o = {
            0: dict(gsis="p1", game="a", category="x", period="FULL", line=0.5),
            1: dict(gsis="p2", game="b", category="y", period="FULL", line=2.5),
        }
        pool = [(0, "under", 0.8, None), (1, "over", 0.7, None)]
        sizes = [6] * 3 + [2] * 10
        picks = ticket_reference(pool, o, sizes, "P3S2G1G4C6")
        self.assertEqual(sum(sizes), 38)
        self.assertEqual(picks[:3], [[0, 1], [0, 1], [0, 1]])
        self.assertTrue(all(x == [] for x in picks[3:]))
        scores = ticket_count(
            picks,
            sizes,
            {0: ("number", "0"), 1: ("dnp", None)},
            o,
            {0: "under", 1: "over"},
        )
        self.assertEqual(scores[2:5], [6, 32, 0])
        self.assertEqual(scores[13:19], [3, 0, 0, 3, 0, 0])
