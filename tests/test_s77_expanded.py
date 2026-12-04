import itertools
import unittest

import numpy as np

from lab import s77_expanded as model


def series(values, weeks=None):
    weeks = range(1, len(values) + 1) if weeks is None else weeks
    return model.Series(
        [
            (week, f"g{week}", (value, 1, float(value >= 20), 0, 0, 0))
            for week, value in zip(weeks, values, strict=True)
        ]
    )


class Section77ExpandedTests(unittest.TestCase):
    def test_calendar_bye_complete_appearances_and_unavailable_twelve(self):
        history = series([5, 10, 20, 40], [1, 3, 4, 5])
        self.assertEqual(history.law(6, "cal", 4)[0][0], 70 / 3)
        self.assertEqual(history.law(6, "count", 4)[0][0], 75 / 4)
        self.assertIsNone(history.law(6, "count", 5))
        self.assertIsNone(history.law(12, "cal", 12))
        self.assertIsNone(history.law(6, "cal", 2))

    def test_same_week_and_future_mutation_with_permutation(self):
        a = series([1, 2, 3, 500, 600, 700])
        units = [
            (w, f"g{w}", np.array((v, 1, 0, 0, 0, 0)))
            for w, v in [(1, 1), (2, 2), (3, 3), (4, -999), (5, -60)]
        ]
        b = model.Series(list(reversed(units)))
        for arm in [("all", 0), ("decay", 3), ("count", 3), ("cal", 3)]:
            np.testing.assert_allclose(a.law(4, *arm)[0], b.law(4, *arm)[0])
        self.assertIsNone(a.law(3))

    def test_effective_sample_size_and_shrinkage(self):
        p = series([5, 10, 20, 40])
        self.assertEqual(p.law(5)[1], 4)
        self.assertLess(p.law(5, "decay", 3)[1], 4)
        earlier = series([2, 2, 2])
        result = model.prediction(
            5, 2026, p, earlier, None, earlier, "receiver_longest"
        )
        self.assertAlmostEqual(result[model.INDEX["prior_season_shrink3"], 0], 81 / 7)
        self.assertTrue(
            np.isnan(
                model.prediction(
                    5, 2025, p, earlier, None, earlier, "receiver_longest"
                )[model.INDEX["prior_season_shrink3"], 0]
            )
        )

    def test_joint_conditional_yardage_and_equal_game_weight(self):
        games = [(w, f"a{w}", (0, 0, 0, 0, 0, 0)) for w in range(1, 4)]
        none_reached = model.Series(games)
        reached = series([4, 18, 38])
        p = model.prediction(
            4, 2025, none_reached, reached, None, None, "rb_first_five"
        )[model.INDEX["all_mix"]]
        self.assertEqual(p[0], 20)
        self.assertAlmostEqual(p[1], 1 / 6)
        self.assertEqual(p[2], 0.5)
        self.assertEqual(model.ratio(-1, 2), -0.5)
        self.assertIsNone(model.ratio(0, 0))

    def test_defensive_repeated_teammates_equal_game(self):
        players = []
        for w, values in enumerate([[1, 9, 14, 20], [1], [0]], 1):
            for i, v in enumerate(values):
                players.append(
                    dict(
                        position="RB",
                        gsis_id=f"id{i}",
                        event=f"e{w}",
                        season=2026,
                        team="H",
                        opponent="A",
                        week=w,
                        periods={"FULL": {"rush_att": 1, "rush_yd": v}},
                    )
                )
        sp = model.Spec("rush_yards_per_carry", "FULL", 4, "RB")
        own, defense, league, obs = model.make_sources(list(reversed(players)), sp, {})
        v, n = defense[2026, "A", "RB"].law(4)
        self.assertEqual(n, 3)
        self.assertAlmostEqual(v[0], 4)  # game averages 11, 1, 0
        self.assertAlmostEqual(v[2], 0.25)
        with self.assertRaisesRegex(ValueError, "Repeated source"):
            model.make_sources(players + players[:1], sp, {})

    def test_unresolved_and_unqualified_do_not_become_numerical_zeros(self):
        r = dict(
            appearance="Positive offensive participation",
            periods={"FULL": {"rec": 0}},
            plays={"longest_reception": []},
            longest_reception=None,
        )
        sp = model.Spec("receiver_longest", "FULL", 20, "RB/TE/WR")
        self.assertEqual(model.measurement(r, sp, {}), (0, None))
        r["periods"]["FULL"]["rec"] = 1
        self.assertIsNone(model.measurement(r, sp, {}))
        r["plays"]["longest_reception"] = [0]
        r["longest_reception"] = 0
        self.assertEqual(model.measurement(r, sp, {}), (1, 0))

    def test_pair_masks_and_no_games_week_interval(self):
        x = np.array([[2.0, 1.0], [1.0, 4.0], [np.nan, 3.0]])
        r = model.pair_row(
            model.Spec("x", "FULL", 1, "QB"),
            2026,
            0,
            1,
            "MAE",
            "test",
            np.array([True, True, True]),
            x,
            ["a", "b"],
            (np.array([5, 5, 5]), np.array([0, 0, 1]), np.array(["a", "b", "c"])),
        )
        self.assertEqual(
            (r["matched"], r["players"], r["games"], r["weeks"]), (2, 2, 1, [5])
        )
        self.assertEqual(r["difference"], -1)
        self.assertIsNone(r["week_interval"])
        self.assertIsNone(r["game_interval"])

    def test_log_loss_preserves_zero_mass_and_half_count_classes(self):
        pred = np.array([[1, 1, 1, 0, 1, 0, 3, 3], [1, 1, 1, 0, 1, 0, 3, 3]])
        result = model.score_row(
            pred,
            np.array([[0.0, 0.0, 1.0], [1.0, 1.0, 1.0]]),
            np.array([7, 7]),
            np.array(["e", "f"]),
            np.array(["x", "y"]),
        )
        self.assertIsNone(result["log_loss"])
        self.assertEqual(result["log_loss_state"], "infinite")
        self.assertEqual(result["multiclass_zero_mass"], 1)
        self.assertEqual(result["multiclass_sum_brier"], 1.0)

    def test_matched_complements_keep_infinite_loss_and_different_point_errors(self):
        forecasts = np.array(
            [[[0, 1], [2, 0.5]], [[4, 0.8], [1, 0.8]], [[7, 0.5], [7, 0.5]]]
        )
        actual = np.array([[1, 0, 1], [2, 1, 1], [7, 1, 1]])
        which = np.array([True, True, False])
        groups = np.array([0, 1, 2])
        p = model.other_paired_scores(
            "binary Brier", forecasts, 0, 1, actual, which, groups, groups
        )
        self.assertEqual(p["log_loss"]["model_zero_mass"], 1)
        self.assertIsNone(p["log_loss"]["difference"])
        self.assertEqual(p["common_directions"]["matched"], 1)
        n = model.other_paired_scores(
            "MAE", forecasts, 0, 1, actual, which, groups, groups
        )
        self.assertAlmostEqual(n["rmse"]["difference"], np.sqrt(2.5) - 1, places=7)
        self.assertEqual(n["bias"]["model"], 0.5)

    def test_mixture_counts_and_attribution(self):
        self.assertEqual(len({n for n in model.NAMES}), len(model.NAMES))
        for a, b in itertools.product((4, 8, 12), repeat=2):
            self.assertIn(f"own{a}_def{b}", model.NAMES)
        h = series([3, 5, 7, 9])
        x = model.prediction(5, 2026, h, None, None, None, "qb_pass")
        self.assertTrue(np.isfinite(x[model.INDEX["own_all"], 0]))
        self.assertFalse(np.isfinite(x[model.INDEX["all_mix"], 0]))
        self.assertFalse(np.isfinite(x[model.INDEX["defense_all"], 0]))


if __name__ == "__main__":
    unittest.main()
