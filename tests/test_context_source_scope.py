import csv
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab.context_source_scope import REPORT, reported_roof
from lab.context_source_scope_coverage import profile
from lab.context_source_scope_exposure import prior_turnover, top_five
from lab.context_source_scope_participation import personnel_vs_dropback
from lab.external import file_sha


class ContextSourceScope(unittest.TestCase):
    def test_source_coverage_has_true_union_and_explicit_zero(self):
        a, b, c = ("G", "A", "q"), ("G", "A", "r"), ("G", "B", "s")
        self.assertEqual(
            profile({a, b}, {a: 0, c: None}),
            {
                "comparison_population": 2,
                "source_keys": 2,
                "union": 3,
                "exact_known": 1,
                "union_missing": 2,
                "population_exact_known": 1,
                "source_only": 1,
                "population_without_source": 1,
                "explicit_zero": 1,
                "positive": 0,
                "negative": 0,
                "games_known": 1,
                "players_known": 1,
                "historical_cutoff_available": 0,
            },
        )

    def test_line_identity_and_boundary_ties_abstain(self):
        slots = [(s, "OL", n) for s, n in zip("abcde", (69, 69, 65, 63, 10))]
        self.assertEqual(top_five(slots)[0], set("abcde"))
        for extra in [(None, "T", 1), ("x", "G", 10), ("a", "G", 69), ("x", "G", None), ("x", "G", -1)]:
            self.assertIsNone(top_five(slots + [extra])[0])
        self.assertEqual(top_five(slots + [("x", "QB", 71), (None, "G", 0)])[0], set("abcde"))
        self.assertIsNone(top_five(slots[:-1])[0])

    def test_original_cutoff_excludes_equal_or_future_snapshots_and_does_not_skip_unknown(self):
        history = [
            ("2026-10-01T17:00:00Z", "x", "A"),
            ("2026-10-06T17:00:00Z", "y", "A"),
            ("2026-10-07T08:30:00-05:00", "z", "A"),
        ]
        snapshots = {
            ("x", "A"): (set("abcde"), "Qualified"),
            ("y", "A"): (set("abfgh"), "Qualified"),
            ("z", "A"): (None, "Future"),
        }
        stamp = "2026-10-07T13:30:00Z"
        self.assertEqual(prior_turnover(history, snapshots, stamp), (3, "Qualified", ["x", "y"]))
        snapshots["y", "A"] = (None, "Ambiguous earlier lineup")
        self.assertEqual(
            prior_turnover(history, snapshots, stamp), (None, "Ambiguous earlier lineup", ["x", "y"])
        )

    def test_game_specific_roof_contract(self):
        game = dict(week=9, away="DAL", home="IND")
        frame = "====Week 9: vs. Dallas Cowboys====\n|title=Dallas Cowboys at Indianapolis Colts\n|weather={state}\n====Week 10: vs. Miami Dolphins====\n|weather=retractable roof open"
        self.assertIsNone(reported_roof(frame.format(state="retractable roof stadium"), game))
        self.assertEqual(reported_roof(frame.format(state="[[retractable roof]] closed"), game), "closed")
        self.assertIsNone(
            reported_roof(frame.format(state="retractable roof open or retractable roof closed"), game)
        )
        with self.assertRaises(ValueError):
            reported_roof(frame.replace("Colts", "Jaguars"), game)

    def test_targeted_route_keeps_unknown_receivers_and_no_all_route_denominator(self):
        pb = {
            "season_type": "REG",
            "qb_dropback": "1",
            "two_point_attempt": "0",
            "play_type": "pass",
            "game_id": "g",
            "play_id": "7",
            "posteam": "A",
            "passer_player_id": "QB",
            "receiver_player_id": "WR",
        }
        pt = {
            "nflverse_game_id": "g",
            "play_id": "7",
            "possession_team": "A",
            "offense_players": "QB;WR;TE",
            "route": "GO",
            "defense_man_zone_type": "MAN_COVERAGE",
            "defense_coverage_type": "COVER_1",
            "time_to_throw": "2.2",
            "was_pressure": "FALSE",
        }

        def write(path, rows, compressed=False):
            opener = gzip.open if compressed else open
            with opener(path, "wt", newline="") as out:
                w = csv.DictWriter(out, fieldnames=rows[0].keys())
                w.writeheader()
                w.writerows(rows)

        with TemporaryDirectory() as t:
            bp, parts = Path(t) / "pb.csv.gz", Path(t) / "chart.csv"
            write(bp, [pb, dict(pb, play_id="8")], True)
            write(parts, [pt, dict(pt, play_id="8", offense_players="QB;TE", route="GO")])
            d = personnel_vs_dropback(bp, parts)
            self.assertEqual(d["metrics"]["named_receiver_targets"], 2)
            self.assertEqual(d["metrics"]["named_target_with_single_play_route"], 1)
            self.assertEqual(d["metrics"]["pressure_flag_known"], 2)
            self.assertEqual(d["verified_yards_per_route_run"], 0)
            write(parts, [pt, pt])
            with self.assertRaises(ValueError):
                personnel_vs_dropback(bp, parts)

    def test_real_registration_and_closed_cases(self):
        data = json.loads((REPORT / "context-qualification.json").read_bytes())
        self.assertEqual(
            file_sha(REPORT / "context-qualification-registration.json"), data["prereg_sha256"]
        )
        s = data["provider_ol_continuity"]
        self.assertEqual(
            s["input_rows"], s["high"]["cases"] + s["low"]["cases"] + sum(s["exclusions"].values())
        )
        self.assertEqual((s["high"]["cases"], s["low"]["cases"], s["informative_draws"]), (16, 178, 10000))
        hit = data["defender_hits"]
        self.assertEqual(
            hit["named_defender_game_keys"],
            hit["hit_keys_with_known_pfr_pressures"] + hit["hit_keys_outside_pfr_pressure"],
        )
        roof = data["roof"]
        self.assertEqual(
            (
                roof["open"],
                roof["closed"],
                roof["publisher_timestamp_before_kickoff"],
                roof["publisher_timestamp_before_wednesday"],
            ),
            (2, 2, 2, 0),
        )
        l = data["offensive_line"]["previous_line_actual_followup"]
        self.assertEqual(
            l["prior_top_five_player_team_games"],
            l["recorded_positive"] + l["recorded_zero"] + l["missing_target_snap_row"],
        )
        self.assertTrue(
            all(
                v["exact_known"] == v["explicit_zero"] + v["positive"] + v["negative"]
                for v in data["metrics"].values()
            )
        )
        self.assertEqual(data["participation_2026"]["qualified_YPRR"], 0)


if __name__ == "__main__":
    unittest.main()
