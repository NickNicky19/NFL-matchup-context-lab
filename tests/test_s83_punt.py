import json
from pathlib import Path
import unittest

from lab.s83_punt import (
    MODELS,
    band,
    forecast_season,
    intervals,
    qualified_groups,
    rank_teams,
)
from lab.s83_punt_inputs import EXPECTED_REG, REG, pbp_components
from lab.s77_windows import digest


def row(week, team, opponent, actual):
    return dict(
        season=2025,
        week=week,
        event=f"2025_{week:02d}_A_B",
        team=team,
        opponent=opponent,
        actual=actual,
        drives=11,
        drive_endings={"Punt": 4, "Touchdown": 7},
        epa_known=44,
        epa_sum=2.5,
        plays=44,
    )


def play(pid, drive, kind, **changes):
    base = dict(
        game_id="g1",
        play_id=str(pid),
        season_type="REG",
        week="4",
        posteam="A",
        defteam="B",
        play_type=kind,
        play_deleted="0",
        two_point_attempt="0",
        qb_kneel="0",
        qb_spike="0",
        epa="0.333",
        fixed_drive=drive,
        drive="backup",
        fixed_drive_result="Punt",
    )
    return base | changes


class PuntContracts(unittest.TestCase):
    def test_registration_and_published_population(self):
        self.assertEqual(digest(REG), EXPECTED_REG)
        src = Path(__file__).resolve().parents[1] / "reports/section83"
        results = json.loads((src / "punt-results.json").read_bytes())
        site = json.loads((src / "punt-site.json").read_bytes())
        self.assertEqual(results["site_sha256"], digest(src / "punt-site.json"))
        self.assertEqual(
            results["original_memberships_and_three_forecasts_matched"], 588
        )
        self.assertEqual(results["heldout_table_reproduction"]["teams_sides"], 64)
        self.assertEqual(len(site["groups"]), 18)
        self.assertEqual(sum(r["sample"] for r in site["groups"]), 588)
        self.assertEqual(sum(e["primary"] for e in site["effects"]), 6)
        self.assertTrue(
            all(r["family_size"] == 6 for r in site["effects"] if r["primary"])
        )

    def test_future_and_same_week_mutation(self):
        frame = [
            r for w in range(1, 8) for r in (row(w, "A", "B", w), row(w, "B", "A", 1))
        ]
        ex = forecast_season(frame)[0]
        modified = [
            r if r["week"] < 6 else dict(r, actual=83, drives=1200, epa_sum=4400)
            for r in frame
        ]
        new = forecast_season(modified[::-1])[0]
        self.assertEqual(forecast_season(frame[::-1])[0], ex)
        for orig, updated in zip(ex[:2], new[:2], strict=True):
            self.assertEqual(orig["week"], 6)
            self.assertNotEqual(orig["actual"], updated["actual"])
            self.assertEqual(
                {k: v for k, v in orig.items() if k != "actual"},
                {k: v for k, v in updated.items() if k != "actual"},
            )
        self.assertNotEqual(ex[2]["pred"], new[2]["pred"])
        a = ex[0]
        # B facing A's offense in prior meetings forced A's punt counts. Bidirectionally indexed league is 2.
        self.assertEqual(a["pred"], dict(zip(MODELS, [2, 3, 3, 2.5], strict=True)))
        self.assertEqual(a["own"]["known_punt_games"], 5)
        self.assertEqual(a["league_games"], 10)
        self.assertEqual(a["latest_feature_week"], 5)

    def test_known_zero_missing_and_byes(self):
        frame = [
            r
            for w, n in [(1, None), (3, 0), (4, 2), (6, 3)]
            for r in (row(w, "A", "B", n), row(w, "B", "A", 2))
        ]
        cases = forecast_season(frame)[0]
        a = next(r for r in cases if r["team"] == "A")
        self.assertEqual(a["own"]["games"], 3)
        self.assertEqual(a["own"]["known_punt_games"], 2)
        self.assertEqual(a["own"]["mean_punts"], 1)
        self.assertFalse(a["pred"])
        self.assertIsNone(a["offense_group"])
        self.assertEqual(a["league_games"], 5)

    def test_wrong_and_duplicate_game_identity(self):
        with self.assertRaisesRegex(ValueError, "Incomplete reciprocal"):
            forecast_season([row(6, "A", "B", 2), row(6, "B", "C", 3)])
        with self.assertRaisesRegex(ValueError, "Invalid team-game"):
            forecast_season(
                [row(6, "A", "B", 2), row(6, "B", "A", 3), row(6, "A", "B", 2)]
            )

    def test_numerical_ranks_ties_and_cutoffs(self):
        summaries = {str(i): {"games": 3, "epa": i} for i in range(32)}
        off = rank_teams(summaries, "offense")
        defense = rank_teams(summaries, "defense")
        self.assertEqual((off["31"], defense["0"], band(off["0"])), (1, 1, "bottom"))
        self.assertEqual(qualified_groups(off, defense), "qualified")
        summaries["23"]["epa"] = summaries["24"]["epa"]
        off = rank_teams(summaries, "offense")
        self.assertEqual(off["23"], off["24"])
        self.assertIn("tie", qualified_groups(off, defense))
        summaries["5"]["games"] = 2
        self.assertIn(
            "fewer", qualified_groups(rank_teams(summaries, "offense"), defense)
        )

    def test_represented_drive_endings_and_tactical_plays(self):
        rows = [
            play(1, "2", "punt"),
            play(2, "3", "run"),
            play(3, "3", "pass", epa="NA"),
            play(4, "3", "run", qb_kneel="1"),
            play(5, "4", "pass", qb_spike="1"),
            play(6, "5", "run", two_point_attempt="1"),
            play(7, "6", "run", play_deleted="1"),
            play(8, "7", "no_play"),
            play(9, "", "pass"),
            play(10, "8", "run", fixed_drive_result="Field goal"),
            play(11, "8", "run", fixed_drive_result="Turnover"),
        ]
        src = pbp_components(rows, {"g1": ({"A", "B"}, 4)})["g1", "A"]
        self.assertEqual(
            (src["plays"], src["epa_known"], src["drives"], src["unknown_endings"]),
            (5, 4, 3, 2),
        )
        self.assertEqual(src["drive_endings"], {"Punt": 1})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            pbp_components(rows + rows, {"g1": ({"A", "B"}, 4)})
        with self.assertRaisesRegex(ValueError, "side/week"):
            pbp_components(rows, {"g1": ({"A", "C"}, 4)})

    def test_single_week_and_missing_cells_withhold_uncertainty(self):
        rows = [dict(event=x, week=7, value=x) for x in (1, 2)]
        estimate = intervals(rows, ([1], lambda r: (0, r["value"])), 6)
        self.assertEqual(estimate["estimate"], 1.5)
        self.assertIsNone(estimate["week_low"])
        self.assertIsNotNone(estimate["game_high"])
        empty = intervals(rows, ([1, -1], lambda r: (0, r["value"])), 6)
        self.assertIsNone(empty["estimate"])
        self.assertIsNone(empty["game_low"])
