"""Adversarial checks for source clocks, NFL identity, signed outcomes and phased prices."""

from datetime import datetime, timezone
import unittest

from lab.s82_prop import Identities, classify, price, quote
from lab.s82_prop_labels import decision, qualified
from lab.s82_prop_participation import revised


class PropLineQualificationTests(unittest.TestCase):
    def setUp(self):
        self.schedule = datetime(2026, 9, 20, 17, tzinfo=timezone.utc)
        self.g = {
            "games": {
                "NFL-1": dict(
                    home_team="NO",
                    away_team="GB",
                    gameday="2026-09-20",
                    gametime="13:00",
                    week="2",
                )
            },
            "roles": [
                dict(
                    team="NO",
                    position="QB",
                    gsis_id="GSIS-7",
                    espn_id="7",
                    week="2",
                    full_name="Joe Example",
                    authenticated_names=["Joseph Example"],
                )
            ],
        }
        self.r = {
            "opening_at": "2026-09-20T12:10:00-04:00",
            "opening_point": "-0.50",
            "opening_price": "-105",
            "closing_at": "2026-09-20T16:59:00+00:00",
            "closing_point": "1.5",
            "closing_price": "125",
            "line": "5.5",
            "price_american": "777",
        }

    def resolve(self, owner, text, native="espn:7"):
        return owner.resolve(
            "New Orleans Saints",
            "Green Bay Packers",
            self.schedule.isoformat(),
            native,
            text,
        )

    def test_bound_names_and_team_suffixes(self):
        i = Identities(self.g)
        self.assertEqual(self.resolve(i, "Joseph Example (NOR)")[0][3], "GSIS-7")
        for text in ("Joseph Similar", "Example"):
            self.assertEqual(self.resolve(i, text)[1], "conflicting_source_player_name")
        self.assertEqual(
            self.resolve(i, "Joe Example (GB)")[1],
            "conflicting_source_player_team_suffix",
        )
        self.assertEqual(
            self.resolve(i, "Joe Example", "")[1], "missing_or_invalid_source_player_id"
        )

    def test_duplicate_or_opposing_roster_binding_is_not_resolved_by_name(self):
        self.g["roles"].append(
            {**self.g["roles"][0], "team": "GB", "gsis_id": "GSIS-8"}
        )
        self.assertEqual(
            self.resolve(Identities(self.g), "Joe Example")[1],
            "unbound_or_ambiguous_event_role",
        )

    def test_phase_times_lines_and_prices_are_inseparable(self):
        x, reason = quote(self.r, "opening", self.schedule, None)
        self.assertIsNone(reason)
        self.assertEqual(x, ("-0.5", "2026-09-20T16:10:00+00:00", "-105"))
        x, reason = quote(self.r, "closing", self.schedule, None)
        self.assertEqual(x[0::2], ("1.5", "125"))
        for field, reason in [
            ("opening_at", "missing_phase_clock"),
            ("opening_point", "missing_phase_line"),
        ]:
            self.assertEqual(
                quote({**self.r, field: ""}, "opening", self.schedule, None)[1], reason
            )
        self.assertEqual(
            quote(
                {**self.r, "closing_at": self.schedule.isoformat()},
                "closing",
                self.schedule,
                None,
            )[1],
            "at_or_after_kickoff",
        )

    def test_clock_order_and_inclusive_contract(self):
        self.assertEqual(
            quote(
                {**self.r, "closing_at": "2026-09-20T14:00:00+00:00"},
                "opening",
                self.schedule,
                None,
            )[1],
            "opening_after_closing",
        )
        self.assertEqual(
            classify("100+ Receiving Yards", "rec_yd", ""),
            ("milestone", "at_least", "100"),
        )
        self.assertIsNone(classify("100+ Receiving Yards", "pass_yd", ""))
        self.assertIsNone(
            classify("100+ Passing Yards (Record-breaking)", "pass_yd", "")
        )
        self.assertEqual(
            quote({**self.r, "opening_point": ""}, "opening", self.schedule, "100")[0][
                0
            ],
            "100",
        )
        self.assertEqual(
            quote(self.r, "opening", self.schedule, "100")[1], "inclusive_line_conflict"
        )
        self.assertEqual(decision(100, "at_least", "100"), "won")
        self.assertEqual(decision(100, "over", "100"), "push")
        self.assertEqual(decision(-2, "under", "-1.5"), "won")

    def test_same_clock_price_conflict_or_pickem_is_unpriced(self):
        v = [("opening", "original", "-105"), ("closing", "other", "-105")]
        self.assertEqual(price(v, "draftkings")[0], -105)
        for source in ("105", "", "-4"):
            self.assertIsNone(
                price([*v, ("closing", "third", source)], "draftkings")[0]
            )
        self.assertIsNone(price(v, "sleeper")[0])

    def test_positive_appearance_and_credited_agreement(self):
        subject = dict(team="NO", opponent="GB", position="TE")
        final = {
            **subject,
            "offense_snaps": 3,
            "credited": {"rec_yd": 0},
            "weekly": {"rec_yd": "0"},
        }
        self.assertEqual(qualified(subject, final, "rec_yd")[0], 0)
        for change in (
            {"offense_snaps": 0},
            {"position": "RB"},
            {"weekly": {"rec_yd": "19"}},
            {"credited": {"rec_yd": None}},
        ):
            self.assertIsNone(qualified(subject, {**final, **change}, "rec_yd")[0])
        self.assertIsNone(qualified(subject, None, "rec_yd")[0])


