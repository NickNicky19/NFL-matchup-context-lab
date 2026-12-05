import unittest
from fractions import Fraction
from lab.s82_editorial_shadow import orders
from lab.s81a_recovered import MODELS


class EditorialShadowOrder(unittest.TestCase):
    def test_statistical_order_limits_and_explicit_native_abstention(self):
        rows = []
        for athlete, case, side, number in (
            ("p", "alpha", "over", 4),
            ("p", "beta", "over", 5),
            ("q", "gamma", "under", 4),
        ):
            probability = Fraction(number, 6)
            p = probability if side == "over" else 1 - probability
            rows.append(
                dict(
                    athlete=athlete,
                    case=case,
                    status="supported",
                    event="G",
                    category="rec",
                    line="4.5",
                    laws={m: [str(1 - p), "0", str(p)] for m in MODELS},
                )
            )
        rows.append(dict(status="unsupported", case="td"))
        original = orders(rows)
        self.assertEqual(orders(rows[::-1]), original)
        self.assertEqual(original[0]["members"], ["beta"])
        self.assertEqual(original[1]["members"], ["gamma"])
        self.assertTrue(
            all(
                r["selectable_venue_slots"] == 0 and r["unfilled"] == 5
                for r in original
            )
        )

    def test_no_statistical_side_from_equality_or_elapsed_game(self):
        base = dict(
            athlete="a",
            case="case",
            event="G",
            category="rush_yd",
            line="25",
            status="supported",
            laws={m: ["2/5", "1/5", "2/5"] for m in MODELS},
        )
        self.assertTrue(
            all(r["unfilled"] == 6 for r in orders([base, dict(status="elapsed")]))
        )
