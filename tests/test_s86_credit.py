"""Synthetic gamebook checks. None of the fixtures is a real prop or participant."""

import unittest

from lab import s86_credit as credit

GAME = "2026_14_BUF_GB"


def scope():
    event = dict(
        game_id=GAME,
        game_type="REG",
        season=2026,
        week=14,
        espn="42",
        home_team="GB",
        away_team="BUF",
        gameday="2026-12-13",
        gametime="20:20",
    )
    case = dict(
        game=GAME,
        season=2026,
        week=14,
        event="42",
        team="BUF",
        opponent="GB",
        kickoff="2026-12-14T01:20:00Z",
        role="RB",
        category="rush_yd",
        gsis="a",
        line=1.5,
    )
    sides = [
        dict(
            event=GAME,
            week=14,
            team=t,
            opponent=o,
            qualified=dict(rush_yd=True, rush_att=True, rec_yd=True, rec=True),
            periods={
                p: {} for p in ("Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "FULL")
            },
        )
        for t, o in (("BUF", "GB"), ("GB", "BUF"))
    ]
    data = dict(events={GAME: event}, period_team_games=sides, period_player_games=[])
    proof = dict(
        observed_at="2026-12-14T12:00:00Z", games=[dict(event=GAME, sha256="1" * 64)]
    )
    inactive = {
        (GAME, "BUF", "a"): dict(
            status="inactive",
            position="RB",
            roster_sha256="2" * 64,
            pdf_sha256="1" * 64,
        )
    }
    return [case], data, inactive, proof, {GAME: event}


class EventCreditTests(unittest.TestCase):
    def test_sparse_team_zero_needs_explicit_final_and_weekly_evidence(self):
        team = {"periods": {"FULL": {}}, "qualified": {"pass_int": True}}
        weekly = {"passing_interceptions": "0"}
        credit._verify_team(team, weekly, "pass_int", 0)
        with self.assertRaises(ValueError):
            credit._verify_team(team, weekly, "pass_int", 1)
        with self.assertRaises(ValueError):
            credit._verify_team(team, {"passing_interceptions": ""}, "pass_int", 0)
        team["periods"]["FULL"]["pass_int"] = None
        with self.assertRaises(ValueError):
            credit._verify_team(team, weekly, "pass_int", 0)

    def test_roster_and_column_binding(self):
        body = "\n".join(
            (
                " Not Active                         Not Active ",
                "RB 7 A.Player, WR 9                 WR 8 B.Other",
                "C.Receiver",
                "Field Goals",
            )
        )
        away, home = credit._columns(body, "Not Active", "Field Goals")
        row = dict(
            football_name="Chris",
            first_name="John",
            last_name="Receiver",
            jersey_number="9",
            position="WR",
        )
        self.assertTrue(credit._listed(row, away))
        self.assertFalse(credit._listed(row, home))
        self.assertFalse(credit._listed(row, away + ", WR 9 C.Receiver"))
        for field, value in (
            ("football_name", ""),
            ("jersey_number", "8"),
            ("position", "RB"),
        ):
            self.assertFalse(credit._listed({**row, field: value}, away))

    def test_explicit_inactive_requires_final_event_correct_role_and_receipt(self):
        cases, data, inactive, proof, schedule = scope()
        self.assertEqual(
            credit.supplement(cases, data, inactive, proof, schedule)[0],
            [("dnp", None)],
        )
        self.assertEqual(
            credit.supplement(cases, data, {}, proof, schedule)[0],
            [("unresolved", None)],
        )
        wrong = [dict(cases[0], role="WR")]
        self.assertEqual(
            credit.supplement(wrong, data, inactive, proof, schedule)[0],
            [("unresolved", None)],
        )
        self.assertEqual(
            credit.supplement(cases, dict(data, events={}), inactive, proof, schedule)[
                0
            ],
            [("unresolved", None)],
        )
        with self.assertRaisesRegex(ValueError, "Unbound nonappearance"):
            credit.supplement(cases, data, inactive, dict(proof, games=[]), schedule)

    def test_clock_and_identity(self):
        cases, data, inactive, proof, schedule = scope()
        for before in (
            dict(proof, observed_at=cases[0]["kickoff"]),
            dict(proof, observed_at="2026-12-13T09:00Z"),
        ):
            units, finals, held = credit.supplement(
                cases, data, inactive, before, schedule
            )
            self.assertFalse(finals)
            self.assertIn(GAME, held)
            self.assertEqual(units, [("unresolved", None)])
        for bad in (
            dict(cases[0], week=13),
            dict(cases[0], event="1"),
            dict(cases[0], opponent="TB"),
        ):
            with self.assertRaises(ValueError):
                credit.supplement([bad, *cases], data, inactive, proof, schedule)

    def test_halfback_role_with_signed_and_zero_credits(self):
        cases, data, inactive, proof, schedule = scope()
        roster = dict(
            status="ACT",
            position="RB",
            gsis_id="a",
            pfr_id="id",
            jersey_number="7",
            full_name="A Player",
        )
        snap = dict(position="HB", offense_snaps="14", pfr_player_id="id")
        box = data["period_team_games"][0]
        text = "HB 7 A.Player\n A.Player HB 14 31%"
        plays = [
            (1, 2, 1, "a", dict(rush_att=1, rush_yd=-3)),
            (2, 3, 2, "a", dict(rec=1)),
        ]
        weekly = dict(
            player_name="A.Player",
            position="RB",
            player_id="a",
            carries="1",
            rushing_yards="-3",
            receptions="1",
            receiving_yards="0",
        )
        for bad in (
            dict(snap, offense_snaps="0"),
            dict(snap, pfr_player_id="wrong"),
            dict(snap, position="FB"),
        ):
            self.assertIsNone(
                credit._halfback(data, roster, weekly, bad, text, plays, box)
            )
        with self.assertRaisesRegex(ValueError, "disagree"):
            credit._halfback(
                data, roster, dict(weekly, rushing_yards="3"), snap, text, plays, box
            )
        self.assertFalse(data["period_player_games"])
        credit._halfback(data, roster, weekly, snap, text, plays, box)
        cases.extend([dict(cases[0], category="rec_yd"), dict(cases[0], line=-3)])
        self.assertEqual(
            credit.supplement(cases, data, {}, proof, schedule)[0],
            [("under", -3), ("under", 0), ("push", -3)],
        )
        with self.assertRaisesRegex(ValueError, "Contradictory"):
            credit.supplement(cases, data, inactive, proof, schedule)
