"""Official opportunity/appearance semantics, exact ordering, threshold denominators and public provenance."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab.rs_ranks import build, merge, validate_pack
from lab.rs_ranks_metrics import aggregate, rank

EV = "2025_01_ARI_BUF"
YEAR = 2025
FIELDS = ("rush_att", "rush_yd", "rec", "rec_yd")


def fixtures():
    # BUF first five team carries include another back, QB kneel, and a lateral; RB1 has six signed attempts.
    special = {
        10: [("RB1", {"rush_att": 1, "rush_yd": 4}), ("QB", {"rush_yd": 3})],
        20: [("RB2", {"rush_att": 1, "rush_yd": 10})],
        30: [("QB", {"rush_att": 1, "rush_yd": -1})],
        40: [("RB1", {"rush_att": 1, "rush_yd": -2})],
        50: [("RB1", {"rush_att": 1, "rush_yd": 0})],
        60: [("RB1", {"rush_att": 1, "rush_yd": 3})],
        70: [("RB1", {"rush_att": 1, "rush_yd": 1})],
        72: [("RB1", {"rush_att": 1, "rush_yd": 5})],
        100: [("WR1", {"rec": 1, "rec_yd": 20}), ("WR2", {"rec_yd": 80})],
        110: [("WR1", {"rec": 1, "rec_yd": 20})],
        120: [("TE1", {"rec": 1, "rec_yd": -4})],
        130: [("RB1", {"rec": 1, "rec_yd": 30})],
    }
    team = []
    players = []
    groups = []
    for club, opp in (("BUF", "ARI"), ("ARI", "BUF")):
        base = dict(team=club, opponent=opp, event=EV, week=1)
        all_st = {k: 0 for k in FIELDS}
        for position, pid in (
            ("RB", "RB1"),
            ("RB", "RB2"),
            ("RB", "RB3"),
            ("TE", "TE1"),
            ("WR", "WR1"),
            ("WR", "WR2"),
            ("QB", "QB"),
        ):
            full = {
                k: sum(
                    s.get(k, 0) for rows in special.values() for p, s in rows if p == pid and club == "BUF"
                )
                for k in FIELDS
            }
            for k, v in full.items():
                all_st[k] += v
            players.append(
                dict(
                    base,
                    gsis_id=club + pid,
                    player=pid,
                    position=position,
                    periods={"FULL": full},
                    appearance="Positive offensive participation",
                )
            )
        for pos in ("RB", "WR", "TE"):
            for k in ("rec", "rush_att"):
                groups.append(
                    dict(
                        base,
                        position=pos,
                        category=k,
                        period="FULL",
                        actual=sum(
                            r["periods"]["FULL"][k]
                            for r in players
                            if r["team"] == club and r["position"] == pos
                        ),
                    )
                )
        team.append(
            dict(
                base,
                qualified=dict.fromkeys(FIELDS, True),
                periods={**{p: {} for p in ("Q1", "Q2", "Q3", "Q4")}, "FULL": all_st},
            )
        )
    # Reverse physical storage and play IDs to force the official order sequence throughout.
    credits = [
        [EV, 500 - k, k, 1, [["BUF", "BUF" + p, s] for p, s in v]] for k, v in reversed(special.items())
    ]
    return dict(
        period_player_games=players,
        period_team_games=team,
        period_position_games=groups,
        period_credit_plays=credits,
    )


def select(rows, **keys):
    found = [r for r in rows if all(r.get(k) == v for k, v in keys.items())]
    if len(found) != 1:
        raise AssertionError((keys, len(found)))
    return found[0]


class SequenceRankTest(unittest.TestCase):
    def setUp(self):
        self.sources = fixtures()
        self.data = aggregate(self.sources, YEAR)

    def test_order_signed_partial_and_whole_offense(self):
        players = self.data["rush_five_players"]
        p = select(players, week=1, gsis_id="BUFRB1")
        self.assertEqual(
            (p["ordered_yards"], p["qualified_yards"], p["reached_five"]), ("4, -2, 0, 3, 1", 6, 1)
        )
        short = select(players, week=1, gsis_id="BUFRB2")
        self.assertEqual(
            (short["qualified_yards"], short["partial_yards"], short["reach_rate"]), (None, 10, 0)
        )
        zero = select(players, week=1, gsis_id="BUFRB3")
        self.assertEqual(
            (zero["qualified_yards"], zero["partial_yards"], zero["zero_carry_appearances"]),
            (None, None, 1),
        )
        club = select(self.data["rush_five_teams"], week=1, team="BUF", side="offense", position="ALL")
        defense = select(self.data["rush_five_teams"], week=1, team="ARI", side="defense", position="ALL")
        self.assertEqual((club["ordered_yards"], club["qualified_yards"]), ("7, 10, -1, -2, 0", 14))
        self.assertEqual(defense["qualified_yards"], 14)
        individual = select(self.data["rush_five_teams"], week=1, team="BUF", side="offense", position="RB")
        self.assertEqual(
            (individual["reached_five"], individual["partial_yards"], individual["reach_rate"]),
            (1, 10, 1 / 3),
        )

    def test_threshold_scope_laterals_zero_signed_and_ties(self):
        data = self.data
        r = select(data["reception_long_players"], week=1, gsis_id="BUFWR1")
        self.assertEqual((r["longest"], r["tied_longest_play_ids"]), (20, "400, 390"))
        self.assertEqual(select(data["reception_long_players"], week=1, gsis_id="BUFTE1")["longest"], -4)
        self.assertIsNone(select(data["reception_long_players"], week=1, gsis_id="BUFWR2")["longest"])
        t = select(
            data["reception_threshold_teams"],
            week=1,
            team="BUF",
            side="offense",
            position="WR",
            threshold=20,
        )
        self.assertEqual(
            (
                t["qualifying_receptions"],
                t["appearance_frequency"],
                t["reception_frequency"],
                t["game_frequency"],
            ),
            (2, 0.5, 1, 1),
        )
        all_c = select(
            data["reception_threshold_teams"],
            week=1,
            team="BUF",
            side="offense",
            position="ALL",
            threshold=30,
        )
        self.assertEqual(
            (all_c["receptions"], all_c["qualifying_receptions"], all_c["receiver_frequency"]),
            (4, 1, 1 / 3),
        )
        o = select(
            data["reception_threshold_teams"],
            week=1,
            team="ARI",
            side="offense",
            position="WR",
            threshold=50,
        )
        b = select(
            data["reception_threshold_teams"],
            week=1,
            team="DAL",
            side="offense",
            position="WR",
            threshold=50,
        )
        self.assertEqual(
            (o["qualifying_receptions"], o["reception_frequency"], o["game_frequency"]), (0, None, 0)
        )
        self.assertEqual((b["qualifying_receptions"], b["game_frequency"], b["rank"]), (None, None, None))
        self.assertEqual(select(data["sequence_coverage"], week=0)["catch_lateral_only_yards"], 80)

    def test_unresolved_group_keeps_club_total_and_excludes_from_denom(self):
        r = next(
            r
            for r in self.sources["period_position_games"]
            if r["team"] == "BUF" and r["position"] == "WR" and r["category"] == "rec"
        )
        r["actual"] = None
        a = aggregate(self.sources, YEAR)["reception_threshold_teams"]
        unknown = select(a, week=0, team="BUF", side="offense", position="WR", threshold=20)
        self.assertEqual(
            (unknown["unknown_games"], unknown["reception_frequency"], unknown["qualifying_receptions"]),
            (1, None, None),
        )
        self.assertEqual(
            select(a, week=0, team="BUF", side="offense", position="ALL", threshold=20)[
                "qualifying_receptions"
            ],
            3,
        )

    def test_unbound_snap_and_competition_tie(self):
        self.sources["unbound_snaps"] = [dict(event=EV, team="BUF", role="WR", off=12)]
        a = aggregate(self.sources, YEAR)
        t = select(
            a["reception_threshold_teams"], week=1, team="BUF", side="offense", position="WR", threshold=20
        )
        self.assertEqual(
            (t["appearance_frequency"], t["qualifying_receptions"], t["reception_frequency"]), (None, 2, 1)
        )
        xs = [{"side": side, "value": n} for side in ("defense", "offense") for n in (2, 1, 1, None)]
        rank(xs, (("value", "rank"),))
        self.assertEqual([r["rank"] for r in xs], [3, 1, 1, None, 1, 2, 2, None])

    def test_validated_identity_order_and_credits(self):
        for cause in ("sequence", "duplicate_player", "missing_catch_yards", "wrong_box", "foreign_side"):
            src = deepcopy(self.sources)
            plays = src["period_credit_plays"]
            if cause == "sequence":
                plays[0][2] = plays[1][2]
            if cause == "duplicate_player":
                src["period_player_games"].append(src["period_player_games"][0])
            if cause == "missing_catch_yards":
                del plays[0][4][0][2]["rec_yd"]
            if cause == "wrong_box":
                src["period_team_games"][0]["periods"]["FULL"]["rec"] += 1
            if cause == "foreign_side":
                plays[0][4][0][0] = "PIT"
            with self.subTest(cause=cause), self.assertRaises(ValueError):
                aggregate(src, YEAR)

    def test_reproducibility_corruption_and_overlapping_seasons(self):
        edition = dict(
            revision="test-edition",
            season=YEAR,
            as_of="2026-01-01T00:00:00Z",
            source_url="https://example.com/source",
        )
        with TemporaryDirectory() as temp:
            work = Path(temp)
            a = work / "a"
            b = work / "b"
            build(self.sources, a, season=YEAR, evidence=edition)
            build(self.sources, b, season=YEAR, evidence=edition)
            self.assertEqual((a / "index.json").read_bytes(), (b / "index.json").read_bytes())
            merged = merge([a], work / "single")
            self.assertEqual(merged["editions"]["2025"]["revision"], "test-edition")
            self.assertTrue(
                all(
                    p["source_url"] == edition["source_url"]
                    for d in merged["datasets"]
                    for p in d["partitions"]
                )
            )
            with self.assertRaises(ValueError):
                merge([a, b], work / "duplicate")
            part = next(p for p in (b / "rush_five_teams").glob("*.json"))
            part.write_text("[]")
            with self.assertRaises(ValueError):
                validate_pack(b / "index.json")
            with self.assertRaises(ValueError):
                build(self.sources, a, season=YEAR, evidence=edition)
