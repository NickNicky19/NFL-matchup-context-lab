"""Event-bound Week 14 descriptive role review, independent of native grading."""

from pathlib import Path
import json
import unittest

from lab import rs_source as source, rs_refresh as refresh


def fixture(key):
    event, pfr, jersey, position = source.RANK_ROLES_W14[key]
    game, team, player = key
    _, _, away, home = game.split("_")
    ledger = source.RankingLedger.__new__(source.RankingLedger)
    ledger.games = {
        game: dict(espn=event, week="14", gameday="2026-12-13", away_team=away, home_team=home)
    }
    ledger.box = {key: dict(position="RB")}
    ledger.snaps = {
        key: dict(
            position="HB" if position == "RB" else "FB",
            pfr_player_id=pfr,
            offense_snaps="12",
        )
    }
    ledger.roster = {(14, team, player): {"RB"}}
    roster = dict(
        season="2026", week="14", team=team, game_type="REG", pfr_id=pfr,
        gsis_id=player, jersey_number=jersey, depth_chart_position=position,
    )
    return ledger, roster


class TestRankRoleReview(unittest.TestCase):
    def test_only_descriptive_input_applies_the_review(self):
        for key, (_, _, _, position) in source.RANK_ROLES_W14.items():
            ledger, row = fixture(key)
            self.assertEqual(ledger.position(*key), "Unknown")
            ledger.reviewed_rank_roles = source.rank_roles_w14(ledger, [row])
            self.assertEqual(ledger.position(*key), position)
            native, _ = fixture(key)
            self.assertEqual(native.position(*key), "Unknown")
            self.assertNotIn(key, source.REVIEWED_BACKFIELD_ROLES)

    def test_no_role_inference_from_generic_position_or_wrong_game(self):
        for key in source.RANK_ROLES_W14:
            ledger, row = fixture(key)
            self.assertFalse(source.rank_roles_w14(ledger, [row, row]))
            for field in row:
                self.assertFalse(source.rank_roles_w14(ledger, [row | {field: "wrong"}]))
            for field in ledger.games[key[0]]:
                ledger, row = fixture(key)
                ledger.games[key[0]][field] = "wrong"
                self.assertFalse(source.rank_roles_w14(ledger, [row]))
            for field, value in (("position", "WR"), ("pfr_player_id", "other"),
                                 ("offense_snaps", "0"), ("offense_snaps", "")):
                ledger, row = fixture(key)
                ledger.snaps[key][field] = value
                self.assertFalse(source.rank_roles_w14(ledger, [row]))
            ledger, row = fixture(key)
            ledger.box[key]["position"] = "TE"
            self.assertFalse(source.rank_roles_w14(ledger, [row]))
            ledger, row = fixture(key)
            ledger.roster[14, key[1], key[2]].add("WR")
            self.assertFalse(source.rank_roles_w14(ledger, [row]))

    def test_precise_reviewed_decreases_only(self):
        path = Path(__file__).resolve().parents[1] / "reports/section87/ranking-role-amendment.json"
        receipt = json.loads(path.read_bytes())
        prior = {"revision": receipt["required_previous_revision"]}
        amendments = [[*k, v[-1]] for k, v in sorted(source.RANK_ROLES_W14.items())]
        people = [[*r, "offense"] for r in amendments]
        data = dict(sequence_personnel=people, rank_role_amendments=amendments)
        self.assertEqual(source.digest(amendments), receipt["role_binding_sha256"])
        for report in receipt["support"]:
            pack = report["pack"]
            digest = refresh.reviewed_support_change(prior, pack, data)
            self.assertEqual(digest, report["reviewed_digest"])
            self.assertIsNone(refresh.reviewed_support_change({"revision": "later"}, pack, data))
            for incomplete in (dict(sequence_personnel=people[:-1]),
                               dict(rank_role_amendments=amendments[:-1])):
                self.assertIsNone(refresh.reviewed_support_change(prior, pack, data | incomplete))
            before = {}
            for _, team, pid, role in amendments:
                if role != "FB":
                    continue
                if pack == "period_rankings":
                    for per in ("Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "FULL"):
                        before["period_rb_player_yards", 2026, 14, "offense", team,
                               "RB", pid, per, "rush_yd", None, "Week only"] = (1, 1)
                else:
                    for dataset, cut in [
                        ("rush_five_players", None), ("reception_long_players", None),
                        *(("reception_threshold_players", x) for x in (20, 30, 40, 50)),
                    ]:
                        before[dataset, 2026, 14, "player", team, "RB", pid, None,
                               None, cut, None] = (1, 0)
            self.assertEqual(refresh.verify_support(before, {}, reviewed_digest=digest),
                             report["reviewed_final_reclassifications"])
            with self.assertRaises(ValueError):
                refresh.verify_support(before, {})
            with self.assertRaises(ValueError):
                refresh.verify_support(before | {("another",): (1, 0)}, {}, reviewed_digest=digest)
            before.pop(next(iter(before)))
            with self.assertRaises(ValueError):
                refresh.verify_support(before, {}, reviewed_digest=digest)
