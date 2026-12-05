import copy
import unittest
from lab import s81a_licensed as source


class LicensedObservations(unittest.TestCase):
    def fixture(self):
        row = dict.fromkeys(source.FIELDS, "")
        row.update(
            event_id="888",
            commence_time="2026-09-20T17:03:00+00:00",
            home_team="Atlanta Falcons",
            away_team="Carolina Panthers",
            home_score="3",
            away_score="34",
            market="player_receptions",
            bookmaker="prizepicks",
            player_name="John Public Jr.",
            player_id="espn:100",
            outcome_id="501",
            outcome_name="Over",
            dfs_odds_type="standard",
            line="9.5",
            opening_at="2026-09-20T13:00:00+00:00",
            opening_point="1.5",
            closing_at="2026-09-20T17:02:00+00:00",
            closing_point="2.5",
            actual_value="99",
        )
        game = {
            "week": "2",
            "home_team": "ATL",
            "away_team": "CAR",
            "home_score": "3",
            "away_score": "34",
            "gameday": "2026-09-20",
            "gametime": "13:00",
        }
        role = {
            "espn_id": "100",
            "gsis_id": "player",
            "week": 2,
            "team": "ATL",
            "position": "WR",
            "full_name": "John Public",
        }
        final = dict(
            event="game",
            athlete="player",
            team="ATL",
            opponent="CAR",
            offense_snaps=1,
            period={"rec": 0},
            weekly={"rec": "0"},
        )
        obj = dict(
            fields=list(source.FIELDS),
            rows=[],
            games={"game": game},
            roles=[role],
            finals=[final],
            books={"prizepicks": 2},
        )
        return row, obj

    def calculate(self, obj, rows):
        payload = dict(obj, rows=[[r[k] for k in source.FIELDS] for r in rows])
        return source.qualify(payload)

    def test_cutoffs_grade_and_literal_side(self):
        row, obj = self.fixture()
        terms, info = self.calculate(obj, [row])
        self.assertEqual(
            [(t["line"], t["origin_kind"], t["actual"], t["side"]) for t in terms],
            [("1.5", ["opening"], 0, "over")],
        )
        self.assertEqual(info["version_exclusions"]["late_closing"], 1)
        self.assertEqual(info["vendor_outcome_disagreement"], 1)
        self.assertEqual(info["two_side_same_instant_standard_terms"], 0)
        terms, _ = self.calculate(obj, [dict(row, opening_at="", closing_at="")])
        self.assertEqual(terms, [])

    def test_two_sides_require_matching_variant_threshold_and_clock(self):
        row, obj = self.fixture()
        other = dict(row, outcome_name="Under", outcome_id="502")
        for modification in (
            dict(opening_point="3.5"),
            dict(opening_at="2026-09-20T12:00:00+00:00"),
            dict(dfs_odds_type="goblin"),
        ):
            _, info = self.calculate(obj, [row, dict(other, **modification)])
            self.assertEqual(info["two_side_same_instant_standard_terms"], 0)
        _, info = self.calculate(obj, [row, other])
        self.assertEqual(info["two_side_same_instant_standard_terms"], 1)

    def test_deduplication_and_unbound_identity(self):
        row, obj = self.fixture()
        same = dict(row, outcome_id="999", line="88.5")
        a, _ = self.calculate(obj, [row, same])
        b, _ = self.calculate(obj, [same, row])
        self.assertEqual(a, b)
        self.assertEqual(a[0]["ids"], ["501", "999"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.calculate(obj, [row, row])
        for bad in (
            dict(player_id=""),
            dict(player_id="espn:101"),
            dict(player_name="Different Athlete"),
        ):
            self.assertEqual(self.calculate(obj, [dict(row, **bad)])[0], [])
        no_weekly = copy.deepcopy(obj)
        no_weekly["finals"][0]["weekly"]["rec"] = "2"
        self.assertIsNone(self.calculate(no_weekly, [row])[0][0]["actual"])
