import json
import unittest
from copy import deepcopy
from pathlib import Path

from lab import probability_diagnosis as d
from lab import probability_diagnosis_stats as s


def ref(week):
    return dict(
        week=week,
        source={"revision": "rev"},
        origin="same",
        decision_at="before",
        offers=[
            dict(game=f"g{week}", player="one", category="rec", book="b", line=2.5, period="player_game")
        ],
    )


def row(week, actual):
    return dict(
        week=week,
        event=f"g{week}",
        player_id="one",
        category="rec",
        book="b",
        line=2.5,
        grade="native" if actual is not None else "unknown",
        actual=actual,
    )


def eval_row(i, p, y, game):
    return dict(id=i, p=str(i), week=9 + (i % 4), g=game, later=y, laws={"candidate": p, "neutral": 0.5})


class PriorFrequencyTests(unittest.TestCase):
    def test_unseen_future_and_source_row_order_cannot_change_controls(self):
        frame = [ref(w) for w in (6, 7, 8, 9, 12)]
        cases = [row(w, w - 5) for w in (6, 7, 8, 9, 12)]
        a = d.training_controls(frame, cases, 7)
        # Late and same-target-week information cannot affect the already-closed earlier training vintage.
        altered = deepcopy(cases)
        for r in altered:
            if r["week"] > 7:
                r.update(actual=0, grade="verified")
        b = d.training_controls(frame[::-1], altered[::-1], 7)
        self.assertEqual(a, b)
        self.assertEqual(a[1]["counts"]["known"], 2)
        self.assertAlmostEqual(d.prior(a[0], "pooled", "rec", 2.5)[0], 0.5 / 3)

    def test_exact_offer_binding_and_reference_origin_are_required(self):
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            d.training_controls([ref(6)], [{**row(6, 1), "book": "wrong"}], 7)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            d.training_controls([ref(6)], [row(6, 1), row(6, 2)], 7)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            d.training_controls([ref(6), ref(6)], [row(6, 1)], 7)

    def test_unknown_outcome_cannot_add_a_prevalence_observation(self):
        counts, meta, rows = d.training_controls([ref(6), ref(7)], [row(6, 0), row(7, None)], 7)
        self.assertEqual(meta["counts"]["missing_grade"], 1)
        self.assertEqual((len(rows), counts["all",][0]), (1, 1))
        self.assertEqual(d.prior(counts, "category_line", "unseen", 5.5), (0.25, "pooled_fallback", 0))
        self.assertEqual(d.prior({}, "category", "rec", 2.5), (None, "unavailable", 0))

    def test_shrinkage_uses_earlier_exact_threshold_only(self):
        from collections import Counter

        counts = {
            ("all",): Counter({1: 5, 0: 5}),
            ("category", "rec"): Counter({1: 3, 0: 1}),
            ("line", "rec", 2.5): Counter({1: 1, 0: 1}),
        }
        p, status, n = d.prior(counts, "category_line", "rec", 2.5)
        self.assertAlmostEqual(p, (1 + 20 * 0.7) / 22)
        self.assertEqual((status, n), ("exact_line_shrunk", 2))


class CalibrationTests(unittest.TestCase):
    def test_constant_law_and_auc_ties(self):
        rows = [eval_row(i, 0.5, y, str(i)) for i, y in enumerate((0, 1, 1, "unknown", "dnp"))]
        t = s.score(rows, "candidate", "later")
        self.assertEqual((t["binary_brier"], t["auc"], t["linear_reliability_slope"]), (0.25, 0.5, None))
        self.assertEqual((t["unknown_outcomes"], t["statistical_dnps"], t["strict_decided"]), (1, 1, 0))
        self.assertAlmostEqual(t["calibration_bias"], 0.5 - 2 / 3)

    def test_sharp_probability_and_decomposition_use_the_original_values(self):
        rows = [
            eval_row(i, p, y, str(i)) for i, (p, y) in enumerate(((0.86, 1), (0.81, 0), (0.15, 0), (0.49, 1)))
        ]
        sc = s.score(rows, "candidate", "later")
        self.assertAlmostEqual(
            sc["binary_brier"],
            sc["brier_uncertainty"]
            - sc["brier_resolution"]
            + sc["brier_reliability"]
            + sc["brier_within_bin_remainder"],
        )
        self.assertAlmostEqual(
            sc["linear_reliability_intercept"] + sc["linear_reliability_slope"] * sc["mean_over"],
            sc["observed_over"],
        )
        a = s.score([eval_row(0, 1, 0, "g")], "candidate", "later")
        self.assertTrue(a["infinite_log_loss"])
        self.assertIsNone(a["natural_log_loss"])
        json.dumps(a, allow_nan=False)

    def test_threshold_is_inclusive_and_keeps_dnp_unknown_unissued_separate(self):
        rows = [
            eval_row(i, p, y, "one")
            for i, (p, y) in enumerate(
                ((0.85, 1), (0.85, "unknown"), (0.85, "dnp"), (0.84, 1), (0.5, 0), (None, "unknown"))
            )
        ]
        a = next(
            r
            for r in s.reliability_rows(rows, "candidate", "later")
            if r["side"] == "chosen" and r["group"] == "at_least" and r["low"] == 0.85
        )
        self.assertEqual(
            (a["eligible"], a["issued"], a["graded"], a["unknown"], a["statistical_dnp"]), (6, 3, 1, 1, 1)
        )
        self.assertEqual(a["game_ci95"], [None, None])
        self.assertEqual(a["observed_hit"], 1)

    def test_game_blocks_keep_frozen_order_after_materialized_row_permutation(self):
        rows = [
            eval_row(i, p, y, g)
            for i, (p, y, g) in enumerate(
                ((0.8, 0, "z"), (0.5, 1, "a"), (0.3, 0, "z"), (0.6, 1, "b"), (0.7, "unknown", "a"))
            )
        ]
        a = s.paired(rows, "candidate", "neutral", "later")
        b = s.paired(rows[::-1], "candidate", "neutral", "later")
        self.assertEqual(a, b)
        self.assertEqual(a["cases"], 4)
        self.assertEqual(a["games"], 3)

    def test_report_contract_preserves_population_and_statistical_scope(self):
        root = Path(__file__).resolve().parents[1] / "reports/audit4"
        x = json.loads((root / "probability-diagnosis.json").read_bytes())
        self.assertEqual(len(x["target_contracts"]), 12)
        self.assertEqual(sum(r["eligible"] for r in x["target_contracts"]), 2303)
        self.assertEqual(x["scientific_population"]["exact_venue_settlements"], 0)
        self.assertEqual(x["original_under_diagnosis"]["private_order"]["orders"], 96)
        self.assertEqual(
            x["reliability_digest"]["rows"],
            len(json.loads((root / x["reliability_digest"]["file"]).read_bytes())),
        )
        raw = next(
            r for r in x["score_panels"] if (r["view"], r["category"], r["arm"]) == ("later", "all", "0_raw")
        )
        self.assertEqual(
            (raw["available"], raw["graded"], raw["statistical_dnps"], raw["unknown_outcomes"]),
            (2301, 2198, 16, 89),
        )
