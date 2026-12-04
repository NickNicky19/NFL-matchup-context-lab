import unittest
from datetime import datetime, timedelta, timezone

import numpy as np

from lab.s77_windows import Timeline
from lab.s78_grid import factors, designs
from lab.s78_forward_grid import summarize
from lab.s78_forward_grid_grade import evaluations


def timeline(mutate=False):
    schedule = []
    history = []
    for week in range(1, 19):
        # One other league game witnesses season week 8 while these two teams are on bye.
        t, o = ("BUF", "NYJ") if week == 8 else ("MIA", "NE")
        event = f"e{week}"
        kickoff = (
            datetime(2026, 9, 1, tzinfo=timezone.utc) + timedelta(weeks=week - 1)
        ).isoformat()
        schedule.append(
            dict(
                season=2026,
                week=week,
                event=event,
                home=t,
                away=o,
                kickoff=kickoff,
                completed=True,
            )
        )
        history.append(
            dict(
                season=2026,
                week=week,
                event=event,
                player=t + "-WR",
                role="WR",
                team=t,
                opponent=o,
                positive=True,
                snaps=42,
                values={
                    "rec": (9000 + week if mutate and week >= 14 else 1 + week % 3)
                },
            )
        )
    return Timeline(history, schedule)


def offer(week):
    return dict(
        offer_id="original-case",
        gsis="MIA-WR",
        team="MIA",
        opponent="NE",
        role="WR",
        season=2026,
        week=week,
        category="rec",
        line=1.5,
        game="game",
        methods={"raw": {"point": 2.1}},
    )


class WeeklyGrid(unittest.TestCase):
    def test_w14_and_w18_calendar_availability_and_actual_bye(self):
        for week in (14, 18):
            row = offer(week)
            feat = factors([row], timeline())
            width = week - 1
            self.assertTrue(np.isfinite(feat["P"][0, width, 0, 1]))
            self.assertTrue(np.isfinite(feat["D"][0, width, 0, 1]))
            if width < 17:
                self.assertTrue(np.isnan(feat["P"][0, width + 1, 0, 1]))
            # An identical calendar interval contains a bye for MIA and NE.
            self.assertTrue(np.isnan(feat["P"][1, width, 0, 1]))
            self.assertTrue(np.isnan(feat["D"][1, width, 0, 1]))
            self.assertTrue(np.isfinite(feat["P"][1, width - 1, 0, 1]))
            labels = summarize([row], feat)
            self.assertEqual(
                len(labels),
                (len(designs("calendar")) + len(designs("appearance-game"))) * 13,
            )
            no_contract = [r for r in labels if r["category"] == "fpts"]
            self.assertTrue(
                all(
                    r["eligible"] == r["common_expected_workload"] == 0
                    for r in no_contract
                )
            )

    def test_earlier_windows_invariant_to_same_week_and_future_changes(self):
        row = offer(14)
        a = factors([row], timeline())
        b = factors([row], timeline(True))
        for key in a:
            np.testing.assert_equal(a[key], b[key])

    def test_grid_grading_uses_original_order_and_proper_binary_loss(self):
        row = offer(14)
        feat = factors([row], timeline())
        with self.assertRaisesRegex(ValueError, "order"):
            evaluations(
                [row], feat, [{"offer_id": "different", "state": "over", "actual": 2}]
            )
        # Restrict the metric reference to one design; the production grid iterates 459.
        from unittest.mock import patch

        with patch("lab.s78_grid.designs", return_value=[(0, 0)]):
            calculated = evaluations(
                [row],
                feat,
                [{"offer_id": row["offer_id"], "state": "over", "actual": 2}],
            )
        one = next(
            r
            for r in calculated
            if r["clock"] == "calendar"
            and r["category"] == "ALL"
            and r["defense_family"] == "C"
        )
        mean = (feat["P"][0, 0, 0, 1] + feat["C"][0, 0, 0, 1]) / 2
        self.assertAlmostEqual(one["binary_brier"], (mean - 1) ** 2, places=8)
        self.assertEqual(one["support_games"], 1)
        self.assertIsNone(one["paired_game_interval"])
