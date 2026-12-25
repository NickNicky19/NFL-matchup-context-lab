"""Descriptive W15 review only. No native reclassification, no historical support waiver."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from lab import rs_source as source


def sample(key):
    """Synthetic counts only. Rebind one commitment without replacing the digest routine."""
    game, team, player = key
    event, pfr, jersey, _ = source._W15_REVIEW[key]
    home = game.split("_")[-1]
    schedule = dict(season="2026", week="15", game_id=game, game_type="REG")
    ledger = source.RankingLedger.__new__(source.RankingLedger)
    ledger.games = {game: dict(schedule, espn=event, gameday="2026-12-20", away_team=team,
                               home_team=home, away_score="3", home_score="7")}
    dual = key == source._W15_NON_RB
    role = "WR" if dual else "RB"
    player_row = dict(schedule, team=team, pfr_id=pfr, gsis_id=player, jersey_number=jersey,
                      position=role, depth_chart_position=role)
    del player_row["game_id"]
    ledger.roster = {(15, team, player): {role}}
    ledger.snaps = {key: dict(schedule, team=team, opponent=home, pfr_player_id=pfr,
                              position="WR" if dual else "HB", offense_snaps="11", defense_snaps="4")}
    ledger.box = {key: dict(season="2026", week="15", game_id=game, season_type="REG",
                            team=team, opponent_team=home, player_id=player,
                            position="CB" if dual else "RB", carries="1", rushing_yards="-2",
                            targets="0", receptions="0", receiving_yards="0")}
    ledger.credit_by_game = {key: {"rush_att": 1, "rush_yd": -2}}
    ledger.valid = {(game, team, f): True for f in source._W15_FIELDS}
    ledger.people_by_side = {(game, team): [player]}
    fingerprint = source.digest([
        source._W15_BOOKS[game], *key, "3", "7", "11", "4", "1", "-2", "0", "0", "0"
    ])
    return ledger, player_row, patch.dict(source._W15_REVIEW, {key: (event, pfr, jersey, fingerprint)})


def totals():
    game, team, _ = source._W15_NON_RB
    return [
        dict(event=game, team=team, category=cat, position=pos, group_total=None,
             provisional_sum=n, withheld=["unallocated player role"])
        for pos, cat, n in (
            ("RB", "rush_att", 6), ("RB", "rush_yd", 12), ("RB", "rush_rec_yd", 14),
            ("WR", "rush_rec_yd", 5), ("QB", "rush_yd", 3)
        )
    ]


class TestRank94(unittest.TestCase):
    def test_review_is_optional_and_does_not_resolve_receiving_role(self):
        for key in list(source._W15_REVIEW):
            ledger, row, binding = sample(key)
            self.assertEqual(ledger.position(*key), "Unknown")
            self.assertEqual(source.rank_reviews_w15(ledger, [row]), ({}, False))
            with binding:
                hb, other = source.rank_reviews_w15(ledger, [row])
            self.assertEqual(other, key == source._W15_NON_RB)
            self.assertEqual(hb, {} if other else {key: "RB"})
            self.assertEqual(ledger.position(*key), "Unknown")
            ledger.reviewed_rank_roles = hb
            self.assertEqual(ledger.position(*key), "Unknown" if other else "RB")
            self.assertNotIn(key, source.REVIEWED_BACKFIELD_ROLES)

    def test_event_roster_snap_box_and_book_must_still_match(self):
        for key in list(source._W15_REVIEW):
            ledger, row, binding = sample(key)
            with binding:
                def reject(rows):
                    self.assertEqual(source.rank_reviews_w15(ledger, rows), ({}, False))
                reject([row, row])
                reject([])
                for record in [ledger.games[key[0]], ledger.snaps[key], ledger.box[key], row]:
                    for field, value in list(record.items()):
                        record[field] = ""
                        reject([row])
                        record[field] = value
                with patch.dict(source._W15_BOOKS, {key[0]: "0" * 64}):
                    reject([row])
                ledger.roster[15, key[1], key[2]].add("FB")
                reject([row])

    def test_unverified_zero_and_subsequent_credit_correction_withhold_review(self):
        for key in list(source._W15_REVIEW):
            ledger, row, binding = sample(key)
            with binding:
                for f in source._W15_FIELDS:
                    with patch.dict(ledger.valid, {(*key[:2], f): False}):
                        self.assertEqual(source.rank_reviews_w15(ledger, [row]), ({}, False))
                    with patch.dict(ledger.credit_by_game[key], {f: 9}):
                        self.assertEqual(source.rank_reviews_w15(ledger, [row]), ({}, False))
                # Even an internally consistent change must undergo a fresh review.
                ledger.box[key]["targets"] = "1"
                ledger.credit_by_game[key]["rec_tgt"] = 1
                self.assertEqual(source.rank_reviews_w15(ledger, [row]), ({}, False))

    def test_only_the_reviewed_rush_totals_are_released(self):
        key = source._W15_NON_RB
        ledger, _, _ = sample(key)
        rows = totals()
        self.assertTrue(source.qualify_w15_rb_totals(ledger, rows))
        self.assertEqual([r["group_total"] for r in rows[:2]], [6, 12])
        self.assertEqual(rows[2:], totals()[2:])
        self.assertEqual(ledger.position(*key), "Unknown")
        self.assertFalse(source.qualify_w15_rb_totals(ledger, rows))

    def test_never_partially_resolve_or_suppress_another_unknown(self):
        key = source._W15_NON_RB
        ledger, _, _ = sample(key)
        rows = totals()
        rows[1]["withheld"].append("team total disagreement")
        for example in (rows, totals()[1:], totals() + totals()[:1]):
            original = deepcopy(example)
            self.assertFalse(source.qualify_w15_rb_totals(ledger, example))
            self.assertEqual(original, example)
        ledger.people_by_side[key[:2]].append("unresolved")
        ledger.roster[15, key[1], "unresolved"] = set()
        ledger.credit_by_game[(*key[:2], "unresolved")] = {"rush_yd": -1}
        rows = totals()
        self.assertFalse(source.qualify_w15_rb_totals(ledger, rows))
        self.assertEqual(rows, totals())
