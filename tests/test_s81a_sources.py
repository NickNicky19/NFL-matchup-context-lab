from decimal import Decimal
import unittest

from lab import s81a_sources as sources


class SourceQualification(unittest.TestCase):
    def outcome(self):
        return {
            "appeared": True,
            "article": {"market": "Longest Reception"},
            "weekly": {
                k: (
                    "1"
                    if k == "receptions"
                    else "13"
                    if k == "receiving_yards"
                    else "0"
                )
                for k in sources.PINS
            },
            "credits": [[11, 4]],
            "other_receiving_credits": [[16, 9]],
            "maximum": 4,
            "maximum_plays": [11],
            "independent_receiving": {"LONG": "4", "YDS": "13", "REC": "1"},
            "independent_rushing": {"YDS": "0"},
        }

    def test_nonreception_yards_have_separate_denominator(self):
        r = self.outcome()
        self.assertEqual(sources.statistic(r), 4)
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            sources.statistic(dict(r, other_receiving_credits=[]))
        with self.assertRaisesRegex(ValueError, "repeated"):
            sources.statistic(dict(r, credits=r["credits"] * 2))
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            sources.statistic(dict(r, maximum_plays=[16]))

    def test_fantasy_score_keeps_fractional_points(self):
        r = dict(self.outcome(), article={"market": "Fantasy Score"})
        self.assertEqual(sources.statistic(r), Decimal("2.3"))
        for k in (
            "rushing_2pt_conversions",
            "fumble_recovery_tds",
            "fumbles_lost_total",
        ):
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "Unresolved"):
                sources.statistic(dict(r, weekly=dict(r["weekly"], **{k: "1"})))
        with self.assertRaisesRegex(ValueError, "participation"):
            sources.statistic(dict(r, appeared=False))

    def test_line_from_another_player_is_never_admitted(self):
        metadata = '<script type="application/ld+json">{"@type":"Article","datePublished":"2026-12-01","dateModified":"2026-11-20"}</script>'
        html = (
            metadata
            + "<div>November 17, 2026</div><h3>Player A vs. Bears Projections for Week 11</h3><li>12.5 Longest Reception</li><p>Pick Player A!</p><h3>Another Player</h3><li>15.5 Longest Reception</li>"
        )
        lead = {
            "original_market_label": "Longest Reception",
            "source_stated_player": "Player A",
            "source_stated_opponent": "CHI",
            "quoted_line": "12.5",
        }
        src = {
            "source_stated_week": 11,
            "publisher_displayed_publication_date": "2026-11-17",
        }
        good = sources.quote_extract(html.encode(), lead, src)
        self.assertEqual(good["line"], "12.5")
        self.assertEqual(
            (good["displayed_date"], good["metadata_published"]),
            ("2026-11-17", "2026-12-01"),
        )
        with self.assertRaisesRegex(ValueError, "Exact quoted"):
            sources.quote_extract(html.encode(), dict(lead, quoted_line="15.5"), src)
