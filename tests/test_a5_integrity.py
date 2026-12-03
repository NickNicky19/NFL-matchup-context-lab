"""Boundary tests for missing labels and the official club-list evidence."""

import itertools
import unittest

from lab.a5_inactives import Article, verified_binding
from lab.a5_missing_bounds import binary_losses, envelope, point_extremes


class BoundsTests(unittest.TestCase):
    def test_unknowns_can_be_decisive_or_dnp(self):
        fixed = [1.25, -0.25]
        candidates = [(-2, 0), (0, 3), (-1, 1)]
        means = []
        for assignment in itertools.product(*[[None, *c] for c in candidates]):
            scores = fixed + [v for v in assignment if v is not None]
            means.append(sum(scores) / len(scores))
        self.assertEqual(envelope(fixed, candidates), [0.5, min(means), max(means)])

    def test_zero_count_and_signed_integer_yards(self):
        for candidate, baseline in [(-4.25, 2.25), (1.5, 8.75), (0.125, 0.125)]:
            for count in (True, False):
                support = range(0 if count else -50, 51)
                losses = [abs(candidate - y) - abs(baseline - y) for y in support]
                self.assertEqual(
                    point_extremes(candidate, baseline, count),
                    (min(losses), max(losses)),
                )

    def test_class_orientation_and_no_silent_probability_clip(self):
        self.assertEqual(binary_losses(0.75, "binary_brier"), (0.5625, 0.0625))
        with self.assertRaises(ValueError):
            binary_losses(1.0, "natural_log_loss")


class OfficialInactiveTests(unittest.TestCase):
    def test_no_backfill_outside_adjudicated_identity_and_clock(self):
        row = dict(
            player_id="10",
            gsis="bound",
            espn_id=None,
            event="101",
            game="2026_11_X_Y",
            team="Y",
            opponent="X",
            season=2026,
            week=11,
            category="rush_yd",
        )
        receipt = dict(
            player="10",
            gsis="bound",
            original_espn=None,
            espn="final",
            event="101",
            game=row["game"],
            team="Y",
            opponent="X",
            season=2026,
            week=11,
            categories=["rush_yd"],
            cohort="provider",
            position="RB",
            match_name="Bound Player",
            event_status="STATUS_FINAL",
            edition="statistical_dnp",
            statistic=None,
            venue_settlement=None,
            original_article_sha256="digest",
            article_collected_utc="clock",
        )
        match = [["X", "Y"], "Y", "RB", "boundplayer", ""]
        article = {"receipt": {"sha256": "digest", "collected_at": "clock"}}
        self.assertTrue(verified_binding(receipt, row, "provider", article, match))
        for change in [
            {"gsis": "other"},
            {"player_id": "other"},
            {"category": "rec"},
            {"espn_id": "already bound"},
            {"week": 12},
        ]:
            self.assertFalse(
                verified_binding(receipt, row | change, "provider", article, match)
            )
        self.assertFalse(verified_binding(receipt, row, "defense", article, match))
        self.assertFalse(
            verified_binding(
                receipt | {"article_collected_utc": "later"},
                row,
                "provider",
                article,
                match,
            )
        )
        self.assertFalse(
            verified_binding(
                receipt | {"venue_settlement": "void"}, row, "provider", article, match
            )
        )

    def test_only_current_week_named_team_list(self):
        p = Article(11)
        p.feed(
            '<a href="https://www.nfl.com/games/giants-at-cowboys-2026-reg-11">game</a>'
            "<h3>GIANTS</h3><ul><li>RB Test Player Jr.</li><li>QB A Backup (emergency QB)</li></ul>"
            "<ul><li>WR Outside List</li></ul><h3>49ERS</h3><ul><li>WR Wrong Club</li></ul>"
        )
        self.assertEqual(p.covered, {(("NYG", "DAL"), "NYG")})
        self.assertEqual(len(p.rows), 2)
        self.assertEqual(p.rows[0][3:5], ("testplayerjr", ""))
        self.assertTrue(p.rows[1][4])
        p = Article(9)
        p.feed(
            '<a href="/games/giants-at-cowboys-2026-reg-11"></a><h3>GIANTS</h3><ul><li>RB Test Player</li></ul>'
        )
        self.assertEqual(p.rows, [])
