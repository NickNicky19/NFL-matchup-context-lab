"""Conditions for admitting evidence to the separately registered partial Week 13 issue."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from lab import s77_forward as f
from lab.s77_bands import Earlier, band, interval
from lab.s77_recency_strata import snap_group

ROOT = Path(__file__).resolve().parents[1]
ISSUED = "2026-12-04T02:02:18.109644+00:00"
KICKOFF = "2026-12-06T18:00Z"


def event(event_id="55"):
    sides = [
        {"homeAway": which, "team": {"abbreviation": club}}
        for which, club in (("home", "DAL"), ("away", "SEA"))
    ]
    facts = dict(
        event=event_id,
        game="game",
        sleeper_game="id",
        away="SEA",
        home="DAL",
        kickoff=KICKOFF,
    )
    live = dict(
        id=event_id,
        status={"type": {"state": "pre"}},
        season={"year": 2026, "type": 2},
        week={"number": 13},
        date=KICKOFF,
        competitions=[{"competitors": sides}],
    )
    board = dict(
        id=event_id,
        state="pre",
        completed=False,
        kickoff=KICKOFF,
        away="SEA",
        home="DAL",
    )
    return facts, live, board


class ForwardOrigin(unittest.TestCase):
    def test_pub_git_witness_qualifies_every_included_game(self):
        base = ROOT / "reports/section77"
        packet = (base / "forward-issue.json").read_bytes()
        pub = json.loads(packet)
        w = json.loads((base / "forward-witness.json").read_bytes())
        self.assertEqual(f.sha(packet), w["public_sha256"])
        self.assertEqual(pub["case_identity_sha256"], w["case_sha256"])
        self.assertEqual(pub["ordered_membership_sha256"], w["ordered_sha256"])
        self.assertEqual(pub["private_packet_sha256"], w["private_content_sha256"])
        self.assertLess(
            f.instant(w["observed_utc"]), f.instant(pub["cohort_first_kickoff"])
        )
        self.assertEqual(
            (486, 151, 13, 90),
            (
                pub["case_count"],
                pub["distinct_players"],
                pub["games_with_cases"],
                len(pub["lists"]),
            ),
        )
        self.assertTrue(
            all(
                r["eligible"] == r["over"] + r["under"] + r["abstentions"]
                for r in pub["coverage"]
            )
        )

    def test_started_duplicate_and_rescheduled_events(self):
        a, b, c = event()
        self.assertEqual(
            set(
                f.future_games({"games": [a]}, {"events": [b]}, {"games": [c]}, ISSUED)[
                    0
                ]
            ),
            {"id"},
        )
        for key, new in (
            ("date", "2026-12-07T18:00Z"),
            ("status", {"type": {"state": "in"}}),
        ):
            changed = dict(b)
            changed[key] = new
            self.assertFalse(
                f.future_games(
                    {"games": [a]}, {"events": [changed]}, {"games": [c]}, ISSUED
                )[0]
            )
        self.assertFalse(
            f.future_games({"games": [a]}, {"events": [b]}, {"games": [c]}, KICKOFF)[0]
        )
        a, b, c = event(f.CLOSED_EVENT)
        self.assertFalse(
            f.future_games({"games": [a]}, {"events": [b]}, {"games": [c]}, ISSUED)[0]
        )
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            f.future_games({"games": [a, a]}, {"events": [b]}, {"games": [c]}, ISSUED)

    def test_exact_two_options_same_future_event_and_player(self):
        game, _, _ = event()
        common = dict(
            sport="nfl",
            season="2026",
            season_type="regular",
            outcome_type="over_under",
            subject_type="player",
            line_type="normal",
            status="active",
            game_status="pre_game",
            wager_type="receptions",
            market_type="receptions_over_under_player_77",
            subject_id="77",
            game_id="id",
            subject_team="SEA",
            subject_position="WR",
        )
        clock = f.instant(ISSUED).timestamp() * 1000
        native = common | dict(
            updated_at=clock - 1,
            options=[
                common
                | dict(
                    outcome=side,
                    line_id=side,
                    outcome_value=3.5,
                    payout_multiplier=1.83,
                )
                for side in ("under", "over")
            ],
        )
        args = ({"id": game}, {("77", "SEA", "WR"): {"GSIS-1"}}, ISSUED)
        row, reason = f.offered(native, *args)
        self.assertIsNone(reason)
        self.assertEqual(row["line"], 3.5)
        for key, value in (
            ("outcome_value", 4.5),
            ("subject_id", "123"),
            ("game_id", "other"),
            ("outcome", "under"),
            ("line_type", "special"),
            ("metadata", {"period": "half"}),
            ("market_type", "receptions_first_half"),
        ):
            bad = deepcopy(native)
            bad["options"][1][key] = value
            self.assertIsNone(f.offered(bad, *args)[0], key)
        self.assertIsNone(f.offered(native | {"updated_at": clock + 1}, *args)[0])

    def test_single_athlete_per_order_equal_score_identity_tie_break(self):
        cases = [
            dict(
                offer_id=offer,
                gsis=player,
                decisions={"test": {"side": "over", "rank_score": score}},
            )
            for offer, player, score in (("1", "P1", 1), ("2", "P1", 2), ("3", "P2", 2))
        ]
        lists = f.make_lists(cases)
        self.assertEqual(lists, f.make_lists(cases[::-1]))
        self.assertEqual(lists[0]["ordered"], ["2", "3"])
        self.assertEqual(
            [r["ordered"] for r in lists if r["side"] == "under"], [[], []]
        )

    def test_mutated_target_week_and_future_weeks_are_inert(self):
        def history(w):
            return dict(
                season=2026,
                week=w,
                event=str(w),
                team="SEA",
                opponent="DAL",
                gsis_id="P",
                position="WR",
                appearance="Positive offensive participation",
                offense_snaps=29,
                periods={"FULL": {"rec": w}},
            )

        prior = [history(w) for w in (2, 5, 8)]
        late = [history(w) for w in (13, 14)]
        late[0]["periods"]["FULL"]["rec"] = 9999
        args = (
            {
                "role": "WR",
                "category": "rec",
                "line": 4.5,
                "team": "SEA",
                "opponent": "DAL",
                "gsis": "P",
            },
            "all",
        )

        def metrics(rows):
            return f.facts_at(*args, *f.history_records(rows, {"sides": []}))

        self.assertEqual(metrics(prior), metrics((late + prior)[::-1]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            metrics(prior + [prior[0]])

    def test_observed_snap_shift_preserves_zero_and_short_histories(self):
        self.assertEqual(snap_group([0, 0, 0, 10, 10]), "rising")
        self.assertEqual(snap_group([20, 20, 20, 10, 10]), "falling")
        self.assertEqual(snap_group([25, 25, 25, 20, 20]), "stable")
        self.assertEqual(snap_group([25, 25, None, 20, 20]), "insufficient")
        self.assertEqual(snap_group([0] * 4), "insufficient")

    def test_bands_and_week_cluster_support(self):
        self.assertEqual(band([2] * 16, 2), ("middle", 0.5))
        self.assertEqual(band([2] * 15, 2), ("unsupported", None))
        self.assertIsNone(interval([({"week": 4}, 1)], "week"))
        rows = [
            dict(
                season=2026,
                week=w,
                event=str(w),
                game=str(w),
                gsis="P",
                role="WR",
                team="SEA",
                opponent="DAL",
                appearance="Positive offensive participation",
                stats={"rec": v},
            )
            for w, v in ((1, 0), (2, 1), (3, 2), (4, 500), (5, 500))
        ]
        self.assertEqual(
            Earlier(rows).reference(2026, 4, "WR", "rec"),
            Earlier(rows[:3][::-1]).reference(2026, 4, "WR", "rec"),
        )
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            Earlier(rows + rows[:1])


if __name__ == "__main__":
    unittest.main()
