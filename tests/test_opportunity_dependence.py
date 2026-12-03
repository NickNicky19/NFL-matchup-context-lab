import copy
import unittest
from pathlib import Path

from lab.opportunity_dependence import History, covariance_residual, replay, ROOT


def fixture():
    teams, players, plays = [], [], []
    for wk, (n, y) in enumerate([(2, -3), (1, 5), (4, 20), (0, 0), (7, 99)], 1):
        for team, opponent, total in [("A", "B", 10), ("C", "D", 12)]:
            event = f"{wk}-{team}"
            teams.append(
                dict(
                    event=event,
                    week=wk,
                    team=team,
                    opponent=opponent,
                    periods={"FULL": {"rush_att": total}},
                    qualified={"rush_att": True, "rush_yd": True},
                )
            )
            credit = [(team, "00-2", {"rush_att": total})]
            if team == "A":
                players.append(
                    dict(
                        event=event,
                        week=wk,
                        team=team,
                        position="RB",
                        gsis_id="00-1",
                        periods={"FULL": {"rush_yd": y, "rush_att": n}},
                    )
                )
                credit = [
                    (team, "00-1", {"rush_att": n}),
                    (team, "00-2", {"rush_att": total - n}),
                ]
            plays.append([event, 1, 1, 1, credit])
    return teams, players, plays


class OpportunityDependenceTest(unittest.TestCase):
    def test_conditional_covariance_signed(self):
        result = covariance_residual([(0.5, 0, None), (0.25, 1, -2), (0.25, 3, 2)])
        self.assertEqual(result["positive_mass"], 0.5)
        self.assertEqual(result["conditional_rate"], 0)
        self.assertEqual(result["joint_yards"], 1)
        self.assertEqual(result["delta"], 1)
        self.assertEqual(covariance_residual([(0.5, 1, 2), (0.5, 2, 2)])["delta"], 0)
        self.assertIsNone(covariance_residual([(1, 0, None)]))
        for bad in [[(0.9, 1, 2)], [(1, -1, 2)], [(1, 2, None)]]:
            with self.assertRaises(ValueError):
                covariance_residual(bad)

    def test_future_outcome_and_input_order_do_not_change_laws(self):
        teams, players, plays = fixture()

        def forecast(t, p, c):
            return History(t, p, c).issue(5, "A", "D", "00-1", "RB", "rush_yd")

        original = forecast(teams, players, plays)
        self.assertEqual(original["status"], "issued")
        self.assertEqual(original["positive_games"], 3)
        self.assertAlmostEqual(sum(w for _, w in original["laws"]["opponent_mixed"]), 1)
        mutated = copy.deepcopy(players)
        mutated[-1]["periods"]["FULL"]["rush_yd"] = -999
        self.assertEqual(forecast(teams[::-1], mutated[::-1], plays[::-1]), original)
        outside = History(teams, players, plays).issue(
            3, "A", "D", "00-1", "RB", "rush_yd"
        )
        self.assertNotEqual(outside["status"], "issued")

    def test_unknown_and_zero_exposures(self):
        teams, players, plays = fixture()
        hist = History(teams, players, plays)
        self.assertEqual(hist.grade_opportunity("4-A", "A", "00-1", "rush_att"), 0)
        self.assertIsNone(hist.grade_opportunity("4-A", "A", "unknown", "rush_att"))
        self.assertIsNone(hist.grade_opportunity("4-A", "other", "00-1", "rush_att"))
        players[3]["periods"]["FULL"]["rush_yd"] = 3
        unknown = History(teams, players, plays).issue(
            5, "A", "D", "00-1", "RB", "rush_yd"
        )
        self.assertIn("without positive opportunity", unknown["status"])
        players[3]["periods"]["FULL"]["rush_yd"] = None
        self.assertIn(
            "incomplete earlier",
            History(teams, players, plays).issue(5, "A", "D", "00-1", "RB", "rush_yd")[
                "status"
            ],
        )
        teams[0]["qualified"]["rush_att"] = False
        self.assertIn(
            "fails independent",
            History(teams, players, plays).issue(5, "A", "D", "00-1", "RB", "rush_yd")[
                "status"
            ],
        )

    def test_no_private_cases_inside_public_repository(self):
        with self.assertRaisesRegex(ValueError, "owner-private"):
            replay(Path("missing"), ROOT / "reports", Path("unused.json"))

    def test_duplicate_or_inconsistent_credit_fails(self):
        teams, players, plays = fixture()
        with self.assertRaises(ValueError):
            History(teams + [teams[0]], players, plays)
        with self.assertRaises(ValueError):
            History(teams, players + [players[0]], plays)
        with self.assertRaises(ValueError):
            History(teams, players, plays + [plays[0]])
        plays[0][-1][0][-1]["rush_att"] += 1
        with self.assertRaises(ValueError):
            History(teams, players, plays).issue(5, "A", "D", "00-1", "RB", "rush_yd")
