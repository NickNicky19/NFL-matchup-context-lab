import unittest

import numpy as np

from lab import s78_expanded as expanded
from lab import s78_linked_grades as grades
from lab import s78_transport as transport
from lab.selection_policy import digest


class LongHistoryAndLinkedGrades(unittest.TestCase):
    def test_each_long_grid_preserves_short_control_availability(self):
        for clock, count in (("calendar", 227), ("count", 226)):
            arms = list(expanded.designs(clock))
            self.assertEqual(len(set(arms)), count)
            self.assertIn((17, 4), arms)
            self.assertIn((0, 17), arms)
        self.assertNotIn((2, 2), expanded.designs("count"))

    def test_maximum_yards_conditioned_on_a_real_catch(self):
        features = np.full((1, 2, 2, len(expanded.WINDOWS), 4), np.nan)
        # Own appearance had no catch; opponent caught a 30-yard pass. Pool the
        # joint distribution, preserving its qualifying mass, before conditioning.
        features[0, 0, 0, 0] = [0, 0, 0, 4]
        features[0, 0, 1, 0] = [30, 1, 1, 4]
        np.testing.assert_allclose(
            expanded.estimate(features, 0, 0, 0)[0], [30, 0.5, 0.5]
        )
        self.assertTrue(np.isnan(expanded.estimate(features, 0, 17, 0)).all())

    def test_recurrence_does_not_create_a_second_week(self):
        self.assertIsNone(expanded.cluster(np.array([1.0, -1.0]), ["18", "18"], True))

    def test_grade_handles_infinite_loss_and_nonappearance(self):
        cases = [
            {
                "offer_id": str(i),
                "game": str(i),
                "gsis": str(i),
                "category": "rec",
                "methods": {"p": {"point": 10, "side": "over", "p_over": 1.0}},
            }
            for i in range(4)
        ]
        labels = [
            dict(offer_id=str(i), state=s, actual=y)
            for i, (s, y) in enumerate(
                [("under", 0), ("over", 20), ("dnp", None), ("unresolved", None)]
            )
        ]
        parent = dict(
            labels_sha256=digest(labels),
            case_identity_sha256=digest([c["offer_id"] for c in cases]),
        )
        result = grades.evaluate(
            cases,
            [dict(arm="p", side="over", capacity=3, ordered=["0", "1", "2"])],
            parent,
            labels,
            ["p"],
            [],
        )
        ordinary = result["ordinary"][0]
        self.assertEqual(ordinary["zero_mass_errors"], 1)
        self.assertIsNone(ordinary["natural_log_loss"])
        self.assertEqual(ordinary["binary_over_brier"], 0.5)
        self.assertEqual(
            (
                ordinary["correct"],
                ordinary["incorrect"],
                ordinary["decided_with_probability"],
            ),
            (1, 1, 2),
        )
        self.assertEqual(result["lists"][0]["ticket"], "has_loss")
        with self.assertRaises(ValueError):
            grades.evaluate(cases, [], parent, list(reversed(labels)), ["p"], [])

    def test_original_orders_are_unique_by_athlete_and_keep_unfilled_slots(self):
        rows = [
            dict(
                offer_id=o,
                gsis=a,
                methods={m: dict(side="under", score=0.6) for m in transport.ARMS},
            )
            for o, a in [("c", "one"), ("b", "two"), ("a", "one")]
        ]
        lists = transport.orders(rows)
        self.assertEqual(len(lists), 36)
        item = next(
            l
            for l in lists
            if l["arm"] == "player" and l["side"] == "under" and l["capacity"] == 6
        )
        self.assertEqual(item["ordered"], ["a", "b"])
