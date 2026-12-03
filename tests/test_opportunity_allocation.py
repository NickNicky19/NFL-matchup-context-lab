from copy import deepcopy
from unittest import TestCase

from lab import opportunity_allocation as allocation
from lab import play_distribution as distribution
from lab.tactical_inputs import ROOT


class OpportunityBudgets(TestCase):
    def test_each_scenario_preserves_positive_negative_and_absent_participation_states(self):
        own = [("first", 0, {}), ("second", 3, {"a": 1, "bench": 2}), ("third", 1, {"a": 1})]
        law = allocation.scenario_law(own, [("d1", 3), ("d2", 4), ("d3", 5)], ["a", "b"])
        self.assertEqual(len(law), 9)
        for _, _, _, total, counts in law:
            self.assertAlmostEqual(sum(counts.values()), total)
            self.assertEqual(counts["b"], 0)
        self.assertEqual(law[1][-1], {"a": 1, "b": 0, "other": 2})
        self.assertAlmostEqual(sum(x[0] for x in law), 1)
        with self.assertRaises(ValueError):
            allocation.contributions({"a": 4}, ["a"], 3)
        with self.assertRaises(ValueError):
            allocation.credit_book([["g", 42, None, 1, [["A", "a", {"pass_att": -1}]]]], {"g"})

    def test_when_no_earlier_positive_budget_all_opponents_go_to_other(self):
        own = [(i, 0, {}) for i in range(3)]
        law = allocation.scenario_law(own, [(i, 2) for i in range(3)], ["a"])
        self.assertEqual([s[-1]["other"] for s in law], [0, 0, 0, 2, 2, 2])

    def test_known_zero_requires_complete_bound_outcome_and_other_includes_unoffered(self):
        g = dict(
            event="E",
            nflverse_game="G",
            team="T",
            opponent="O",
            category="rush_att",
            budget={"point": 2},
            members=[
                dict(gsis="00-1", player_id="1", position="RB", player="A", point=1),
                dict(gsis=None, player_id="other", position=None, player="Remaining", point=1),
            ],
        )
        packet = {"groups": [g], "version": "v"}
        teams = [dict(event="G", team="T", qualified={"rush_att": True}, periods={"FULL": {"rush_att": 2}})]
        plays = [["G", 2, None, 1, [["T", "00-2", {"rush_att": 2}]]]]
        self.assertEqual([r["actual"] for r in allocation.grade(packet, teams, plays)], [2, 0, 2])
        plays[0][4][0][1] = None
        self.assertEqual([r["actual"] for r in allocation.grade(packet, teams, plays)], [2])
        teams[0]["qualified"]["rush_att"] = False
        self.assertEqual(allocation.grade(packet, teams, plays), [])

    def test_authenticated_week13_issue_fail_closed_on_duplicate_keys_and_mass(self):
        p = allocation.load(ROOT)
        self.assertEqual((len(p["groups"]), len(p["abstentions"])), (84, 271))
        for g in p["groups"]:
            self.assertEqual(len(g["members"]), len({m["player_id"] for m in g["members"]}))
            self.assertAlmostEqual(sum(r["point"] for r in g["members"]), g["budget"]["point"])
            self.assertAlmostEqual(sum(s["weight"] for s in g["scenarios"]), 1)


class PregameEvidence(TestCase):
    def setUp(self):
        self.issued = "2026-12-03T19:59:25.403099+00:00"
        self.board = dict(
            week=13,
            games=[dict(id="101", kickoff="2026-12-04T01:15Z", state="pre", home="LAR", away="KC")],
            players=[dict(id="1", name="P", pos="QB", team="KC", opp="LAR", game_id="101")],
        )
        self.sched = {
            "101": dict(
                espn="101",
                game_id="2026_13_KC_LA",
                game_type="REG",
                week="13",
                season="2026",
                gameday="2026-12-03",
                gametime="20:15",
                home_team="LA",
                away_team="KC",
            )
        }
        self.vectors = [
            dict(week=i, event=str(i), team=t, opponent=o, v={"pass_att": 10, "rush_att": 5, "plays": 20})
            for t, o in [("KC", "LAR"), ("LAR", "KC")]
            for i in range(1, 4)
        ]
        self.people = [
            dict(
                week=i,
                event=str(i),
                gsis_id="00-1",
                team="KC",
                position="QB",
                halves_100=0,
                passer_rating=None,
                longest_completion=None,
                periods={k: {"pass_yd": i} for k in distribution.PERIOD_TARGETS},
            )
            for i in range(1, 4)
        ]

    def packet(self):
        return distribution.make_packet(
            self.vectors, self.people, self.board, self.sched, self.issued, {("KC", "1"): "00-1"}
        )

    def test_same_week_future_player_mutation_and_permutation(self):
        before = self.packet()
        future = deepcopy(self.people[-1])
        future.update(week=13, event="future")
        for p in future["periods"].values():
            p["pass_yd"] = 9999
        self.people.append(future)
        self.people.reverse()
        self.vectors.reverse()
        self.assertEqual(self.packet(), before)

    def test_duplicate_player_and_rescheduled_kickoff(self):
        self.board["players"] *= 2
        with self.assertRaisesRegex(ValueError, "Duplicate player"):
            self.packet()
        self.board["players"].pop()
        self.sched["101"]["gametime"] = "15:00"
        with self.assertRaisesRegex(ValueError, "kickoff"):
            self.packet()
