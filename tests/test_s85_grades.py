import unittest

from lab import s85_grades as m


class PartialOwnerFinalTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(offer_id="a", game="Sunday", kickoff="2026-12-06T18:00Z", line=0.5),
            dict(offer_id="b", game="Monday", kickoff="2026-12-08T01:00Z", line=-0.5),
        ]
        self.before = dict(
            observed="2026-12-07T03:00Z",
            finals=["Sunday"],
            units={"a": ["under", 0], "b": ["awaiting final", None]},
        )
        self.new = {"a": ["unknown participation or credit", None], "b": ["under", -4]}

    def test_independent_game_progress_preserves_known_zero(self):
        u, held, g = m.merge_final_observation(
            self.rows, self.before, self.new, ["Monday"], "2026-12-08T06:00Z"
        )
        self.assertEqual(
            (u["a"], u["b"], held, g),
            (["under", 0], ["under", -4], ["a"], ["Monday", "Sunday"]),
        )

    def test_no_future_grade_or_swapped_threshold(self):
        for clock, state in [
            ("2026-12-07T04:00Z", ["under", -4]),
            ("2026-12-08T06:00Z", ["over", -4]),
        ]:
            with self.assertRaises(ValueError):
                m.merge_final_observation(
                    self.rows, self.before, dict(self.new, b=state), ["Monday"], clock
                )

    def test_dnp_is_distinct_from_zero_or_unplayed_game(self):
        end = "2026-12-08T06:00Z"
        with self.assertRaises(ValueError):
            m.merge_final_observation(
                self.rows,
                self.before,
                dict(self.new, b=["statistical DNP", 0]),
                ["Monday"],
                end,
            )
        with self.assertRaises(ValueError):
            m.merge_final_observation(
                self.rows,
                self.before,
                dict(self.new, b=["statistical DNP", None]),
                [],
                end,
            )
        units, _, _ = m.merge_final_observation(
            self.rows,
            self.before,
            dict(self.new, b=["statistical DNP", None]),
            ["Monday"],
            end,
        )
        self.assertEqual(units["b"], ["statistical DNP", None])

    def test_changed_membership_refused(self):
        with self.assertRaises(ValueError):
            m.merge_final_observation(
                self.rows[:1], self.before, self.new, ["Monday"], "2026-12-08T06:00Z"
            )

    def test_report_rejects_mutated_underlying_grade(self):
        with self.assertRaises(ValueError):
            m.report_grade(
                {"cases": [], "lists": []},
                {"issue_sha256": "different"},
                {},
                {"units": {}, "issue_sha256": "different"},
            )


if __name__ == "__main__":
    unittest.main()