class ParticipationAmendmentTests(unittest.TestCase):
    def setUp(self):
        self.case = dict(
            event="event",
            athlete="GSIS",
            team="CIN",
            opponent="PIT",
            espn_player="01",
            position="RB",
            category="rec",
            state="unknown",
            actual=None,
        )
        self.q = {
            **self.case,
            "terminal_event": "STATUS_FINAL",
            "pfr": {"offense_snaps": 15},
            "pfr_team": "CIN",
            "role_receipt": {
                "confirmed": "RB",
                "strict_v3": "RB",
                "off_snap": 15,
                "official_credits": {"rec": 3},
            },
            "weekly_position": "RB",
            "weekly_exist": True,
            "weekly": {"rec": "3"},
            "source_plays": [[10, "CIN", {"rec": 1}], [28, "CIN", {"rec": 2}]],
            "terminal_roster_member": None,
        }

    def test_explicit_dnp_requires_no_contradictory_participation(self):
        q = {
            **self.q,
            "terminal_roster_member": {"did_not_play": True, "starter": False},
            "weekly_exist": False,
            "pfr": None,
            "source_plays": [],
        }
        self.assertEqual(revised(self.case, q)[0], "dnp")
        self.assertEqual(
            revised(self.case, {**q, "pfr": {"st_snaps": 1}})[0], "unknown"
        )
        self.assertEqual(revised(self.case, {**q, "weekly_exist": True})[0], "unknown")
        self.assertEqual(
            revised(self.case, {**q, "terminal_roster_member": None})[0], "unknown"
        )

    def test_numeric_requires_qualified_role_and_matching_play_and_weekly_credits(self):
        self.assertEqual(revised(self.case, self.q)[:2], ("known", 3))
        for delta in (
            {"weekly": {"rec": "4"}},
            {"role_receipt": None},
            {"weekly_position": "FB"},
            {"source_plays": [[10, "PIT", {"rec": 3}]]},
        ):
            self.assertEqual(revised(self.case, {**self.q, **delta})[0], "unknown")
        with self.assertRaises(ValueError):
            revised(self.case, {**self.q, "terminal_event": "pregame"})
        with self.assertRaises(ValueError):
            revised({**self.case, "state": "known", "actual": 3}, self.q)


if __name__ == "__main__":
    unittest.main()
