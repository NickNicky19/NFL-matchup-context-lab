import unittest
from pathlib import Path
from lab import s86_website as bridge


class WebsiteBridge(unittest.TestCase):
    def test_opposite_side_signed_zero_nonparticipation_and_unknown(self):
        observations = [
            ("known", -2),
            ("known", 0),
            ("known", 3),
            ("statistical DNP", None),
            ("did not play", None),
            ("pending", None),
            ("no_bound_offense_observation", None),
        ]
        values = {i: dict(state=s, actual=v) for i, (s, v) in enumerate(observations)}
        rows = [
            dict(id=i, line=3 if i == 2 else -0.5, event="a", player_id=i, category="rush_yd")
            for i in values
        ]
        for side in ["over", "under"]:
            scored = bridge.reduce_list(rows, side, values, 12)
            for key in [
                "wins",
                "losses",
                "verified_zeros",
                "push",
                "dnp",
                "did_not_play",
                "pending",
                "unknown",
            ]:
                self.assertEqual(scored[key], 1)
            self.assertEqual(scored["unfilled"], 5)
            self.assertEqual(scored["venue_unknown"], 7)
            self.assertEqual(scored["wins_per_slot"], 1 / 12)
            self.assertFalse(scored["all_hit"])

    def test_multiple_ids_require_same_athlete_and_role(self):
        row = dict(sleeper_id="3", espn_id="7", team="KC", position="WR", gsis_id="n", full_name="player")
        target = dict(id="3", espn_id="7", name="player", team="KC", pos="WR")
        self.assertEqual(bridge.participant(target, [row]), ("n", "sleeper"))
        self.assertEqual(bridge.participant(target, [dict(row, sleeper_id="")]), ("n", "espn"))
        for bad in [
            [dict(row, position="QB")],
            [dict(row, team="BAL")],
            [row, row],
            [dict(row, espn_id="9"), dict(row, sleeper_id="4", gsis_id="m")],
        ]:
            with self.assertRaises(ValueError):
                bridge.participant(target, bad)

    def test_no_native_zero_from_sparse_stats_or_stale_week(self):
        case = dict(
            player="4",
            role="QB",
            team="CHI",
            opponent="MIA",
            category="pass_yd",
            kickoff="2026-12-13T18:00Z",
        )
        raw = dict(player_id="4", team="CHI", opponent="MIA", position="QB", stats={"gp": 1})
        origin = dict(
            season=2026, week=14, observed_at_utc="2026-12-14T01:00Z", adapter="sleeper-week-stats-v1"
        )
        stats = {
            "4": dict(
                team="CHI", opp="MIA", stats=dict(_presence=dict(source_context=origin, original_row=raw))
            )
        }
        self.assertEqual(bridge.native_stat(case, stats), (None, "FIELD_UNREPORTED"))
        raw["stats"]["pass_yd"] = 0
        self.assertEqual(bridge.native_stat(case, stats), (0, "NATIVE_KNOWN"))
        origin["week"] = 13
        with self.assertRaises(ValueError):
            bridge.native_stat(case, stats)
        origin.update(week=14, observed_at_utc=case["kickoff"])
        with self.assertRaises(ValueError):
            bridge.native_stat(case, stats)

    def test_no_early_issue_or_backfilled_board(self):
        cutoff, deadline = "2026-12-16T14:30Z", "2026-12-16T16:00Z"
        board = dict(
            week=15,
            season=2026,
            generated_at="2026-12-16T14:10Z",
            execution_model=dict(model="sleeper-matchup-classic-verified-history-v3"),
            games=[dict(state="pre", kickoff="2026-12-18T01:15Z")],
        )
        self.assertEqual(
            bridge.preflight(board, cutoff, deadline), "PENDING_OWNER_CAPTURE_AND_EXTERNAL_READBACK"
        )
        self.assertEqual(bridge.preflight(dict(board, week=14), cutoff, deadline), "WRONG_ORIGIN")
        self.assertEqual(
            bridge.preflight(board, "2026-12-16T14:31Z", deadline), "BOARD_AGE_OR_CUTOFF_BLOCKED"
        )
        self.assertEqual(bridge.preflight(board, cutoff, "2026-12-16T14:29Z"), "OUTSIDE_PRIMARY_WINDOW")
        self.assertEqual(bridge.preflight(board, cutoff, "2026-12-16T16:01Z"), "OUTSIDE_PRIMARY_WINDOW")
        self.assertEqual(
            bridge.preflight(dict(board, generated_at="2026-12-15T15:59Z"), cutoff, deadline),
            "BOARD_AGE_OR_CUTOFF_BLOCKED",
        )
        board["games"][0]["state"] = "post"
        self.assertEqual(bridge.preflight(board, cutoff, deadline), "NOT_FULL_PRE_SLATE")

    def test_comparison_family_side_and_mask(self):
        rows = bridge.historical(Path(__file__).resolve().parents[1])
        self.assertEqual(
            {(r["mask"], r["side"]): (r["raw_wins"], r["website_wins"]) for r in rows},
            {
                ("strict", "over"): (12, 9),
                ("strict", "under"): (6, 7),
                ("statistical", "over"): (24, 21),
                ("statistical", "under"): (29, 32),
            },
        )
        for r in rows:
            for arm in ("raw_", "website_"):
                self.assertEqual(r[arm + "filled"] + r[arm + "unfilled"], 48)
                self.assertEqual(
                    sum(r[arm + k] for k in ("wins", "losses", "push", "dnp", "unknown")),
                    r[arm + "filled"],
                )

    def test_no_pseudo_replication_for_single_game(self):
        metrics = bridge.game_comparison([("single", -2), ("single", 1)])
        self.assertEqual(metrics["games"], 1)
        self.assertIsNone(metrics["game_interval95"])
        self.assertIsNone(metrics["week_interval"])
        self.assertEqual(metrics["delta"], -0.5)
