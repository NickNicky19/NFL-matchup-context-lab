from collections import Counter
from datetime import datetime
from fractions import Fraction as F
import unittest

from lab import s82_eval as ev
from lab.s82_eval_inference import cross_book
from lab.s82_eval_score import probability


def quote(**overrides):
    sample = dict(
        book="draftkings",
        season=2026,
        week=2,
        event="g",
        athlete="a",
        team="SEA",
        opponent="ATL",
        position="WR",
        category="rec",
        period="full-game statistical",
        scheduled_kickoff="2026-09-20T18:00:00+00:00",
        side="over",
        line="4.5",
        quote_at="2026-09-20T16:29:00+00:00",
        ids=["i"],
        origin_kind=["opening"],
        variant="over-under",
        price_american=-110,
    )
    return sample | overrides


def board(xs, frame=ev.WEEKLY):
    return ev.board(
        xs, frame, {2: datetime.fromisoformat("2026-09-20T16:30:00+00:00")}, Counter()
    )


class TestNewBookTerms(unittest.TestCase):
    def test_latest_cut_and_future_row_mutation(self):
        pair = [quote(), quote(side="under")]
        future = quote(line="8.5", quote_at="2026-09-20T16:30:01+00:00")
        self.assertEqual(board(pair + [future]), board(pair))
        stale = quote(quote_at="2026-09-19T16:29:59+00:00")
        self.assertFalse(board([stale, pair[1]]))
        self.assertEqual(board(list(reversed(pair))), board(pair))

    def test_equal_clock_different_threshold_is_quarantined(self):
        self.assertFalse(board([quote(), quote(line="5.5"), quote(side="under")]))
        self.assertFalse(board([quote(), quote(side="under", line="6.5")]))
        both = board([quote(), quote(side="under", line="6.5")], ev.CLOCK)
        self.assertEqual(sorted(r["sides"] for r in both), [["over"], ["under"]])

    def test_source_event_and_book_do_not_cross(self):
        self.assertFalse(board([quote(), quote(book="fanduel", side="under")]))
        self.assertFalse(board([quote(), quote(event="other", side="under")]))
        with self.assertRaises(ValueError):
            board(
                [
                    quote(),
                    quote(side="under", scheduled_kickoff="2026-09-20T18:01:00+00:00"),
                ]
            )
        with self.assertRaises(ValueError):
            board([quote(quote_at="2026-09-20T18:00:00+00:00")])

    def test_bookmaker_term_price(self):
        quotes = {s: quote(side=s) for s in ["under", "over"]}
        self.assertEqual(
            ev.paired_probability("draftkings", F("4.5"), quotes), [F(1, 2), 0, F(1, 2)]
        )
        self.assertIsNone(ev.paired_probability("fantasy", F("4.5"), quotes))
        self.assertIsNone(ev.paired_probability("draftkings", F(4), quotes))
        quotes["under"]["quote_at"] = "2026-09-20T16:28:00+00:00"
        self.assertIsNone(ev.paired_probability("draftkings", F("4.5"), quotes))
        self.assertIsNone(ev.implied(99))
        self.assertIsNone(ev.implied(None))
        self.assertEqual(ev.implied(200), F(1, 3))
        self.assertEqual(ev.implied(-200), F(2, 3))

    def test_ambiguous_price_retains_term_and_single_side(self):
        rows = board([quote(), quote(price_american=-105), quote(side="under")])
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["observations"]["over"]["price_american"])
        alts = board(
            [quote(line="5", side="at_least", variant="milestone")], ev.MILESTONE
        )
        self.assertEqual(alts[0]["sides"], ["at_least"])
        alt = alts[0] | dict(
            laws={"m": ["3/4", "0", "1/4"]},
            law_threshold="9/2",
            personal_fallback=False,
        )
        _, _, o = probability([alt], "m", {alt["case"]: {"state": "attained"}})
        self.assertTrue(all(item["issued"] == 0 for item in o))

    def test_discrete_law_and_fallback(self):
        pools = {("WR", "rec"): [1] * 10 + [5] * 10}
        from collections import defaultdict

        games = defaultdict(set, {("WR", "rec"): {1, 2, 3, 4}})
        r = board(
            [quote(side="at_least", variant="milestone", line="5")], ev.MILESTONE
        )[0]
        ev.attach_laws([r], None, (pools, games))
        self.assertEqual(F(r["law_threshold"]), F("4.5"))
        self.assertTrue(r["personal_fallback"])
        self.assertEqual(r["laws"][ev.MODELS[0]], r["laws"][ev.MODELS[1]])
        league, player = ev.MODELS
        self.assertEqual(
            ev.point_law([1, 4, 5, 5], [], F(5))[league][0][2],
            ev.point_law([1, 4, 5, 5], [], F("5.5"))[league][0][2],
        )

    def test_exact_fraction_ties_duplicate_athlete_and_gate(self):
        xs = []
        for athlete, case, p in [
            ("a", "a1", "3/4"),
            ("a", "a2", "3/4"),
            ("b", "b", "7500000000000000001/10000000000000000000"),
        ]:
            xs.append(
                dict(
                    athlete=athlete,
                    event="g",
                    category="rec",
                    line="4.5",
                    case=case,
                    laws={m: [str(1 - F(p)), "0", p] for m in ev.MODELS},
                )
            )

        def picks(seq):
            return [
                o
                for o in ev.rank_lists(seq, "draftkings", 2, "full")
                if o["comparison"] == "fixed-side"
                and o["side"] == "over"
                and o["category"] == "all"
            ][0]["members"]

        self.assertEqual(picks(xs), [("b", "over"), ("a1", "over")])
        self.assertEqual(picks(xs), picks(xs[::-1]))
        self.assertFalse(
            any(
                o["members"] for o in ev.rank_lists(xs, "draftkings", 2, "paired-price")
            )
        )

    def test_cross_book_equal_outcomes(self):
        def term(book, event):
            return dict(
                book=book,
                event=event,
                athlete="a",
                category="rec",
                period="full",
                week=2,
            )

        out = cross_book(
            [(term("a", "g"), 0, 1), (term("b", "g"), 0, 1), (term("c", "g2"), 0, 0)]
        )
        self.assertEqual(
            (out["matched"], out["matched_book_terms"], out["delta"]), (2, 3, 0.5)
        )


