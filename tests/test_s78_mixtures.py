import json
import tempfile
import unittest
import hashlib
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from lab import s78_mixtures as mix
from lab import s78_mixture_scores as scores
from lab.s77_windows import encode, put


def example():
    rows = [dict(case_id=f"case-{i}") for i in range(6)]
    offers = [
        SimpleNamespace(
            i=i,
            cid=r["case_id"],
            week=5 if i < 3 else 6,
            category="rec",
            athletes=(f"p{i // 2}",),
            game=f"g{i // 2}",
            line=1.5,
        )
        for i, r in enumerate(rows)
    ]
    c = mix.Cube(rows, offers)
    y = SimpleNamespace(
        actual=np.array([2, 0, 2, 4, np.nan, np.nan]),
        side=np.array([1, -1, 1, 1, 0, 0]),
        known=np.array([1, 1, 1, 1, 0, 0], dtype=bool),
        proper=np.array([1, 1, 1, 0, 0, 0], dtype=bool),
        dnp=np.array([0, 0, 0, 0, 1, 0], dtype=bool),
        push=np.zeros(6, dtype=bool),
        settled=np.zeros(6, dtype=bool),
    )
    for i, po in enumerate((0.9, 1.0, 0.5, 0.8, 0.6, 0.7)):
        c.set(i, "all-p075", mix.law_values((2.0, po, 1 - po, 0.0)))
    return c, y


