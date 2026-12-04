import unittest
from copy import deepcopy
from fractions import Fraction
from random import Random

import numpy as np

from lab import s77_windows as w
from lab.s78_grid import BandPool, designs, exact_band, factors
from lab.s78_grid_score import band_stats, cluster_interval, numeric_metrics, paired


def schedule():
    return [
        dict(
            season=2026,
            week=i,
            event=f"event{i:02}",
            kickoff=f"2026-{i:03}T18:00:00Z",
            home="A",
            away="B",
            completed=True,
        )
        for i in range(1, 19)
    ]


def sample(week, player="p", value=None, snaps=35):
    return dict(
        season=2026,
        week=week,
        event=f"event{week:02}",
        player=player,
        team="A",
        opponent="B",
        role="RB",
        positive=True,
        snaps=snaps,
        values={"rush_yd": week if value is None else value},
    )


def offer(week, uid="case"):
    return dict(
        season=2026,
        week=week,
        team="A",
        opponent="B",
        gsis="p",
        role="RB",
        category="rush_yd",
        line=3.5,
        offer_id=uid,
    )


class ExtendedHistoryGrid(unittest.TestCase):
    def test_grid_includes_empty_and_asymmetric_cells_without_duplicates(self):
        for clock, total in (("calendar", 231), ("appearance-game", 228)):
            cells = designs(clock)
            self.assertEqual(len(set(cells)), total)
            self.assertTrue(
                all(
                    (p, d) in cells
                    for p in [0, *range(4, 18)]
                    for d in [0, *range(4, 18)]
                )
            )
            self.assertIn((3, 0), cells)

    def test_bye_unknown_stat_and_17th_appearance(self):
        history = [sample(i) for i in range(1, 18)]
        grid = factors([offer(18)], w.Timeline(history, schedule()))
        self.assertEqual(grid["P"][0, 17, 0, 0], 9.0)
        self.assertEqual(grid["P"][1, 17, 0, 4], 17)
        history[0]["values"]["rush_yd"] = None
        history.pop(2)
        short = factors([offer(18)], w.Timeline(history, schedule()))
        self.assertFalse(np.isfinite(short["P"][1, 17, 0, 0]))
        self.assertEqual(short["P"][0, 17, 0, 2:6].tolist(), [15, 16, 15, 16])
        self.assertAlmostEqual(short["P"][1, 16, 0, 0], (sum(range(1, 18)) - 4) / 15)

    def test_player_team_stratum_is_separate_from_the_main_history(self):
        history = [sample(i) for i in range(1, 8)]
        history[0].update(team="B", opponent="A")
        timeline = w.Timeline(history, schedule())
        players, _ = BandPool(timeline, 2026, 8, "RB", "rush_yd").window(
            "appearance-game", 7
        )
        self.assertNotIn(("p", "A"), players)
        self.assertEqual(
            timeline.player(2026, 8, "p", "RB", "rush_yd", "g", 7).known, 7
        )

    def test_exact_equal_game_averages_and_quartile_ties(self):
        history = [
            sample(1, value=0),
            sample(2, value=0),
            sample(2, "other", 3),
            sample(3, value=3),
        ]
        _, defenses = BandPool(
            w.Timeline(history, schedule()), 2026, 4, "RB", "rush_yd"
        ).window("calendar", 3)
        self.assertEqual(defenses["B"], (-1, 1.5))
        nums = sorted([Fraction(1)] * 8 + [Fraction(2)] * 8)
        self.assertEqual(exact_band(nums, Fraction(6, 6)), 0)
        self.assertEqual(exact_band(nums, Fraction(8, 4)), 2)
        self.assertEqual(exact_band(nums[:15], Fraction(1)), -1)

    def test_target_and_future_mutations_and_permutation_never_change_factors(self):
        rows = [sample(i) for i in range(1, 18)]
        original = factors([offer(9)], w.Timeline(rows, schedule()))
        mutated = deepcopy(rows)
        for r in mutated:
            if r["week"] >= 9:
                r["values"]["rush_yd"] = -999
                r["snaps"] = 1
        Random(78).shuffle(mutated)
        altered = factors([offer(9)], w.Timeline(mutated, list(reversed(schedule()))))
        for name in original:
            np.testing.assert_equal(original[name], altered[name])

    def test_reject_duplicate_games_or_nonhalfpoint_contract(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            w.Timeline([sample(1), sample(1)], schedule())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            factors([offer(5), offer(6)], w.Timeline([], schedule()))
        with self.assertRaisesRegex(ValueError, "Unsupported exact line"):
            factors([offer(5) | {"line": 3}], w.Timeline([], schedule()))

    def test_unknowns_unfilled_direction_ties_and_impossible_events(self):
        actual = np.array([2, 7, 4, np.nan])
        line = np.array([1.5, 7.5, 1.5, 1.5])
        pred = np.array([1.5, 7, 4, 0])
        probs = np.array([0.0, 0.5, np.nan, 0.9])
        r = numeric_metrics(actual, pred, probs, line)
        self.assertEqual(
            (r["eligible"], r["known"], r["supported"], r["scored"], r["directions"]),
            (4, 3, 3, 2, 2),
        )
        self.assertEqual(r["zero_mass"], 1)
        self.assertIsNone(r["log_loss"])
        self.assertEqual(r["binary_brier"], 0.625)
        self.assertEqual(r["multiclass_sum_brier"], 1.25)

    def test_paired_mask_and_game_dependent_bootstrap(self):
        truth = np.array([3, 1, 3])
        lines = np.full(3, 2.5)
        candidate = np.array([2.0, 2.0, np.nan])
        p = np.array([0.9, 0.1, np.nan])
        baseline = np.array([2.0, np.nan, 2])
        bp = np.array([0.5, np.nan, 0.3])
        v, mask = paired(truth, lines, candidate, p, baseline, bp)
        self.assertEqual(mask.tolist(), [True, False, False])
        self.assertEqual(v["n"], 1)
        self.assertAlmostEqual(v["delta_brier"], -0.24)
        self.assertFalse(v["directed"])
        self.assertIsNone(cluster_interval(np.zeros(12), np.zeros(12), 4))

    def test_band_counts_use_comparator_specific_case_mask(self):
        bb = np.array([8, 8, 8, 9])
        actual = np.array([5, 0, np.nan, 7])
        lines = np.full(4, 1.5)
        states = np.array(["known", "known", "statistical DNP", "known"])
        votes = [np.array([1, 0, 1, -1])]
        r = band_stats(bb, actual, lines, states, votes)
        self.assertEqual(r[8], [3, 2, 1, 1, 1, 0, 2, 1, 1, 1])
        self.assertEqual(r[9], [1, 1, 1, 0, 0, 0, 1, 1, 0, 1])


if __name__ == "__main__":
    unittest.main()
