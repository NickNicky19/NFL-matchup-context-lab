from copy import deepcopy
import unittest
from lab.s81a_expanded_law import forecast, grade


class ExpandedHistoricalTerms(unittest.TestCase):
    def setUp(self):
        self.term = dict(
            term_id="original",
            market="longest_reception",
            game="2026_09_A_B",
            week=9,
            entity="p1",
            team="A",
            opponent="B",
            threshold="7.5",
            state="historical_game_bound_clock_side_variant_unresolved",
            more=None,
            less=None,
            native_id=None,
            variant=None,
            period=None,
        )
        self.law = dict(
            event=self.term["game"],
            person="p1",
            target="receiver_longest",
            team="A",
            opponent="B",
            week=9,
            origin="historical_sequence",
            last_feature_week=8,
            forecasts={"x": dict(yards=[[5, 0.25], [8, 0.5]], nonqualification=0.25)},
        )
        self.credit = dict(
            event=self.term["game"],
            person="p1",
            team="A",
            opponent="B",
            position="RB",
            target="longest_reception",
            value=None,
            state="undefined",
        )

    def test_statistic_undefined_and_venue_unknown(self):
        rows = forecast([self.term], [self.law])
        self.assertAlmostEqual(rows[0]["law"]["x"]["binary"], 2 / 3)
        r, s = grade(rows, [self.term], [self.credit])
        self.assertEqual(r[0]["grade_state"], "undefined")
        self.assertEqual([x["objective"] for x in s], ["four_class_positive_use"])
        self.assertAlmostEqual(s[0]["brier"], 0.875)
        self.assertIsNone(rows[0]["more"])

    def test_missing_event_wrong_opponent_duplicate(self):
        missing = dict(self.term, game=None)
        self.assertEqual(forecast([missing], [self.law])[0]["status"], "no_exact_event")
        with self.assertRaisesRegex(ValueError, "opponent"):
            forecast([dict(self.term, opponent="C")], [self.law])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            forecast([self.term, self.term], [self.law])
        inactive = dict(self.term, threshold=None)
        self.assertEqual(
            forecast([inactive], [self.law])[0]["status"], "no_numeric_threshold"
        )

    def test_push_and_zero_mass_log_loss(self):
        terms = [dict(self.term, threshold="8")]
        r = forecast(terms, [self.law])
        _, scores = grade(r, terms, [dict(self.credit, value=8, state="known")])
        self.assertFalse(any(x["objective"] == "binary_decisive" for x in scores))
        bad = deepcopy(self.law)
        bad["forecasts"]["x"]["yards"] = [[5, 0.75]]
        r = forecast([self.term], [bad])
        _, scores = grade(r, [self.term], [dict(self.credit, value=8, state="known")])
        z = next(x for x in scores if x["objective"] == "binary_decisive")
        self.assertEqual(z["log_loss_state"], "positive_infinity")
        self.assertIsNone(z["log_loss"])
