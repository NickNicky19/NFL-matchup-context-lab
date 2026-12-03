import copy
import json
import unittest
from unittest.mock import patch
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from lab.statistical_completion import Adjudicator, Identity
from lab.statistical_completion_propagation import full_total
from lab.statistical_completion_scores import verify_case
from lab.statistical_completion_sources import roster_rows
from lab.statistical_completion_touchdowns import touchdown_components


class CompleteLabels(unittest.TestCase):
    def setUp(self):
        adj = self.adj = Adjudicator.__new__(Adjudicator)
        adj.final = {"event": {"game": "game", "teams": {"A": "1", "B": "2"}, "source": "final"}}
        adj.ids = SimpleNamespace(
            bind=lambda sid: ("athlete", "authenticated"),
            external=lambda gs, k: "p",
            bio={},
            week=defaultdict(list),
        )
        self.roster = {"did_not_play": False, "valid": True, "starter": False}
        adj.rosters = {("event", "A"): {"members": {"p": self.roster}, "source": "bound"}}
        adj.natives = {}
        adj.snaps = {}
        adj.ledger = SimpleNamespace(
            espn={"event": "game"},
            games={"game": {"week": 3}},
            credit_by_game={},
            credit_totals={("game", "A"): Counter()},
            team_box={("game", "A"): {"receptions": 0, "receiving_yards": 0, "rushing_yards": 0}},
            valid={("game", "A", k): True for k in ("rec", "rush_yd", "rec_yd")},
            box={},
            side=lambda g, t, opp: (g, t, opp) == ("game", "A", "B"),
        )

    def classify(self, cat="rec"):
        row = self.adj.check(3, "event", "s", cat, ("A", "B"))
        verify_case(row)
        return row

    def test_false_dnp_and_valid_does_not_imply_zero(self):
        self.assertEqual(self.classify()["state"], "unknown")
        self.roster.update(valid=False)
        self.assertEqual(self.classify()["state"], "unknown")

    def test_zero_requires_appearance_and_exact_team_credit_census(self):
        self.adj.snaps["game", "A", "p"] = {
            "offense_snaps": "0",
            "st_snaps": "3",
            "week": "3",
            "opponent": "B",
        }
        row = self.classify("rush_rec_yd")
        self.assertEqual(row["actual"], 0)
        self.assertEqual([c["field"] for c in row["credit_witness"]], ["rush_yd", "rec_yd"])
        self.adj.ledger.valid["game", "A", "rec_yd"] = False
        self.assertEqual(self.classify("rush_rec_yd")["state"], "unknown")

    def test_anonymous_credit_or_player_box_conflict_blocks_announcement(self):
        self.roster["starter"] = True
        self.adj.ledger.credit_by_game["game", "A", None] = {"rec": 1}
        self.assertEqual(self.classify()["state"], "unknown")
        self.adj.ledger.credit_by_game = {}
        self.adj.ledger.box["game", "A", "athlete"] = {"receptions": 1}
        self.assertEqual(self.classify()["state"], "unknown")

    def test_dnp_needs_final_explicit_assertion_absent_contradictions(self):
        self.roster.update(did_not_play=True, valid=False)
        self.assertEqual(self.classify()["state"], "dnp")
        self.adj.ledger.credit_by_game["game", "A", "athlete"] = {"rec": 1}
        self.assertEqual(self.classify()["state"], "unknown")
        self.adj.ledger.credit_by_game = {}
        self.adj.snaps["game", "A", "p"] = {
            "offense_snaps": "0",
            "defense_snaps": "1",
            "opponent": "B",
            "week": "3",
        }
        self.assertEqual(self.classify()["state"], "unknown")
        self.adj.snaps = {}
        self.adj.natives[3, "event", "s"] = {"gsis": "athlete", "appearance": True}
        self.assertEqual(self.classify()["state"], "unknown")

    def test_wrong_side_positive_overrides_dnp(self):
        self.roster.update(did_not_play=True)
        self.adj.rosters["event", "B"] = {
            "members": {"p": {"starter": True, "did_not_play": False, "valid": True}}
        }
        self.assertEqual(self.classify()["state"], "unknown")
        self.adj.rosters.pop(("event", "B"))
        self.adj.ledger.credit_by_game["game", "B", "athlete"] = {"rush_yd": -1}
        self.assertEqual(self.classify()["state"], "unknown")

    def test_native_appearance_requires_second_member_qualification(self):
        self.adj.natives[3, "event", "s"] = {"gsis": "athlete", "appearance": True}
        self.assertEqual(self.classify()["state"], "numeric")
        self.roster["valid"] = False
        self.assertEqual(self.classify()["state"], "unknown")

    def test_zero_with_unmatched_or_missing_team_witness_fails_independent_checker(self):
        self.roster["starter"] = True
        valid = self.classify()
        for key, value in (
            ("team_weekly", None),
            ("team_credit", 42),
            ("individual_weekly", -1),
            ("anonymous_credit_present", True),
        ):
            row = copy.deepcopy(valid)
            row["credit_witness"][0][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                verify_case(row)
        row = copy.deepcopy(valid)
        row["category"] = "rush_rec_yd"
        with self.assertRaises(ValueError):
            verify_case(row)

    def test_regulation_requires_confirmed_absence_of_overtime(self):
        self.assertTrue(full_total("REG", ("REG", "FULL")))
        self.assertFalse(full_total("REG", ("REG", "OT", "FULL")))
        self.assertFalse(full_total("Q1", ("REG", "FULL")))
        self.assertTrue(full_total("FULL", ("REG", "OT", "FULL")))

    def test_future_or_wrong_event_binding_is_rejected(self):
        with self.assertRaises(ValueError):
            self.adj.check(5, "event", "s", "rec", ("A", "B"))
        with self.assertRaises(ValueError):
            self.adj.check(13, "event", "s", "rec", ("A", "B"))
        with self.assertRaises(ValueError):
            self.adj.check(3, "event", "s", "rec", ("B", "A"))


class SourceAndPublicationTests(unittest.TestCase):
    def test_roster_retains_explicit_dnp_and_distinguishes_invalid_unresolved(self):
        base = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
        sample = {
            "competition": {"$ref": base + "/events/3/competitions/3"},
            "team": {"$ref": base + "/seasons/2026/teams/5"},
            "entries": [],
        }
        for pid, flag in (("7", True), ("8", False)):
            sample["entries"].append(
                {
                    "playerId": pid,
                    "period": 0,
                    "valid": False,
                    "didNotPlay": flag,
                    "starter": False,
                    "athlete": {"$ref": base + "/athletes/" + pid},
                }
            )

        def test():
            return roster_rows(json.dumps(sample).encode(), "3", "5")

        self.assertTrue(test()["7"]["did_not_play"])
        self.assertFalse(test()["8"]["did_not_play"])
        sample["entries"].append(sample["entries"][0])
        with self.assertRaises(ValueError):
            test()

    def test_name_is_insufficient_and_equal_biographies_stay_ambiguous(self):
        ids = Identity.__new__(Identity)
        ids.results = {}
        ids.by_id = defaultdict(set)
        ids.bio = {
            "s": {
                "birth_date": "1999-01-01",
                "full_name": "Same Person",
                "college": "Lake",
                "height": "70",
                "weight": "199",
            }
        }
        same = {
            "full_name": "Same Person",
            "college": "Lake",
            "height": "70",
            "weight": "199",
            "birth_date": "1999-01-01",
        }
        ids.by_gsis = {"one": [same], "two": [dict(same)]}
        ids.by_birthday = {"1999-01-01": {"one", "two"}}
        self.assertIsNone(ids.bind("s")[0])
        ids.results.clear()
        ids.bio["s"] = {"full_name": "Same Person"}
        self.assertIsNone(ids.bind("s")[0])

    def test_correction_to_a_bad_foreign_identity_needs_direct_evidence(self):
        ids = Identity.__new__(Identity)
        ids.results = {}
        ids.by_id = defaultdict(set)
        ids.bio = {
            "s": {
                "birth_date": "1999",
                "full_name": "Right Person",
                "gsis_id": "wrong",
                "espn_id": "w",
                "rotowire_id": "r",
                "fantasy_data_id": "f",
            }
        }
        ids.by_gsis = {
            "right": [{"full_name": "Right Person", "birth_date": "1999"}],
            "wrong": [{"full_name": "Other Person", "birth_date": "2003"}],
        }
        ids.by_birthday = defaultdict(set, {"1999": {"right"}, "2003": {"wrong"}})
        ids.by_id.update(
            {
                ("sleeper_id", "s"): {"right"},
                ("espn_id", "w"): {"wrong"},
                ("rotowire_id", "r"): {"right"},
                ("fantasy_data_id", "f"): {"right"},
            }
        )
        self.assertEqual(ids.bind("s")[0], "right")
        ids.results.clear()
        ids.by_id[("fantasy_data_id", "f")] = {"wrong"}
        self.assertIsNone(ids.bind("s")[0])

    def test_touchdown_scoreboard_uses_game_chronology_and_excludes_conversion(self):
        base = dict(
            game_id="g",
            home_team="ATL",
            away_team="PIT",
            total_away_score="0",
            touchdown="0",
            play_deleted="0",
            two_point_attempt="0",
            td_team="ATL",
            td_player_id="player",
            pass_touchdown="1",
            rush_touchdown="0",
            return_touchdown="0",
            week="1",
            qtr="2",
        )
        plays = [
            dict(base, play_id="1", order_sequence="1", total_home_score="0"),
            dict(base, play_id="2", order_sequence="2", total_home_score="6", touchdown="1"),
            dict(
                base,
                play_id="3",
                order_sequence="3",
                total_home_score="8",
                touchdown="1",
                two_point_attempt="1",
            ),
        ]
        ledger = SimpleNamespace(
            games={"g": {}},
            credit_by_play={("g", 2): {("ATL", "player"): {"rec_td": 1}}},
            box={("g", "ATL", "player"): {"receiving_tds": 1}},
            side=lambda *args: True,
            opponent=lambda *args: "PIT",
        )
        with patch("lab.statistical_completion_touchdowns.source.table", return_value=plays):
            a, rows = touchdown_components(ledger, None)
        with patch("lab.statistical_completion_touchdowns.source.table", return_value=list(reversed(plays))):
            self.assertEqual((a, rows), touchdown_components(ledger, None))
        self.assertEqual((a["scoring_plays"], a["six_point_scoring_changes"], len(rows)), (1, 1, 1))
        self.assertTrue(rows[0]["individual_credit_in_rush_or_rec_ledger"])
        with patch("lab.statistical_completion_touchdowns.source.table", return_value=plays + [plays[1]]):
            with self.assertRaises(ValueError):
                touchdown_components(ledger, None)

    def test_independent_public_team_census_reconciles_126_role_totals(self):
        root = Path(__file__).resolve().parents[1] / "reports/audit4"
        census = json.loads((root / "integrity-team-targets.json").read_bytes())
        self.assertEqual(census["target_ids_with_revised_counts"], 15)
        self.assertEqual(census["incremental_revisions_outside_15"], 0)
        sides = {(x["game"], x["team"]): x for x in census["sides"]}
        self.assertEqual(len(sides), 22)
        self.assertEqual(len(census["roles"]), 132)
        for key, side in sides.items():
            self.assertEqual(side["qualified_game_targets"], side["espn_reported_team_targets"])
            self.assertEqual(side["official_table_sum"], side["espn_target_sum"])
            grouped = [r["qualified_targets"] for r in census["roles"] if (r["game"], r["team"]) == key]
            if side["corrected_role_totals_qualified"]:
                self.assertEqual(sum(grouped), side["qualified_game_targets"])
            else:
                self.assertEqual(grouped, [None] * 6)
            self.assertFalse(side["quarter_or_half_target_attribution"])
        self.assertEqual(census["certified_role_game_totals"], 126)

    def test_public_counts_partition_every_residual_and_every_compared_period(self):
        root = Path(__file__).resolve().parents[1] / "reports/audit4"
        summary = json.loads((root / "integrity-summary.json").read_bytes())
        self.assertEqual(summary["common_numeric_prior_and_revised"], 7159)
        self.assertEqual(summary["changed_previously_numeric"], 0)
        self.assertEqual(sum(summary["revised_provider"].values()), 8664)
        self.assertEqual(sum(summary["old_provider"].values()), 8664)
        self.assertEqual(
            summary["reconciled_known_appearances"],
            summary["old_defense_known"] + summary["defense"]["states"]["numeric"],
        )
        self.assertEqual(summary["native_opportunity_conflicts"]["linked_exposure_conflicts"], 40)
        ranks = json.loads((root / "integrity-ranks.json").read_bytes())
        self.assertEqual(len({(r["position"], r["category"], r["team"]) for r in ranks}), 512)
        levels = json.loads((root / "integrity-propagation.json").read_bytes())
        for family in ("actual_", "exposure_"):
            self.assertEqual(
                sum(v for k, v in levels["period_position_cells"].items() if k.startswith(family)),
                levels["period_position_rows"],
            )
        self.assertEqual(
            levels["qualified_player_full_or_regulation"] + levels["withheld_player_period_target_cells"],
            levels["affected_player_period_target_cells"],
        )
        self.assertEqual(levels["target_disagreements_bound_to_a_play"], 0)