class FixedMixtureTests(unittest.TestCase):
    def test_registration_and_absent_contracts(self):
        self.assertEqual(mix.registry()["id"], "s78-exact-threshold-fixed-mixtures-v1")
        self.assertEqual(set(mix.CATEGORY[-2:]), {"anytime_td", "fpts"})
        self.assertEqual(len(mix.methods()), len(set(mix.methods())))

    def test_pure_and_partial_support(self):
        a = (6, 0.6, 0.3, 0.1)
        b = (2, 0.2, 0.6, 0.2)
        np.testing.assert_allclose(
            mix.interior(a, b, 75), (5, 0.5, 0.375, 0.125), atol=1e-14
        )
        self.assertEqual(mix.interior(a, None, 100), a)
        self.assertEqual(mix.interior(None, b, 0), b)
        self.assertIsNone(mix.interior(a, None, 75))
        self.assertIsNone(mix.interior(None, b, 25))

    def test_statistical_class_order_and_ties(self):
        self.assertEqual(mix.law_values((2, 0.1, 0.4, 0.5))[4:], ("under", 0.4))
        self.assertEqual(mix.law_values((50.0, 0.5, 0.5, 0))[4:], ("abstain", None))
        with self.assertRaises(ValueError):
            mix.checked_vec(dict(zip(mix.DIMS, [1, 0.3, 0.8, 0.2], strict=True)))

    def test_probability_vs_numeric_and_missing_labels(self):
        c, y = example()
        r = scores.metrics(
            c, y, c.model_index["all-p075"], np.arange(6), "mixed", "rec"
        )
        self.assertEqual(
            (r["known"], r["issued"], r["wins"], r["losses"], r["dnp"], r["unknown"]),
            (4, 5, 2, 1, 1, 1),
        )
        self.assertEqual(
            (r["points_scored"], r["probabilities_scored"], r["binary_n"]), (3, 3, 3)
        )
        self.assertAlmostEqual(r["binary_brier"], (0.01 + 1 + 0.25) / 3)
        self.assertAlmostEqual(r["multiclass_brier"], 2 * r["binary_brier"])
        self.assertEqual(
            (r["log_loss"], r["log_loss_state"], r["impossible"]), (None, "infinite", 1)
        )
        self.assertIsNone(
            scores.metrics(
                c, y, c.model_index["all-p075"], np.arange(6), "mixed", "all"
            )["mae"]
        )
        json.dumps(r, allow_nan=False)

    def test_common_mask_requires_support_but_not_agreement_or_decision(self):
        c, y = example()
        for i, name in (
            (0, "all-p100"),
            (0, "all-p000"),
            (0, "saved-raw"),
            (1, "all-p100"),
            (1, "saved-raw"),
        ):
            c.set(i, name, (6, 0.5, 0.5, 0.0, "abstain", None))
        np.testing.assert_equal(
            c.masks()["common-all"], [True, False, False, False, False, False]
        )
        y.known[:] = False
        self.assertTrue(c.masks()["common-all"][0])

    def test_weekly_order_and_unique_underlying_athlete(self):
        c, _ = example()
        pool = next(
            p
            for name, mask, w, side, p in c.pools()
            if (name, mask, w, side) == ("all-p075", "own", 5, "over")
        )
        self.assertEqual(pool, [1, 0])  # outcome on case-1 is irrelevant to its rank
        self.assertEqual(mix.unique_order(pool, c.offers), [1])
        self.assertEqual(mix.unique_order([1, 2, 4], c.offers, 2), [1, 2])
        self.assertFalse(any(k[0] == mix.NATIVE and k[3] == "mixed" for k in c.pools()))

    def test_exact_float_tie_and_order_permutation(self):
        c, _ = example()
        c.set(0, "all-p075", mix.law_values((2.0, 1.0, 0.0, 0.0)))
        pool = next(
            p
            for name, mask, w, side, p in c.pools()
            if (name, mask, w, side) == ("all-p075", "own", 5, "over")
        )
        self.assertEqual([c.offers[i].cid for i in pool], ["case-0", "case-1"])

    def test_intervals_keep_whole_blocks(self):
        groups = np.array(["a", "b", "c", "d", "d"])
        self.assertEqual(scores.interval(np.ones(5), groups, minimum=4), [1.0, 1.0])
        self.assertIsNone(scores.interval(np.ones(5), groups, minimum=5))
        self.assertEqual(
            scores.cluster_mean_interval(np.ones(5), groups, 4), [1.0, 1.0]
        )

    def test_frozen_forecast_tamper_stops_before_grade_or_opening_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            for name in mix.FROZEN:
                (p / name).write_bytes(b"initial")
            cells = {
                "registration": mix.REG_SHA,
                "revision": mix.REG_REV,
                "files": {n: mix.digest(p / n) for n in mix.FROZEN},
            }
            (p / "freeze.json").write_bytes(encode(cells))
            (p / mix.FROZEN[0]).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "altered frozen"):
                scores.score(p / "missing_grade_sources", p, p / "public")

    def test_rational_law_keeps_equal_game_shares_and_unknowns(self):
        from lab.s78_mixture_exact import empirical_over

        self.assertEqual(empirical_over([[2, 0], [2], [0, 0, 0]], 1.5), Fraction(1, 2))
        self.assertIsNone(empirical_over([[None], [2], [0, 0, 0]], 1.5))
        self.assertIsNone(empirical_over([[0, None, None], [0], [2]], 1.5))
        with self.assertRaises(ValueError):
            empirical_over([[2], [0], [2]], 1.6)

    def test_rational_sort_breaks_true_tie_by_stable_offer_id(self):
        from lab.s78_mixture_exact import apply_scores

        c, _ = example()
        higher = np.nextafter(0.75, 1)
        c.set(0, "all-p075", mix.law_values((2, 0.75, 0.25, 0.0)))
        c.set(1, "all-p075", mix.law_values((2, higher, 1 - higher, 0.0)))
        j = c.model_index["all-p075"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exact.ndjson.gz"
            # Both projected numbers represent 3/4. Include every active case in this arm.
            values = (
                Fraction(3, 4),
                Fraction(3, 4),
                None,
                Fraction(4, 5),
                Fraction(3, 5),
                Fraction(7, 10),
            )
            put(
                path,
                [
                    [c.offers[i].cid, "all-p075", q.numerator, q.denominator]
                    for i, q in enumerate(values)
                    if q is not None
                ],
            )
            apply_scores(c, path)
        self.assertEqual(c.order_scores["all-p075"][0], c.order_scores["all-p075"][1])
        self.assertGreater(c.score[1, j], c.score[0, j])
        pool = next(
            p
            for name, mask, w, side, p in c.pools()
            if (name, mask, w, side) == ("all-p075", "own", 5, "over")
        )
        self.assertEqual(pool, [0, 1])

    def test_both_side_evidence_is_bound_independently_of_outcomes(self):
        from lab.s78_mixture_side_support import side_support

        rows = [
            {"case_id": "a", "price_type": None},
            {"case_id": "b", "price_type": "Source multiplier"},
        ]
        sha = hashlib.sha256(encode(["b"])).hexdigest()
        np.testing.assert_equal(side_support(rows, sha), [False, True])
        np.testing.assert_equal(side_support(list(reversed(rows)), sha), [True, False])
        rows[0]["price_type"] = "Source multiplier"
        with self.assertRaisesRegex(ValueError, "source side population"):
            side_support(rows, sha)

    def test_duplicate_case_method_is_rejected(self):
        c, _ = example()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicates.ndjson.gz"
            row = ["case-0", "all-p075", 2, 0.9, 0.1, 0, "over", 0.9]
            put(path, [row, row])
            with self.assertRaisesRegex(ValueError, "duplicate frozen"):
                c.read_frozen(path)


if __name__ == "__main__":
    unittest.main()
