import json
import unittest
from copy import deepcopy
from pathlib import Path

from lab import a5_probability as prob
from lab import a5_probability_metrics as metric


def offers():
    rows = []
    for g in range(4):
        for i in range(3):
            rows.append(dict(id=3 * g + i, g=f"g{g}", origin="old", k="rush_yd", probability=(g + 1) / 5))
    return rows


def scored():
    return [
        dict(id=i, g=f"g{i // 2}", p=str(i), week=9 + i % 2, final=y, laws={"law": p, "neutral": 0.5})
        for i, (p, y) in enumerate(((0.7, 1), (0.7, 0), (0.2, 0), (0.8, 1), (0.8, "dnp"), (None, 1)))
    ]


class PregameControls(unittest.TestCase):
    def test_exclude_all_same_game_other_origins_future_labels_and_order(self):
        frame = offers()
        old = prob.forecast_only(frame)
        self.assertAlmostEqual(old[0][2], 0.6)
        self.assertEqual(old[0][3:], ("other games, same category", 9, 3))
        mutated = deepcopy(frame)
        for r in mutated:
            r.update(later_stat=2**25, final=0)
        mutated[1]["probability"] = 0
        mutated[2]["probability"] = 1
        mutated.append(dict(id=13, g="other", origin="next", k="rush_yd", probability=1))
        self.assertEqual(prob.forecast_only(list(reversed(mutated)))[0], old[0])
        self.assertEqual(prob.forecast_only(list(reversed(frame))), old)

    def test_category_then_issue_then_neutral_fallback_and_two_no_law_rows(self):
        frame = offers()
        frame[0]["k"] = "rare"
        self.assertEqual(prob.forecast_only(frame)[0][3], "other games, issue")
        small = frame[:6]
        self.assertEqual(prob.forecast_only(small)[0][2:], (0.5, "neutral fallback", 0, 0))
        frame[0]["probability"] = None
        self.assertEqual(prob.forecast_only(frame)[0], (None, None, None, "unavailable", 0, 0))
        for p in (float("nan"), -0.1, 1.0000001, True):
            with self.subTest(p=p), self.assertRaises(ValueError):
                prob.forecast_only([dict(frame[1], probability=p)])
        with self.assertRaises(ValueError):
            prob.forecast_only(frame + frame[:1])

    def test_weak_order_half_and_more_than_one_category_does_not_change_other_category(self):
        result = prob.forecast_only(offers())
        self.assertTrue(0 <= result[0][0] <= 1)
        self.assertEqual(result[0][0], 0.35)
        self.assertAlmostEqual(result[0][1], 0.30)
        self.assertLess(result[0][0], result[10][0])
        additions = [
            dict(id=20 + i, origin="old", g=f"g{i % 4}", k="other", probability=0.99) for i in range(14)
        ]
        self.assertEqual(result[0], prob.forecast_only(offers() + additions)[0])

    def test_inclusive_integer_rounding_and_reject_reverse_class_order(self):
        fit = {
            "banks": {"rush_yd|literal|1": {"e_cents": [0] * 15 + [100] * 15, "games": 8}},
            "intercepts": {"rush_yd|1": {"d": None}},
        }
        laws = {}
        for key in ("raw", "cal", "smooth"):
            laws["1_" + key] = [0.5, 0, 0.5]
        c = dict(k="rush_yd", line=3.5, points={"1": 3}, source="literal", probs=laws)
        self.assertEqual(
            prob.check_conversion([c], fit)["sorted_counts"]["raw_smooth_calibrated_verified"], 1
        )
        for invalid in ([0, 0.5, 0.5], [0.7, 0, 0.3], None):
            fail = deepcopy(c)
            fail["probs"]["1_raw"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                prob.check_conversion([fail], fit)

    def test_finite_natural_log_contract_zero_mass_dnp_abstention(self):
        rows = scored()
        z = metric.comparison(rows, "law", "neutral", "final", "primary")
        self.assertEqual(z["cases"], 4)
        self.assertEqual(z["games"], 2)
        # No target-game outcome may turn a missing forecast into a scored probability.
        self.assertAlmostEqual(
            z["binary_brier_difference"],
            sum((p - y) ** 2 - 0.25 for p, y in ((0.7, 1), (0.7, 0), (0.2, 0), (0.8, 1))) / 4,
        )
        self.assertEqual(z, metric.comparison(list(reversed(rows)), "law", "neutral", "final", "primary"))
        negative = deepcopy(rows)
        negative[0]["laws"]["law"] = 0
        q = metric.comparison(negative, "law", "neutral", "final", "primary")
        self.assertEqual(q["candidate_zero_mass"], 1)
        self.assertIsNone(q["natural_log_loss_difference"])
        self.assertEqual(q["log_loss_game_ci95"], [None, None])
        json.dumps(q, allow_nan=False)

    def test_decomposition_exact_no_game_fabricated_interval(self):
        rows = scored()
        d = metric.diagnostic(rows, "law", "final")
        self.assertAlmostEqual(d["brier_minus_neutral"], d["mean_squared_probability_error"] - 0.25)
        self.assertAlmostEqual(
            d["twice_mean_alignment"], d["twice_point_outcome_covariance"] + d["directional_bias_component"]
        )
        self.assertEqual(metric.joint_intervals([(rows[0], 0.1, 0.1, False, False)]), {})
        c = metric.confidence_cells(rows, "law", "final")
        under = next(v for v in c if v["side"] == "under" and v["group"] == "at_least" and v["low"] == 0.8)
        self.assertEqual(
            (under["issued"], under["graded"], under["hits"], under["game_ci95"]), (1, 1, 1, [None, None])
        )

    def test_conditional_source_residual_and_nonappearance(self):
        cases = [
            dict(
                id=i,
                p=str(i),
                g=str(i),
                week=9,
                k="rec",
                source="literal",
                points={"0": 0, "0.5": 0, "1": 0},
                actual_original=v,
                actual_later=v,
                actual_final=v,
                original=0 if v is not None else "dnp",
                later=0 if v is not None else "dnp",
                final=0 if v is not None else "dnp",
            )
            for i, v in enumerate((0, 1, None))
        ]
        fit = {"banks": {"rec|literal|1": {"games": 5, "e_cents": [0] * 15 + [100] * 15}}}
        result = metric.residual_checks(cases, fit)
        z = next(r for r in result if r["strength"] == "1" and r["view"] == "final")
        self.assertEqual(
            (z["cases"], z["eligible"], z["empirical_central80_coverage"], z["observed_sd"]), (2, 3, 1, 0.5)
        )
        self.assertFalse(next(r for r in result if r["strength"] == "0")["qualified_bank"])


class PublishedStudy(unittest.TestCase):
    def test_registered_source_replay_and_coverage(self):
        path = Path(__file__).resolve().parents[1] / "reports/audit5"
        p = json.loads((path / "probability-results.json").read_bytes())
        r = p["primary"]
        self.assertEqual((len(r), p["source_checks"]["source_order"]["verified_slots"]), (5, 192))
        self.assertEqual((p["editions"]["final"]["under"], p["editions"]["final"]["over"]), (1204, 1038))
        self.assertTrue(all(v["cases"] == 2242 and v["games"] == 56 for v in r))
        neutral = next(v for v in r if (v["candidate"], v["baseline"]) == (prob.CENTER, "neutral"))
        self.assertAlmostEqual(neutral["binary_brier_difference"], 0.0038262603781205936)
        self.assertLess(neutral["binary_brier_simultaneous_ci99"][0], 0)
        self.assertGreater(neutral["binary_brier_simultaneous_ci99"][1], 0)
        hi = json.loads((path / "probability-confidence.json").read_bytes())
        for v in hi:
            if (
                v["view"] == "final"
                and v["category"] == "all"
                and v["side"] == "chosen"
                and v["group"] == "at_least"
                and v["low"] == 0.90
            ):
                if v["arm"] in (prob.FIXED, prob.CENTER):
                    self.assertEqual((v["issued"], v["graded"], v["game_ci95"]), (0, 0, [None, None]))
                elif v["arm"] == "1_cal":
                    self.assertEqual((v["hits"], v["graded"]), (7, 21))
