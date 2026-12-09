import unittest
from collections import defaultdict

from lab import rs_refresh, rs_source, s77_forward, s78_forward_weekly, s78_forward_grid


class ForwardSourceTests(unittest.TestCase):
    def test_seasonless_official_history_and_target_week_exclusion(self):
        def event(w):
            return f"2026_{w:02}_CIN_CLE"

        games = {event(w): dict(game_id=event(w), away_team="CIN", home_team="CLE", week=str(w)) for w in [13, 14]}
        rows = [dict(event=event(w), team="CIN", opponent="CLE", gsis_id="pid", week=w, position="RB",
                     appearance="Positive offensive participation", periods={"FULL": {"rush_yd": v}})
                for w, v in [(13, 0), (14, 999)]]
        data = dict(events=games, period_player_games=rows)
        people, _ = s77_forward.history_records(s78_forward_weekly.seasonal_player_history(data, 2026),
                                                {"sides": []}, week=14)
        self.assertEqual([r[-1]["rush_yd"] for r in people["pid", "CIN", "RB"]], [0])
        self.assertNotIn("season", rows[0])
        for alteration in [dict(event="bad"), dict(team="ARI"), dict(week=15), dict(season=2025)]:
            with self.subTest(alteration=alteration), self.assertRaises(ValueError):
                list(s78_forward_weekly.seasonal_player_history(dict(data, period_player_games=[rows[0] | alteration]), 2026))

    def test_weekly_grid_joins_aliases_without_changing_frozen_inputs(self):
        rows = [{"team": "LAR", "opponent": "JAX"}]
        games = [{"home": "LA", "away": "JAC"}]
        players, calendar = s78_forward_grid.weekly_club_identities(rows, games)
        self.assertEqual((players[0]["team"], players[0]["opponent"]), (calendar[0]["home"], calendar[0]["away"]))
        self.assertEqual((rows[0]["team"], games[0]["away"]), ("LAR", "JAC"))

    def test_w13_role_reconciliation_needs_game_and_all_sources(self):
        ledger = rs_source.RankingLedger.__new__(rs_source.RankingLedger)
        ledger.games, ledger.box, ledger.snaps = {}, {}, {}
        ledger.roster = defaultdict(set)
        for key, expected in rs_source.REVIEWED_BACKFIELD_ROLES.items():
            game, team, pid = key
            ledger.games[game] = {"week": "13"}
            ledger.box[key] = {"position": "RB"}
            ledger.snaps[key] = {"position": "HB" if expected == "RB" else "FB", "offense_snaps": "1"}
            ledger.roster[13, team, pid] = {"RB"}
            self.assertEqual(ledger.position(*key), expected)
            ledger.roster[13, team, pid] = {"RB", "TE"}
            self.assertEqual(ledger.position(*key), "Unknown")
            ledger.roster[13, team, pid] = {"RB"}
            ledger.snaps[key]["offense_snaps"] = "0"
            self.assertEqual(ledger.position(*key), "Unknown")
        key = (game, team, "somebody-else")
        ledger.box[key] = {"position":"CB"}
        ledger.snaps[key] = {"position":"WR", "offense_snaps":12}
        self.assertEqual(ledger.position(*key), "Unknown")

    def test_one_exact_classification_change_cannot_hide_any_other_missing_known(self):
        old = {("p",): (1, 0), ("q",): (1, 1)}
        new = {("q",): (1, 1)}
        reviewed = rs_source.digest([[("p",), (1,0), (0,0)]])
        self.assertEqual(rs_refresh.verify_support(old, new, reviewed_digest=reviewed), 1)
        for source in [{}, {("q",): (1,0)}]:
            with self.assertRaises(ValueError):
                rs_refresh.verify_support(old, source, reviewed_digest=reviewed)
        with self.assertRaises(ValueError):
            rs_refresh.verify_support(old, new)

    def test_original_w13_contract_keeps_source_specific_unknown_roles(self):
        from unittest.mock import patch
        from lab import s77_grade
        from lab.selection_policy import digest

        key = next(iter(rs_source.REVIEWED_BACKFIELD_ROLES))
        row = dict(event=key[0], team=key[1], gsis_id=key[2], position="RB")
        other = dict(row, gsis_id="different-player")
        source = dict(period_player_games=[row, other], backfield_role_amendments=[list(key)])
        cases = [{"offer_id": "original"}]
        exact = s77_grade.W13_RECLASSIFIED_ASSETS
        with patch.object(s77_grade, "W13_CASES_SHA", digest(["original"])):
            self.assertEqual(s77_grade.original_w13_role_view(source, cases, exact)["period_player_games"], [other])
            self.assertIs(s77_grade.original_w13_role_view(source, [{"offer_id":"different-origin"}], exact), source)
            newer = dict(source, backfield_role_amendments=[])
            self.assertEqual(s77_grade.original_w13_role_view(newer, cases, "new-source")["period_player_games"], [row, other])
            for invalid in [
                {"period_player_games": [row]}, newer,
                dict(source, period_player_games=[dict(row,position="QB")]),
                dict(source, period_player_games=[row,row]),
                dict(source, backfield_role_amendments=[[*key[:2], "unreviewed"]]),
            ]:
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    s77_grade.original_w13_role_view(invalid, cases, exact)
