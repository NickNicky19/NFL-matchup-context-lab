import unittest

from lab.rs_market import evaluate
from lab.rs_market_history import summarize
from lab.rs_market_reference import audit

KICK = "2026-12-04T01:15:00Z"
OBS = "2026-12-03T23:54:20+00:00"
SRC = "2026-12-03T22:00:00Z"


def data():
    r = {
        "event": "e",
        "game": "g",
        "home": "KC",
        "away": "LAR",
        "sleeper_game": "s",
        "kickoff": KICK,
    }
    players = [
        {
            "gsis_id": "00-w",
            "sleeper_id": "s-w",
            "position": "WR",
            "espn_id": "100",
            "team": "KC",
        },
        {
            "gsis_id": "00-q",
            "sleeper_id": "s-q",
            "position": "QB",
            "espn_id": "101",
            "team": "LAR",
        },
    ]
    raw = {
        "event": "e",
        "source": "ESPN_DraftKings_100",
        "espn": "101",
        "category": "pass_yd",
        "period": "Q1",
        "kind": "normal",
        "label": "1st Quarter Total Passing Yards",
        "line": 15.5,
        "display": "15.5",
        "source_updated": SRC,
        "observed": OBS,
        "ref": ["d", 1, 1],
        "source_sha": "x",
    }
    s = {
        "event": "e",
        "source": "Sleeper",
        "sleeper": "s-w",
        "sleeper_game": "s",
        "category": "longest_reception",
        "period": "FULL",
        "kind": "normal",
        "label": "longest_reception",
        "line": 18.5,
        "status": "active",
        "source_updated": SRC,
        "observed": OBS,
        "ref": ["s", 1, 0],
        "source_sha": "y",
    }
    opt = {
        "subject_id": "s-w",
        "game_id": "s",
        "season": "2026",
        "sport": "nfl",
        "line_type": "normal",
        "game_status": "pre_game",
        "wager_type": "longest_reception",
        "outcome_type": "over_under",
        "subject_type": "player",
        "outcome_value": 18.5,
        "status": "active",
        "subject_position": "WR",
        "subject_team": "KC",
        "payout_multiplier": "1.70",
    }
    s["options"] = [dict(opt, outcome="over"), dict(opt, outcome="under")]
    return {"roster": players, "games": [r], "target_rows": [raw, s]}


class ExactMarketTests(unittest.TestCase):
    def test_duplicate_totals_expose_one_threshold_without_prices(self):
        d = data()
        d["target_rows"].append(dict(d["target_rows"][0], ref=["d", 1, 2]))
        qualified, excluded, stats = evaluate(d)
        self.assertEqual(len(qualified), 2)
        self.assertFalse(excluded)
        self.assertEqual(stats["eligible_source_rows"], 3)
        dk = next(r for r in qualified if r["source"].startswith("ESPN"))
        self.assertEqual(dk["offered_sides"], [])
        self.assertEqual(len(dk["source_rows"]), 2)
        self.assertEqual(dk["venue_settlement"], "unknown")
        sl = next(r for r in qualified if r["source"] == "Sleeper")
        self.assertEqual(sl["offered_sides"], ["over", "under"])
        self.assertEqual(sl["source_payout_multipliers"]["under"], 1.7)
        d["target_rows"].reverse()
        d["roster"].reverse()
        self.assertEqual(evaluate(d)[0], qualified)

    def test_future_update_unknown_clock_and_late_capture(self):
        for change in (
            {"source_updated": "2026-12-04T01:00:00Z"},
            {"source_updated": None},
            {"observed": KICK},
        ):
            d = data()
            d["target_rows"][0].update(change)
            q, e, s = evaluate(d)
            self.assertEqual(len(q), 1)
            self.assertEqual(len(e), 1)
            self.assertEqual(q[0]["source"], "Sleeper")

    def test_milestone_inclusive_and_malformed_target_quarantined(self):
        d = data()
        r = d["target_rows"][0]
        r.update(
            kind="milestone",
            label="Passing Yards Milestones - 1st Quarter",
            line=60,
            display="60+",
        )
        q, _, _ = evaluate(d)
        self.assertEqual(q[0]["comparator"], ">=")
        self.assertEqual(q[0]["offered_sides"], ["at_least"])
        for display in ("60", "61+", ""):
            r["display"] = display
            self.assertEqual(len(evaluate(d)[1]), 1)

    def test_ambiguous_roles_sides_dates_and_club(self):
        for index, change in (
            (0, {"subject_position": "TE"}),
            (0, {"subject_id": "different"}),
            (1, {"outcome": "over"}),
            (1, {"sport": "nba"}),
            (1, {"outcome_value": 22}),
            (1, {"payout_multiplier": "NaN"}),
        ):
            d = data()
            d["target_rows"][1]["options"][index].update(change)
            self.assertEqual(len(evaluate(d)[1]), 1)
        for extra in ({"gsis_id": "00-w2"}, {"position": "RB", "gsis_id": "00-w2"}):
            d = data()
            d["roster"].append(dict(d["roster"][1], **extra))
            self.assertTrue(evaluate(d)[1])
        d = data()
        d["roster"][1]["position"] = "WR"
        self.assertIn("position outside requested target", evaluate(d)[1][0]["reasons"])

    def test_missing_gsis_retains_rejection_without_assumed_zero(self):
        d = data()
        d["roster"][0]["gsis_id"] = ""
        q, e, _ = evaluate(d)
        self.assertEqual([r["source"] for r in q], ["ESPN_DraftKings_100"])
        self.assertIn("unresolved stable player or team", e[0]["reasons"])

    def test_independent_sql_rejects_stale_or_manipulated_frozen_keys(self):
        d = data()
        q, _, _ = evaluate(d)
        self.assertEqual(audit(d, q)["exact_key_agreements"], 2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit(d, q + q[:1])
        for i, change in (
            (0, {"observed": None}),
            (0, {"period": "H1"}),
            (1, {"category": "rush_yd"}),
            (1, {"sleeper_game": "different-native-game"}),
        ):
            new = data()
            new["target_rows"][i].update(change)
            current, rejected, _ = evaluate(new)
            self.assertEqual(len(rejected), 1)
            self.assertEqual(audit(new, current)["exact_key_agreements"], 1)
            with self.assertRaisesRegex(ValueError, "disagreement"):
                audit(new, q)
        q[0]["venue_settlement"] = "void"
        with self.assertRaisesRegex(ValueError, "book determination"):
            audit(d, q)

    def test_history_keeps_full_game_counts_and_slate_labels_separate(self):
        counts = summarize(
            [
                ["pass_yd", "FULL", "website", 3],
                ["pass_yd", "Q1", "website", 2],
                ["longest_reception", "FULL", "native", 1],
                ["receptions", "FIRST5", "C", 4],
                ["team_points", "Q1", "website", 5],
            ]
        )
        self.assertEqual(counts["rows"], 15)
        self.assertEqual(counts["expanded_labels"], 3)
        with self.assertRaisesRegex(ValueError, "multiplicity"):
            summarize([["passing_yards", "Q1", "website", -1]])
