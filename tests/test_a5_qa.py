import itertools
import math
import unittest
from statistics import fmean

from lab.a5_qa_operations import git_tree, oid
from lab.a5_qa_science import crps, normalized_keys, ratio_bound, reference_laws, score


class IndependentReferences(unittest.TestCase):
    def test_official_tree_rejects_changed_source_with_unchanged_label(self):
        # Git records subdirectories as mode 40000 and sorts them with a trailing slash.
        a, b = "01" * 20, "02" * 20
        data = (
            b"100644 a.txt\0" + bytes.fromhex(a) + b"40000 games\0" + bytes.fromhex(b)
        )
        tree_hash = oid("tree", data)
        rows = dict(
            sha=tree_hash,
            truncated=False,
            tree=[
                dict(path="games", mode="040000", type="tree", sha=b),
                dict(path="a.txt", mode="100644", type="blob", sha=a),
            ],
        )
        self.assertEqual(git_tree(rows, tree_hash)["games"]["sha"], b)
        rows["tree"][1]["sha"] = b
        with self.assertRaisesRegex(ValueError, "disagrees"):
            git_tree(rows, tree_hash)
        rows["truncated"] = True
        with self.assertRaisesRegex(ValueError, "truncated"):
            git_tree(rows, tree_hash)

    def test_game_exclusion_and_future_issue_mutation(self):
        target = ("W9/originA", "game0", "receiving", 0.6)
        rows = [target, ("W9/originA", "game0", "receiving", 0.97)]
        rows.extend(
            ("W9/originA", g, "receiving", p)
            for g, p in zip(
                ["A"] * 3 + ["B"] * 3 + ["C"] * 3, [0.1] * 3 + [0.3] * 3 + [0.8] * 3
            )
        )
        expected = reference_laws(rows)[target]
        self.assertAlmostEqual(expected[1], 0.6)
        self.assertEqual(expected[3:], (9, 3))
        future = [("W10/originB", "D", "receiving", 0.99)] * 90
        other_game = list(rows)
        other_game[1] = ("W9/originA", "game0", "receiving", 0.001)
        self.assertEqual(expected, reference_laws((other_game + future)[::-1])[target])
        changed = rows.copy()
        changed[-1] = ("W9/originA", "C", "receiving", 0.4)
        self.assertNotEqual(expected[1], reference_laws(changed)[target][1])

    def test_missing_anchor_population_and_abstention(self):
        rows = [("W9", "x", "yards", 0.8), ("W9", "y", "yards", None)]
        laws = reference_laws(rows)
        self.assertEqual(laws[rows[0]][2:], (0.5, 0, 0))
        self.assertEqual(laws[rows[1]], (None, None, None, 0, 0))
        rows.extend([("W9", f"g{i // 3}", "another-category", 0.25) for i in range(9)])
        self.assertEqual(reference_laws(rows)[rows[0]][2:], (0.25, 9, 3))

    def test_discrete_crps_is_distribution_not_point_error(self):
        arm = {"law": [[-3, 0.25], [2, 0.25], [8, 0.5]]}
        for y in (-10, -3, 0, 2, 8, 20):
            one = sum(p * abs(v - y) for v, p in arm["law"])
            two = sum(p * q * abs(v - z) for v, p in arm["law"] for z, q in arm["law"])
            self.assertAlmostEqual(crps(arm, y), one - two / 2)
        with self.assertRaisesRegex(ValueError, "duplicate discrete"):
            crps({"law": [[3, 0.5], [3, 0.5]]}, 3)

    def test_invalid_probability_classes_and_duplicate_forecasts(self):
        self.assertAlmostEqual(score({"p": [0.25, 0.75, 0]}, 1, "brier"), 0.125)
        for law in ([-0.1, 0.4, 0.7], [0.1, 0.2, 0.6], [math.nan, 0.3, 0.7]):
            with self.assertRaises(ValueError):
                score({"p": law}, 2, "brier")
        with self.assertRaisesRegex(ValueError, "Duplicate original key"):
            normalized_keys(
                [{"event": "g", "id": 7}, {"event": "g", "id": 7}], ("event", "id")
            )

    def test_marginal_missing_bounds_against_exhaustive_dnp_binary_states(self):
        known = [-0.35, 0.1, 0.02]
        possibilities = [(-0.30, 0.61), (-0.05, 0.14), (-0.22, 0.31), (0.12, 0.15)]
        values = [
            fmean(known + [v for v in assign if v is not None])
            for assign in itertools.product(*[(None, *p) for p in possibilities])
        ]
        self.assertAlmostEqual(
            ratio_bound(known, [a for a, _ in possibilities], True), min(values)
        )
        self.assertAlmostEqual(
            ratio_bound(known, [b for _, b in possibilities], False), max(values)
        )
        self.assertEqual(ratio_bound([0.07], [], True), 0.07)


if __name__ == "__main__":
    unittest.main()
