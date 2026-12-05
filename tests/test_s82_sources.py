import unittest
from lab.s82_sources import bind, identity_index
from lab.s82_sources_display import parse
from lab.s82_sources_prior import MARKET, NEUTRAL, PLAYER, frozen_lists, summarize


class OctoberIdentity(unittest.TestCase):
    def setUp(self):
        game = dict(
            game="2026_07_X_Y",
            week=7,
            home="CHI",
            away="NE",
            kickoff="2026-10-23T00:15:00+00:00",
        )
        person = dict(
            gsis_id="g1",
            espn_id="e1",
            full_name="Player Person",
            first_name="Player",
            football_name="Player",
            last_name="Person",
            position="QB",
            team="CHI",
            week="7",
        )
        self.inp = {"games": {"1": game}, "people": [person]}
        self.trend = dict(
            espn_game_id="1",
            league="nfl",
            game_date="2026-10-22",
            week="7",
            team="Chicago Bears",
            opponent="New England Patriots",
            home_away="home",
            player="Player Person",
            player_id="nfl:player-person",
            stat="100",
            result="hit",
        )
        self.quote = dict(
            player="Player Person",
            player_id="nfl:player-person",
            game_id="",
            game_date="2026-10-23",
            best_book="draftkings",
            best_odds="-110",
            line="200.5",
            ts="2026-10-22T23:45:00+00:00",
            anchor="t1",
            market="player_pass_yds",
        )

    def test_utc_date_and_playoff_clock_and_labels_do_not_change_qualification(self):
        a = bind(self.quote, *identity_index(self.inp, [self.trend]))
        b = bind(
            self.quote,
            *identity_index(self.inp, [dict(self.trend, stat="900", result="other")]),
        )
        self.assertEqual(a, b)
        self.assertEqual(a[0]["side"], "over")
        self.assertEqual(a[0]["team"], "CHI")
        self.assertIsNone(a[0]["source_native_game_id"])
        self.assertEqual(
            bind(
                dict(self.quote, ts="2026-10-23T00:15:00Z"),
                *identity_index(self.inp, [self.trend]),
            )[1],
            "missing_zone_or_nonpregame_tick",
        )

    def test_quarantine_source_and_roster_identity(self):
        self.assertEqual(
            bind(self.quote, *identity_index(self.inp, []))[1],
            "no_corresponding_source_team_game_identity",
        )
        other = {
            "games": self.inp["games"],
            "people": self.inp["people"]
            + [dict(self.inp["people"][0], gsis_id="other")],
        }
        self.assertEqual(
            bind(self.quote, *identity_index(other, [self.trend]))[1],
            "unresolved_or_ambiguous_roster_event",
        )
        with self.assertRaises(ValueError):
            identity_index(self.inp, [dict(self.trend, home_away="away")])

    def test_unattributed_book_cannot_inherit_another_price(self):
        self.assertEqual(
            bind(
                dict(self.quote, best_book=""), *identity_index(self.inp, [self.trend])
            )[1],
            "unattributed_book_or_price",
        )


class ResearchSourceComparisons(unittest.TestCase):
    def test_publisher_gate_excludes_nonvisible_numeric_fields(self):
        _, rows = parse(
            '<script><table><tr><th>private</th></tr></table></script><table><tr><th>Market</th><th>Line</th></tr><tr><td>X</td><td>Live</td></tr><tr><td colspan="2">10 hidden lines</td></tr></table>'
        )
        self.assertEqual(rows, {("Market", "Line"): [["X", "Live"]]})

    def test_same_athlete_order_and_abstentions(self):
        def row(i, athlete, market, player):
            return dict(
                case=i,
                athlete=athlete,
                event="g",
                week=12,
                book="b",
                quote_at="2025-11-22T00:00:00Z",
                category="pass_yd",
                line="1/2",
                more={MARKET: market, PLAYER: player, NEUTRAL: "1/2"},
            )

        rows = [
            row("a", "u", "3/4", "1/4"),
            row("b", "u", "2/3", "5/6"),
            row("c", "z", "2/5", "7/8"),
        ]
        orders = frozen_lists(rows)

        def selected(policy, method, side):
            return next(
                r["members"]
                for r in orders
                if (r["policy"], r["method"], r["side"]) == (policy, method, side)
            )

        self.assertEqual(selected("fixed-side", PLAYER, "more"), ["b"])
        self.assertEqual(selected("complete-policy", PLAYER, "more"), ["c", "b"])
        self.assertEqual(selected("complete-policy", NEUTRAL, "more"), [])
        self.assertEqual(orders, frozen_lists(list(reversed(rows))))

    def test_missing_final_capacity_is_not_statistical_loss(self):
        rs = [
            dict(
                case="a",
                week=12,
                book="b",
                event="g",
                athlete="u",
                category="rec",
                more={MARKET: "3/5", PLAYER: "2/5"},
                actual_side="unknown",
                error={},
                personal_fallback=True,
            )
        ]
        orders = [
            dict(
                week=12,
                book="b",
                game="g",
                method=m,
                policy="fixed-side",
                side="more",
                members=["a"],
            )
            for m in (MARKET, PLAYER)
        ]
        d = summarize(rs, orders)
        self.assertTrue(
            all(
                r["wins"] == r["losses"] == 0
                and r["unknown"] == 1
                and r["requested"] == 6
                and r["unfilled"] == 5
                for r in d["lists"]
            )
        )
        self.assertIsNone(d["list_paired_differences"][0]["game_interval"])


if __name__ == "__main__":
    unittest.main()
