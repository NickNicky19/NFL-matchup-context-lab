from fractions import Fraction as F
from unittest import TestCase

from lab.s79_residual import Donor, ResidualBank, PRIMARY
from lab.s81a_tactical_player import shifted_laws
from lab.s81a_tactical_team import measured, team_predictions


def game(w, t, d, actual):
    return dict(
        week=w,
        season=2026,
        team=t,
        opponent=d,
        event=f"2026_{w}_{t}_{d}",
        pass_play=20,
        scramble_play=3,
        sack_play=2,
        other_rush=25,
        neutral=25,
        neutral_dropback=12,
        pass_att=21,
        rec_tgt=actual,
    )


def example():
    board = [game(w, "T", "X", 10) for w in range(1, 6)]
    for w, team, n in ((3, "P", 20), (4, "Q", 0)):
        board.extend(
            [game(1, team, "X", 10), game(2, team, "Y", 10), game(w, team, "D", n)]
        )
    board[-1]["neutral_dropback"] = 17
    board[-4]["neutral_dropback"] = 10
    return board + [game(6, "T", "D", 100)]


class TacticalAdaptation(TestCase):
    def test_donor_departures_sign_and_tactic_credit_distinction(self):
        r = example()
        target = next(p for p in team_predictions(r) if p["week"] == 6)
        n = target["forecasts"]["rec_tgt"]
        self.assertEqual(n["n_donors"], 2)
        self.assertEqual(n["analog"], n["offense"])
        self.assertEqual(len(target["donor_games"]), 2)
        self.assertEqual(measured(r[0])["ordinary_dropback_share"], F(1, 2))
        self.assertEqual(measured(r[0])["pass_att"], 21)

    def test_target_and_future_mutation_same_week_isolation(self):
        source = example()
        target = next(p for p in team_predictions(source) if p["week"] == 6)
        modified = [
            dict(r, rec_tgt=7777, neutral_dropback=25) if r["week"] == 6 else r
            for r in source
        ]
        modified.extend([game(6, "Q", "D", 999), game(7, "P", "D", 200)])
        got = next(
            p
            for p in team_predictions(modified[::-1])
            if p["week"] == 6 and p["team"] == "T"
        )
        self.assertEqual(got, target)
        self.assertEqual(
            target["forecasts"]["neutral_dropback_share"]["analog"],
            F(12, 25) + F(3, 150),
        )

    def test_donor_eligibility_fallback_and_bad_denominators(self):
        r = [g for g in example() if g["team"] != "P"]
        p = next(p for p in team_predictions(r) if p["week"] == 6)
        self.assertEqual(p["forecasts"]["rec_tgt"]["n_donors"], 1)
        self.assertEqual(
            p["forecasts"]["rec_tgt"]["analog"], p["forecasts"]["rec_tgt"]["offense"]
        )
        with self.assertRaisesRegex(ValueError, "denominator"):
            measured(dict(r[0], neutral=0, neutral_dropback=1))
        self.assertIsNone(
            measured(dict(r[0], neutral=0, neutral_dropback=0))[
                "neutral_dropback_share"
            ]
        )
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            team_predictions(r + [r[0]])

    def test_exact_shift_local_law_and_reversed_time(self):
        donors = [
            Donor(
                2026,
                1,
                str(i // 5),
                str(i),
                "rec",
                "WR",
                "T",
                F(4),
                F(i % 9),
                F(40),
                F(1, 2),
            )
            for i in range(25)
        ]
        bank = ResidualBank(donors)
        r = dict(
            week=2,
            season=2026,
            line=4.5,
            person="N",
            role="WR",
            literal_provider=4,
            target_expected_snaps=40,
        )
        saved, _ = bank.forecast(
            week=2,
            season=2026,
            line=F(9, 2),
            person="N",
            role="WR",
            raw=F(4),
            snaps=F(40),
        )
        p = saved[PRIMARY][0]
        r["original_law"] = [p.numerator, p.denominator]
        result = shifted_laws(bank, r, F(0))
        self.assertEqual(result["base"], result["changed"])
        self.assertGreater(shifted_laws(bank, r, F(1))["changed"], p)
        with self.assertRaisesRegex(ValueError, "donor"):
            shifted_laws(bank, dict(r, week=1), F(0))
        with self.assertRaisesRegex(ValueError, "differs"):
            shifted_laws(bank, dict(r, original_law=[1, 2]), F(0))
