import unittest
from fractions import Fraction as F

from lab import s83_max as source, s83_max_score as study


def sample(i, p, state="over", game="g1", athlete=None):
    return dict(
        case=str(i),
        tie=i,
        week=6,
        event=game,
        athlete=athlete or str(i),
        book="b",
        category="longest_reception",
        position="WR",
        support="qualified",
        previous_player_fallback=False,
        state=state,
        point_errors={},
        values={source.COUNT: F(p), source.PLAYER: F(1, 2), source.NEUTRAL: F(1, 2)},
    )


class Section83MaximumTests(unittest.TestCase):
    def test_exact_signed_tail_reuses_published_count_mixture(self):
        groups = [[-3, 0, 6], [-8, 1, 3, 12], [-1, 4, 18]]
        line = F(5, 2)
        p = source.exact_laws(groups, line)
        self.assertEqual(p[source.COUNT], 1 - (2 * F(1, 2) ** 3 + F(1, 2) ** 4) / 3)
        self.assertEqual(p[source.EMPIRICAL], 1)
        self.assertAlmostEqual(
            float(p[source.COUNT]),
            sum(w for x, w in source.original.max_law(groups) if x > line),
        )
        self.assertIsNone(source.exact_laws([[5], [6] * 20], line))
        self.assertIsNone(source.exact_laws([[0], [0], [0]], line))

    def test_earlier_weeks_team_role_and_staleness(self):
        schedule = {
            "g": dict(
                season=2026, week=6, game_type="REG", home_team="PIT", away_team="BUF"
            )
        }

        def row(w, t="PIT", role="WR"):
            return dict(
                season=2026,
                week=w,
                event=f"g{w}-{t}",
                team=t,
                position=role,
                gsis_id="p",
            )

        prior = [row(2), row(3), row(4)]
        key = ("PIT", "WR", "p")
        before = source.historical_index(prior, schedule, 6)
        self.assertEqual(before[key], prior)
        self.assertEqual(
            source.historical_index(
                prior + [row(6, "BUF"), row(7, "BUF")], schedule, 6
            ),
            before,
        )
        self.assertEqual(
            source.historical_index(
                prior + [row(5, "BUF"), row(5, "PIT")], schedule, 6
            ),
            {},
        )
        self.assertEqual(
            source.historical_index(prior + [row(5, "PIT", "TE")], schedule, 6), {}
        )

    def test_coherence_conflicts_are_rejected(self):
        def row(t, p):
            return dict(
                event="a",
                athlete="p",
                category="longest_rush",
                line=t,
                prob={source.COUNT: p},
            )

        source.check_coherence([row("3/2", "1/2"), row("5/2", "1/3")])
        with self.assertRaisesRegex(ValueError, "higher threshold"):
            source.check_coherence([row("3/2", "1/2"), row("5/2", "2/3")])
        with self.assertRaisesRegex(ValueError, "identical threshold"):
            source.check_coherence([row("3/2", "1/2"), row("3/2", "1/4")])

    def test_exact_rank_input_order_and_no_outcome_access(self):
        a = sample(3, "500000000000000001/1000000000000000000", athlete="same")
        b = sample(1, "1/2", athlete="same")
        c = sample(2, "1/2")
        for r in (a, b, c):
            del r["state"]
        for rows in ((a, b, c), (b, c, a)):
            fixed = study.rank_boards(
                rows, study.MASKS[0], source.COUNT, "fixed-side Over"
            )
            self.assertEqual(
                [r["case"] for r in next(iter(fixed.values()))[0]], ["3", "2"]
            )
            own = study.rank_boards(rows, study.MASKS[0], source.COUNT, "complete Over")
            self.assertEqual([r["case"] for r in next(iter(own.values()))[0]], ["3"])

    def test_unsupported_retains_requested_slots_and_prior_player_fallback(self):
        r = sample(8, "0", state="unknown")
        r["values"].pop(source.COUNT)
        r["support"] = "short"
        fixed = study.rank_boards([r], study.MASKS[0], source.COUNT, "fixed-side Over")
        out = study.list_stats(
            fixed, [r], "test", study.MASKS[0], source.COUNT, "fixed-side Over", "b"
        )
        self.assertEqual(
            (out["requested"], out["filled"], out["unknown"], out["unfilled"]),
            (6, 0, 0, 6),
        )
        out, _ = study.summarize([r], "test", study.MASKS[1], source.COUNT)
        self.assertEqual(
            (out["supported"], out["maximum_fallback_terms"], out["unknown"]), (1, 1, 1)
        )
        fixed = study.rank_boards([r], study.MASKS[1], source.COUNT, "fixed-side Over")
        out = study.list_stats(
            fixed, [r], "test", study.MASKS[1], source.COUNT, "fixed-side Over", "b"
        )
        self.assertEqual(
            (out["unknown"], out["losses"], out["confirmed_win_bounds"]), (1, 0, [0, 1])
        )

    def test_repeated_books_weight_one_underlying_outcome_and_zero_log_mass(self):
        a = sample(1, "1/4", "under")
        b = sample(2, "3/4", "under", athlete="1")
        c = sample(3, "0", "over", game="g2")
        summary, bins = study.summarize([a, b, c], "test", study.MASKS[0], source.COUNT)
        self.assertEqual(
            (summary["matched"], summary["events"], summary["zero_mass_failures"]),
            (3, 2, 1),
        )
        self.assertAlmostEqual(summary["binary_brier"], ((1 / 16 + 9 / 16) / 2 + 1) / 2)
        self.assertIsNone(summary["log_loss"])
        self.assertTrue(summary["log_loss_infinite"])
        self.assertEqual(sum(b["event_weight"] for b in bins), 2)

    def test_bootstrap_respects_single_week_or_single_game(self):
        self.assertIsNone(study.interval({"w6": [1, 6]}))
        self.assertEqual(study.interval({"g1": [0, 6], "g2": [0, 12]}, 4), [0, 0])

    def test_zero_or_negative_maximum_is_numerically_eligible(self):
        p = source.exact_laws([[-10, -3, 0, -2], [0, 0, 0], [-2, -2, -2]], F(-1, 2))
        self.assertEqual(p[source.EMPIRICAL], F(2, 3))
        self.assertGreater(p[source.COUNT], 0)
        self.assertLess(p[source.COUNT], 1)
