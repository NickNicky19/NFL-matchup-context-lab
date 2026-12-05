import unittest
from fractions import Fraction as F
from math import sqrt

from lab.s79_residual import Donor, ResidualBank
from lab.s81_information import crossing, hits, laws, validate_monotonicity, volumes
from lab.s81_information_scores import ranked, evaluate


def board(week, attempts, qb, **overrides):
    row = dict(
        season=2026,
        week=week,
        event=str(week),
        team="CLE",
        opponent="BUF",
        projected_qb=qb,
        qb_attempts=attempts,
        issued_at=f"2026-10-{week:02d}T10:00:00Z",
        commit_at=f"2026-10-{week:02d}T10:01:00Z",
        kickoff=f"2026-10-{week:02d}T12:00:00Z",
    )
    return dict(row, **overrides)


class OpportunitySpread(unittest.TestCase):
    def test_exact_signed_square_root_and_equalities(self):
        errors = [F(n, 4) for n in range(-16, 41)]
        for center in (F(-1), F(7, 6), F(3)):
            for cutoff in (F(-4), F(0), F(3, 2), F(8)):
                for ratio in (F(1), F(9, 4), F(5, 3), F(4, 9)):
                    actual = hits(errors, center, cutoff, ratio)
                    numeric = [float(center) + sqrt(float(ratio)) * float(e - center) for e in errors]
                    expected = sum(x > float(cutoff) + 1e-12 for x in numeric) + F(
                        sum(abs(x - float(cutoff)) < 1e-12 for x in numeric), 2
                    )
                    self.assertEqual(actual, expected)
        self.assertEqual(crossing(F(-1), F(0), F(-3, 2), F(9, 4)), 0)
        with self.assertRaises(ValueError):
            crossing(F(0), F(0), F(0), F(0))

    def test_team_history_strict_order_source_clock_fallback(self):
        sources = [
            board(5, 30, "a"),
            board(6, 34, "a"),
            board(7, 40, "b"),
            board(8, 36, "b", commit_at="2026-10-08T14:00:00Z"),
        ]
        result = volumes(sources)
        k = (2026, 7, "7", "CLE")
        self.assertEqual(result[k][1:], (F(40, 32), "supported", 2, True))
        self.assertIsNone(result[2026, 6, "6", "CLE"][1])
        self.assertIsNone(result[2026, 8, "8", "CLE"][1])
        self.assertEqual(result[k], volumes(sources[::-1] + [board(9, 10000, "c")])[k])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            volumes(sources + sources[:1])

    def test_unchanged_reference_preserved_point_and_chronology(self):
        donors = [
            Donor(2026, 5, f"game{i // 4}", str(i), "rec", "WR", "CLE", F(3), F(i % 7), F(38), F(i % 2))
            for i in range(24)
        ]
        bank = ResidualBank(donors)
        row = dict(
            season=2026,
            week=6,
            person="new",
            role="WR",
            category="rec",
            literal_provider=3,
            line=3.5,
            target_expected_snaps=40,
        )
        unchanged = laws(bank, row, None)
        altered = laws(bank, row, F(9, 4))
        self.assertEqual(unchanged["base"], unchanged["changed"])
        self.assertEqual(
            (unchanged["base"], unchanged["point"]),
            bank.forecast(
                season=2026, week=6, person="new", role="WR", raw=F(3), line=F(7, 2), snaps=F(40)
            )[0]["s79-local-residual-half-v1"],
        )
        self.assertEqual(altered["point"], unchanged["point"])
        with self.assertRaisesRegex(ValueError, "Future"):
            laws(bank, dict(row, week=5), F(1))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            ResidualBank(donors + donors[:1])

    def test_fixed_side_preserves_disagreement_and_stable_ties(self):
        rows = [
            dict(case_id=c, person=a, line=3.5, full=4, base=F(3, 5), changed=p)
            for c, a, p in [
                ("b", "a1", F(4, 5)),
                ("a", "a2", F(4, 5)),
                ("c", "a2", F(4, 5)),
                ("d", "a3", F(2, 5)),
            ]
        ]
        fixed = ranked(rows[::-1], "over", "fixed-website-side", "changed")
        own = ranked(rows, "over", "complete-policy", "changed")
        self.assertEqual([r["case_id"] for r, s in fixed[0]], ["a", "b", "d"])
        self.assertEqual([r["case_id"] for r, s in own[0]], ["a", "b"])
        self.assertEqual(fixed[2], 1)
        self.assertEqual(
            [r["case_id"] for r, s in ranked(rows, "under", "complete-policy", "changed")[0]], ["d"]
        )

    def test_grade_identity_and_monotonicity_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "membership"):
            evaluate([{"case_id": "x"}], [])
        row = dict(
            week=6,
            game="G",
            person="1",
            category="rec",
            source_revision="sha",
            literal_provider=3,
            point=F(3),
            local_donors=7,
            ratio=F(2),
            base=F(3, 5),
            changed=F(11, 20),
            line=2.5,
        )
        self.assertEqual(
            validate_monotonicity([row, dict(row, line=3.5, base=F(1, 2), changed=F(1, 2))]), 1
        )
        with self.assertRaisesRegex(ValueError, "monotonicity"):
            validate_monotonicity([row, dict(row, line=4.5, changed=F(3, 5))])