class TestSourceBoundAmendments(unittest.TestCase):
    def test_grade_lineage_rejects_regressed_known_and_removed_cases(self):
        from lab.s82_eval_score import grade_transitions

        old = {
            "a": {"state": "over", "actual": "5"},
            "b": {"state": "unknown", "actual": None},
        }
        approved = {"a": old["a"], "b": {"state": "dnp", "actual": None}}
        self.assertEqual(grade_transitions(old, approved), {"dnp": 1})
        with self.assertRaises(ValueError):
            grade_transitions(old, {"a": old["a"]})
        with self.assertRaises(ValueError):
            grade_transitions(old, {"a": old["b"], "b": old["b"]})

    def test_october_offered_side_limits(self):
        from lab.s82_eval_october import select

        source = [
            quote()
            | dict(
                case="01",
                laws={
                    ev.MODELS[0]: ["3/4", "0", "1/4"],
                    ev.MODELS[1]: ["1/4", "0", "3/4"],
                },
            )
        ]
        orders = select(source, {("draftkings", "g", 2), ("fanduel", "g2", 2)})
        lookup = {
            (r["book"], r["method"], r["comparison"]): r["members"] for r in orders
        }
        self.assertEqual(lookup["draftkings", ev.MODELS[0], "complete-policy"], [])
        self.assertEqual(
            lookup["draftkings", ev.MODELS[0], "fixed-side"], [("01", "over")]
        )
        self.assertEqual(
            lookup["draftkings", ev.MODELS[1], "complete-policy"], [("01", "over")]
        )
        self.assertFalse(
            any("under" == side for r in orders for _, side in r["members"])
        )
        self.assertTrue(all(not r["members"] for r in orders if r["book"] == "fanduel"))

    def test_mixed_case_game_sampling_keeps_slate_denominator(self):
        from lab.s82_eval_october import list_effect

        orders = []
        for event, week in [("g1", 6), ("g2", 7), ("g3", 7)]:
            for m in ev.MODELS:
                selected = [("a", "over")] if m == ev.MODELS[1] and week == 6 else []
                orders.append(dict(week=week, event=event, method=m, members=selected))
        v = list_effect(orders, {"a": {"state": "over"}})
        self.assertEqual(v["requested"], 18)
        self.assertEqual(v["week_interval"], [0, 1 / 6])


class TestIndependentParticipationAmendment(unittest.TestCase):
    def test_corroborated_credit_cannot_be_changed(self):
        from lab.s82_eval_score import check_recovered

        term = quote(category="rush_yd", position="RB")
        raw = term | {"espn_player": "x", "actual": 8, "state": "known"}
        q = raw | dict(
            terminal_event="STATUS_FINAL",
            weekly={"rush_yd": "8"},
            pfr={"offense_snaps": 12},
            weekly_position="RB",
            pfr_team="SEA",
            source_plays=[(7, "SEA", {"rush_yd": -2}), (11, "SEA", {"rush_yd": 10})],
            role_receipt=dict(
                event="g",
                player="a",
                confirmed="RB",
                strict_v3="RB",
                off_snap=12,
                official_credits={"rush_yd": 8},
            ),
        )
        self.assertEqual(check_recovered(raw, term, q)["full"]["rush_yd"], 8)
        for changed in (
            {"weekly": {"rush_yd": "10"}},
            {"position": "FB"},
            {"pfr": {"offense_snaps": 0}},
            {"source_plays": [(7, "SEA", {"rush_yd": 10})]},
        ):
            with self.assertRaises(ValueError):
                check_recovered(raw, term, q | changed)

    def test_explicit_nonappearance_cannot_hide_positive_use(self):
        from lab.s82_eval_score import check_recovered

        term = quote()
        raw = term | {"espn_player": "x", "actual": None, "state": "dnp"}
        q = raw | dict(
            terminal_event="STATUS_FINAL",
            pfr=None,
            weekly_exist=False,
            source_plays=[],
            terminal_roster_member={"did_not_play": True, "starter": False},
        )
        self.assertIsNone(check_recovered(raw, term, q))
        for changed in (
            {"weekly_exist": True},
            {"pfr": {"offense_snaps": 1}},
            {"terminal_event": "IN_PROGRESS"},
        ):
            with self.assertRaises(ValueError):
                check_recovered(raw, term, q | changed)
