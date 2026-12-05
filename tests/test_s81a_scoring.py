import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from lab.s81a_scoring import (
    BASE,
    EXTRA,
    KBOX,
    KICK,
    OFF,
    emit,
    grade,
    kicker,
    offense,
    scoring_summary,
    threshold_mass,
)
from lab.s81a_scoring_reference import predict


def source(**kwargs):
    return (
        dict(
            box=dict.fromkeys([*BASE.values(), *EXTRA, *KBOX], 0),
            player="gsis-A",
            team="LAR",
            credits=[],
            rare_play_context={},
        )
        | kwargs
    )


class ChartScoringTests(unittest.TestCase):
    def test_signed_fractional_chart_tie(self):
        row = source(credits=[[5, 15, 250], [2, 10, -5]])
        row["box"].update(passing_yards=250, rushing_yards=-5)
        points = scoring_summary(OFF, offense(row)[0])
        self.assertEqual(points["score"], "9.50")
        self.assertEqual(grade(points["score"], "9.5"), "equal")
        self.assertEqual(grade(points["score"], "9.5000000000001"), "less")

    def test_integer_and_decimal_contracts(self):
        mass = threshold_mass(
            {"1.50": Fraction(2, 7), "1.40": Fraction(3, 7), "1.60": Fraction(2, 7)}, "1.5"
        )
        self.assertEqual(mass, dict(greater=Fraction(2, 7), equal=Fraction(2, 7), less=Fraction(3, 7)))
        self.assertEqual(grade(None, "1.5"), "unknown")
        with self.assertRaises(ValueError):
            threshold_mass({"1.4": Fraction(1, 4)}, "1.5")
        with self.assertRaises(ValueError):
            grade("1.4", 1.5)

    def test_box_conflict_remains_unknown_and_lateral_is_not_catch(self):
        r = source(credits=[[18, 23, -5]])
        r["box"]["receiving_yards"] = -5
        self.assertEqual(scoring_summary(OFF, offense(r)[0])["score"], "-0.50")
        r["box"]["receiving_yards"] = None
        partial = scoring_summary(OFF, offense(r)[0])
        self.assertEqual(partial["missing"], ["receiving_yards"])
        self.assertIsNone(partial["score_bounds"])
        self.assertIsNone(partial["score"])

    def test_offensive_vs_defensive_recovery_and_overlap(self):
        r = source(
            credits=[[10, 56, 4], [13, 60, 12]],
            rare_play_context={
                str(id): dict(
                    td_player_id="gsis-A",
                    posteam=p,
                    td_team="LA",
                    play_type="run",
                    special_teams_play="0",
                    touchdown="1",
                )
                for id, p in [(10, "LA"), (13, "ARI")]
            },
        )
        r["box"].update(fumble_recovery_tds=2, def_tds=1)
        self.assertEqual(scoring_summary(OFF, offense(r)[0])["score"], "6.00")
        r["credits"].append([10, 11, 0])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            offense(r)

    def test_fumbles_lost_not_summed_from_broad_and_narrow(self):
        r = source(
            credits=[[1, 106, 0], [2, 106, 0]],
            rare_play_context={
                "1": dict(posteam="LA", play_type="pass", special_teams_play="0"),
                "2": dict(posteam="ARI", play_type="punt", special_teams_play="1"),
            },
        )
        r["box"].update(fumbles_lost_total=2, sack_fumbles_lost=1)
        score = scoring_summary(OFF, offense(r)[0])
        self.assertEqual(score["established_contribution"], "-1.00")
        self.assertEqual(score["score_bounds"], ["-2.00", "-1.00"])
        self.assertIsNone(score["score"])

    def test_conversion_scorer_and_ambiguous_passer(self):
        base = dict(
            two_point_conv_result="success",
            play_type="pass",
            passer_player_id="gsis-A",
            receiver_player_id="gsis-B",
        )
        for pid, code, field, expected in [
            ("gsis-A", 77, "passing_2pt_conversions", ["0.00", "2.00"]),
            ("gsis-B", 104, "receiving_2pt_conversions", ["2.00", "2.00"]),
        ]:
            r = source(credits=[[6, code, 0]], player=pid, rare_play_context={"6": base})
            r["box"][field] = 1
            self.assertEqual(scoring_summary(OFF, offense(r)[0])["score_bounds"], expected)
        r["rare_play_context"]["6"] = base | {"play_type": "no_play"}
        self.assertIsNone(scoring_summary(OFF, offense(r)[0])["score"])

    def test_bucket_boundaries_and_blocked_kick(self):
        yd = [39, 40, 49, 50, 65]
        r = source(
            credits=[[n, 70, v] for n, v in enumerate(yd)] + [[8, 71, 43], [9, 73, 0]],
            rare_play_context={
                str(n): dict(field_goal_result="made", kick_distance=str(y)) for n, y in enumerate(yd)
            },
        )
        r["rare_play_context"].update(
            {"8": {"field_goal_result": "blocked"}, "9": {"extra_point_result": "failed"}}
        )
        r["box"].update(
            fg_made_30_39=1,
            fg_made_40_49=2,
            fg_made_50_59=1,
            fg_made_60_=1,
            fg_made=5,
            fg_att=6,
            fg_blocked=1,
            pat_missed=1,
            pat_att=1,
        )
        self.assertEqual(scoring_summary(KICK, kicker(r)[0])["score_bounds"], ["19.00", "20.00"])
        r["rare_play_context"]["0"]["kick_distance"] = "40"
        self.assertIsNone(scoring_summary(KICK, kicker(r)[0])["score_bounds"])

    def test_writer_preserves_prior_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "edition"
            emit(p, b"first")
            emit(p, b"first")
            with self.assertRaisesRegex(ValueError, "preserved"):
                emit(p, b"second")
            self.assertEqual(p.read_bytes(), b"first")

    def test_reference_history_cannot_see_future_or_target_participants(self):
        rows = [
            dict(
                season=2026,
                week=w,
                game=f"g-{w}",
                product="offense",
                position="WR",
                player=str(i),
                score=str(w + i),
            )
            for w in range(1, 7)
            for i in range(14)
        ]

        def issued(r):
            return [
                (x["week"], x["player"], x["personal"], x["position_control"])
                for x in predict(r)
                if x["week"] == 5
            ]

        modified = [
            r | {"score": "-9938"} if r["week"] >= 5 else r
            for r in rows
            if (r["week"], r["player"]) != (5, "1")
        ]
        self.assertEqual(issued(rows), issued(reversed(modified)))
        self.assertEqual(len(issued(rows)), 14)
        self.assertEqual(
            next(x for x in predict(modified) if x["week"] == 5 and x["player"] == "1")["state"], "absent"
        )


if __name__ == "__main__":
    unittest.main()
