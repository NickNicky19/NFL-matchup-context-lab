from fractions import Fraction
from unittest import TestCase

from lab.s78_qa import ReferenceHistory, midband, outcome_side, weighted_credits


def fixture():
    schedule, players = [], []
    for w in range(1, 11):
        bye = w == 3
        home = "OTHER" if bye else "H"
        game = dict(
            season=2026,
            week=w,
            kickoff=f"2026-01-{w:02}T18:00:00Z",
            home=home,
            away="A",
            game=f"g{w}",
            event=f"e{w}",
        )
        schedule.append(game)
        if bye:
            continue
        for who, club, opponent, credit, snaps in (
            ("p", "H", "A", w if w != 4 else None, 30),
            ("other", "H", "A", w + 1, 26),
            ("d", "A", "H", 2 * w, 30),
        ):
            players.append(
                dict(
                    season=2026,
                    week=w,
                    gsis=who,
                    team=club,
                    opponent=opponent,
                    role="RB",
                    event=game["event"],
                    game=game["game"],
                    stats={"rush_yd": credit},
                    snaps=snaps,
                    appearance="Positive offensive participation",
                )
            )
    offer = dict(
        season=2026,
        week=8,
        gsis="p",
        role="RB",
        category="rush_yd",
        line=5,
        opponent="H",
    )
    return schedule, players, offer


class ProductionChronologyChecks(TestCase):
    def test_case_factors_invariant_to_unknown_and_future_mutations(self):
        import numpy as np
        from lab import s77_windows, s78_grid

        schedule, source, offer = fixture()
        offer = offer | {"offer_id": "oracle", "team": "H", "line": 5.5}

        def calculate(rows, games):
            return s78_grid.factors(
                [offer],
                s77_windows.Timeline(
                    s77_windows.history_frame(rows),
                    (g | {"completed": True} for g in games),
                ),
            )

        original = calculate(source, schedule)
        corrupted = [
            (r | {"snaps": -1000, "stats": {"rush_yd": -999}})
            if r["week"] >= offer["week"]
            else r
            for r in reversed(source)
        ]
        changed = calculate(corrupted, list(reversed(schedule)))
        self.assertEqual(set(original), set(changed))
        for key in original:
            np.testing.assert_equal(original[key], changed[key])
        self.assertTrue(np.isfinite(original["P"][0, 0, 0, 0]))
        self.assertTrue(np.isnan(original["P"][1, 7, 0, 0]))
        self.assertTrue(np.isnan(original["C"][0, 8, 0, 0]))

    def test_finite_probabilities_and_joint_push_class(self):
        from lab.s78_qa_mixtures import mix, side

        p = (Fraction(8), Fraction(3, 8), Fraction(3, 8), Fraction(1, 4))
        d = (Fraction(5), Fraction(1, 4), Fraction(1, 2), Fraction(1, 4))
        v = mix(p, d, 75)
        self.assertEqual(sum(v[1:]), 1)
        self.assertEqual(v[3], Fraction(1, 4))
        self.assertEqual(v[0], Fraction(29, 4))
        self.assertEqual(side(Fraction(1, 2)), "abstain")
        self.assertIsNone(mix(p, None, 75))
        self.assertEqual(mix(p, None, 100), p)


class IndependentReferenceTests(TestCase):
    def test_equal_game_weight_and_known_zero(self):
        observed = weighted_credits([[0, 10, 10], [0], [10]], 0, 3)
        self.assertEqual(
            (observed.over, observed.under, observed.push),
            (Fraction(5, 9), 0, Fraction(4, 9)),
        )
        self.assertEqual(observed.point, Fraction(50, 9))
        self.assertEqual((observed.eligible, observed.known, observed.games), (5, 5, 3))

    def test_missing_not_zero_and_coverage_boundary(self):
        accepted = weighted_credits([[1, None], [0, 2], [3]], 1, 3)
        self.assertEqual(accepted.known, 4)
        self.assertIsNotNone(accepted.point)
        rejected = weighted_credits([[1, None], [None, 2], [3]], 1, 3)
        self.assertIsNone(rejected.over)
        self.assertEqual((rejected.games, rejected.eligible), (3, 5))

    def test_discrete_midrank_handles_equivalent_fractions(self):
        entries = [Fraction(1, 2)] * 6 + [Fraction(2, 3)] * 4 + [Fraction(3, 4)] * 6
        self.assertEqual(midband(Fraction(3, 6), entries), 0)
        self.assertEqual(midband(Fraction(4, 6), entries), 1)
        self.assertEqual(midband(Fraction(6, 8), entries), 2)
        self.assertEqual(midband(Fraction(6, 8), entries[:15]), -1)

    def test_future_and_same_week_mutation_and_row_order(self):
        games, rows, o = fixture()
        earlier = ReferenceHistory(rows, games)
        mutated = [
            r | {"snaps": 10000, "stats": {"rush_yd": -9999}}
            if r["week"] >= o["week"]
            else r
            for r in rows
        ]
        changed = ReferenceHistory(mutated[::-1], games[::-1])
        for clock, width in [("calendar", 4), ("appearance-game", 4), ("calendar", 0)]:
            self.assertEqual(
                earlier.personal(o, clock, width), changed.personal(o, clock, width)
            )
            self.assertEqual(
                earlier.defense(o, clock, width, True),
                changed.defense(o, clock, width, True),
            )
        self.assertEqual(
            earlier.band_reference(2026, 8, "RB", "rush_yd", "calendar", 4),
            changed.band_reference(2026, 8, "RB", "rush_yd", "calendar", 4),
        )

    def test_bye_and_unknown_appearance_do_not_extend_window(self):
        games, rows, o = fixture()
        hist = ReferenceHistory(rows, games)
        self.assertIsNone(
            hist.personal(o, "appearance-game", 7)
        )  # Six earlier appearances
        self.assertIsNone(hist.defense(o, "appearance-game", 7, False))
        self.assertIsNone(hist.personal(o, "calendar", 8))
        self.assertIsNotNone(hist.personal(o, "calendar", 7))
        window = hist.personal(o, "appearance-game", 4)
        self.assertEqual((window.blocks, window.known, window.point), (4, 3, None))

    def test_duplicate_event_and_player_game_rejected(self):
        games, rows, _ = fixture()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            ReferenceHistory(rows + [rows[0]], games)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            ReferenceHistory(rows, games + [games[0]])

    def test_team_identity_conflict_rejected(self):
        games, rows, _ = fixture()
        with self.assertRaisesRegex(ValueError, "identity"):
            ReferenceHistory([rows[0] | {"opponent": "BAD"}], games)

    def test_dnp_and_unconfirmed_use_excluded_from_probability_scores(self):
        self.assertIsNone(
            outcome_side({"offensive_appearance": False, "actual": 0}, 0.5)
        )
        self.assertIsNone(
            outcome_side({"offensive_appearance": True, "actual": None}, 0.5)
        )
        self.assertEqual(
            outcome_side({"offensive_appearance": True, "actual": 0}, 0.5), "under"
        )
        self.assertEqual(
            outcome_side({"offensive_appearance": True, "actual": 0}, 0), "push"
        )
