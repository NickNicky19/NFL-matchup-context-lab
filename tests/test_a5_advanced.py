import gzip
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from lab.a5_advanced import (
    LABEL_FIELDS,
    REG,
    REG_SHA,
    combine,
    comparison,
    describe,
    feature_projection,
    history_stats,
    intervals,
    outcome_projection,
    prospective_origins,
    schedule_index,
    scores,
    sha,
    week_partition,
    write_rows,
)


def fixtures(week=6, event="101", player="p1"):
    common = dict(
        week=week,
        event=event,
        player_id=player,
        category="rec_yd",
        gsis="00-x",
        position="WR",
        team="LAR",
        opponent="BUF",
        last_feature_week=week - 1,
        book="x",
        line=3.5,
        none=5,
        half=6,
        full=7,
        actual=None,
    )
    tactical = dict(
        common,
        tactical=9,
        prior_defense_games=3,
        prior_player_games=4,
        prior_player_opportunities=25,
    )
    peer = dict(common, equal_game=6.5, distinct_peer_games=3, peer_count=10)
    grade = dict(
        key=[week, event, player, "rec_yd"],
        book="x",
        line=3.5,
        none=5,
        half=6,
        full=7,
        old_actual=None,
        new_actual=0,
        after="numeric",
    )
    return tactical, peer, grade


def source_inputs(*cases):
    a, b, z = (list(c) for c in zip(*cases, strict=True))
    schedule = {r["event"]: (r["week"], "G" + r["event"], {"LAR", "BUF"}) for r in a}
    return a, b, z, schedule, {}


class AdvancedPointAudit(unittest.TestCase):
    def test_agreement_median_and_residual_no_label_leak(self):
        a, b, z = fixtures()
        original = list(combine(*source_inputs((a, b, z))))[0]
        self.assertEqual(original["median"], 6.5)
        z.update(new_actual=123)
        changed = list(combine(*source_inputs((a, b, z))))[0]
        self.assertEqual(feature_projection(changed), feature_projection(original))
        self.assertNotEqual(outcome_projection(changed), outcome_projection(original))
        self.assertFalse(set(feature_projection(changed)).intersection(LABEL_FIELDS))
        b["equal_game"] = 4
        self.assertEqual(list(combine(*source_inputs((a, b, z))))[0]["median"], 5)

    def test_dnp_unknown_and_absent_forecast_keep_distinct(self):
        first = fixtures()
        second = fixtures(7, "202", "p2")
        third = fixtures(8, "203", "p3")
        second[2].update(after="dnp", new_actual=None)
        third[1].pop("equal_game")
        third[2].update(after="unknown", new_actual=None)
        rows = list(combine(*source_inputs(first, second, third)))
        report = next(r for r in comparison(rows) if r["category"] == "rec_yd")
        self.assertEqual(report["abstained"], 1)
        self.assertEqual(report["available"]["cases"], 2)
        self.assertEqual(report["available"]["statistical_dnp"], 1)
        self.assertEqual(report["scoring"]["cases"], 1)
        self.assertEqual(report["eligible"]["unknown"], 1)
        self.assertEqual(describe(rows)["verified_zeros"], 1)

    def test_originals_chronology_and_duplicate_rejection(self):
        for index, field, value in [
            (0, "last_feature_week", 6),
            (1, "gsis", "wrong"),
            (2, "half", 9),
            (0, "book", "another"),
            (1, "opponent", "SF"),
            (0, "prior_defense_games", 2),
            (1, "distinct_peer_games", 2),
            (2, "new_actual", None),
            (1, "actual", 45),
        ]:
            c = fixtures()
            c[index][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                list(combine(*source_inputs(c)))
        a, b, z, s, h = source_inputs(fixtures())
        a.append(deepcopy(a[0]))
        with self.assertRaises(ValueError):
            list(combine(a, b, z, s, h))
        with self.assertRaises(ValueError):
            list(combine(a[:1], [], z, s, h))

    def test_order_and_future_weeks_leave_earlier_points(self):
        cases = fixtures(), fixtures(10, "103", "p4")
        args = source_inputs(*cases)
        original = list(combine(*args))
        for q in args[:3]:
            q.reverse()
        self.assertEqual(original, list(combine(*args)))
        args[0][0]["tactical"] = 70
        args[2][0]["new_actual"] = 1000
        self.assertEqual(original[0], list(combine(*args))[0])

    def test_training_partitions_and_prior_historical_join(self):
        self.assertNotEqual(week_partition(8), week_partition(9))
        with self.assertRaises(ValueError):
            week_partition(13)
        h = dict(
            season=2026,
            week=6,
            category="receiving_yards",
            event="G101",
            team="LA",
            player="00-x",
            role="WR",
            points={"recent-three-v1": 4.5},
            prior_games=3,
            actual=None,
            outcome_state="missing player-game",
        )
        sums, features = history_stats([h])
        self.assertTrue(all(s["known_and_prior_control"] == 0 for s in sums))
        a, b, z, s, _ = source_inputs(fixtures())
        current = list(combine(a, b, z, s, features))[0]
        self.assertEqual(current["recent_point"], 4.5)
        wrong_role = list(
            combine(a, b, z, s, {k: ("TE", n, v) for k, (r, n, v) in features.items()})
        )[0]
        self.assertIsNone(wrong_role["recent_point"])
        with self.assertRaises(ValueError):
            history_stats([dict(h, points={"unregistered-provider-issue": 5.0})])
        with self.assertRaises(ValueError):
            history_stats([dict(h, provider_origin="unqualified")])
        with self.assertRaises(ValueError):
            history_stats([dict(h, prior_games=1)])
        with self.assertRaises(ValueError):
            history_stats([h, h])
        with self.assertRaises(ValueError):
            history_stats([dict(h, actual=0)])

    def test_schedule_normalization_and_duplicates(self):
        g = dict(
            week="6",
            season="2026",
            game_type="REG",
            espn="101",
            game_id="G101",
            home_team="LA",
            away_team="BUF",
        )
        self.assertEqual(schedule_index([g])["101"], (6, "G101", {"LAR", "BUF"}))
        self.assertEqual(schedule_index([dict(g, game_type="POST")]), {})
        with self.assertRaises(ValueError):
            schedule_index([g, g])

    def test_score_sign_and_degenerate_clusters(self):
        rows = [
            {"event": "g1", "median": 5, "none": 4, "actual": 3},
            {"event": "g2", "median": 5, "none": 4, "actual": 3},
        ]
        self.assertEqual(scores(rows, "median"), {"mae": 2, "rmse": 2, "bias": 2})
        self.assertEqual(intervals(rows, "none", "event"), [1, 1])
        self.assertEqual(intervals(rows[:1], "none", "event"), [None, None])

    def test_private_file_bytes_and_public_registration(self):
        self.assertEqual(sha(REG), REG_SHA)
        self.assertEqual(
            [r["points"] for r in prospective_origins()], [1499, 1498, 1498]
        )
        with TemporaryDirectory() as d:
            a, b = Path(d) / "x.gz", Path(d) / "renamed.gz"
            rows = [{"b": 2, "a": 1}]
            self.assertEqual(write_rows(a, rows), write_rows(b, rows))
            with gzip.open(a, "rt") as f:
                self.assertEqual([json.loads(line) for line in f], rows)


if __name__ == "__main__":
    unittest.main()
