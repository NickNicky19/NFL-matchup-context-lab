"""Invariant, source-edition and denominator tests for the registered confidence study."""

from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
from types import SimpleNamespace
import unittest

import numpy as np

from lab.s77_windows import ROOT
from lab.s79_confidence import credited, earlier_controls, shrink, support
from lab.s79_confidence_scores import (
    Frames,
    interval,
    midrank_auc,
    panel,
    probability_metrics,
    validate_forecast,
)


def offer(id_, week, game, player, line, raw=None):
    return dict(
        offer_id=id_,
        week=week,
        game=game,
        gsis=player,
        line=line,
        category="rec",
        literal_provider=raw,
    )


def grade(actual, state="qualified offensive appearance"):
    return dict(
        state=state,
        actual=actual,
        offensive_appearance=state == "qualified offensive appearance",
    )


class ConfidenceTests(unittest.TestCase):
    def test_earlier_prevalence_weights_games_and_athletes(self):
        # First game's athletes have rates 0.5 and 1, second game's single athlete 0.
        rows = [
            offer("a", 6, "first", "one", 1.5, 3),
            offer("b", 6, "first", "one", 2.5, 3),
            offer("bb", 6, "first", "one", 2.5, 3),
            offer("c", 6, "first", "two", 1.5, 3),
            offer("d", 6, "second", "three", 2.5, 3),
            offer("x", 7, "target", "one", 1.5),
        ]
        labels = {r["offer_id"]: grade(2) for r in rows[:-1]}
        a = earlier_controls(rows, labels, 7)
        self.assertEqual(a[0]["rec"], Fraction(11, 24))
        self.assertEqual(a[1]["rec", "one"], 1)
        self.assertEqual(earlier_controls(rows[::-1], labels, 7), a)
        # Missing current label or a poisoned current/future label must not be read.
        labels["x"] = object()
        rows.append(offer("future", 8, "future", "one", 100.5, 100))
        self.assertEqual(earlier_controls(rows, labels, 7), a)
        self.assertEqual(earlier_controls(rows, labels, 6), ({}, {}))

    def test_retain_genuine_zero_exclude_nonappearance_and_unknown(self):
        self.assertTrue(credited(grade(0)))
        self.assertFalse(
            credited(grade(0, "known statistical outcome; offensive use unconfirmed"))
        )
        self.assertFalse(credited(grade(None, "statistical DNP")))
        self.assertFalse(credited(grade(None)))

    def test_game_and_athlete_overlap_is_grouped_before_ess(self):
        one, two, three = (
            SimpleNamespace(event=g, player=p)
            for g, p in (("G1", "A"), ("G2", "A"), ("G1", "B"))
        )
        # Own weights 3/8 each; two comparable peers in G1 each add 1/8.
        ess, f = support([one, two], [[one, three]])
        self.assertEqual(ess, Fraction(32, 17))
        self.assertEqual(f["overlapping_appearances"], 1)
        self.assertEqual(f["shared_athletes"], 1)
        self.assertEqual(f["unique_donor_games"], 2)
        with self.assertRaisesRegex(ValueError, "Mixed defensive"):
            support([one, two], [[one, two]])
        self.assertEqual(shrink(Fraction(1), 4), Fraction(3, 4))
        self.assertEqual(shrink(Fraction(0), 4), Fraction(1, 4))

    def test_auc_ties_and_strict_infinite_loss(self):
        p, y = np.array([0.5, 0.5, 1, 0]), np.array([0, 1, 0, 0])
        self.assertEqual(midrank_auc(p, y), 0.5)
        result = probability_metrics(p, y)
        self.assertEqual(result["log_loss_state"], "infinite")
        self.assertIsNone(result["log_loss"])
        self.assertEqual(result["zero_mass_misses"], 1)
        json.dumps(result, allow_nan=False)
        self.assertIsNone(
            probability_metrics(np.ones(3) / 2, np.array([0, 1, 1]))[
                "calibration_slope"
            ]
        )

    def test_exact_tail_membership_and_source_direction_on_fp_ties(self):
        def case(i, pair):
            return dict(
                id=str(i),
                category="rec",
                week=7,
                game="g",
                role="TE",
                player="p",
                common=True,
                line=1.5,
                p={
                    "p75": pair,
                    "league": [5000000000000001, 10**16],
                    "neutral": [1, 2],
                },
            )

        a, b = 9 * 10**17, 10**18
        rows = [
            case(i, p) for i, p in enumerate(([9, 10], [a - 1, b], [1, 10], [1, 2]))
        ]
        grades = [
            dict(
                actual=0,
                use=True,
                state="qualified offensive appearance",
                verified_zero=True,
                native=None,
                native_bound=False,
            )
            for _ in rows
        ]
        c = Frames(rows, grades, {(r["id"], "league"): 0 for r in rows})
        self.assertEqual(c.level["p75"].tolist(), [90, 89, 90, 50])
        result = panel(c, "league", c.common, "mixed")
        self.assertEqual((result["issued"], result["graded"]), (0, 4))
        self.assertIsNone(result["accuracy"])

    def test_signed_uncertainty_does_not_clip_negative_gaps_to_zero(self):
        values = np.array([-0.4, -0.5, -0.3, -0.4])
        self.assertLess(interval(values, np.arange(4))[1], 0)
        self.assertIsNone(interval(values, np.ones(4)))

    def test_altered_frozen_case_rejected_before_grading(self):
        with TemporaryDirectory() as out:
            target = Path(out) / "changed.gz"
            with gzip.open(target, "wb") as f:
                f.write(b'{"id":"preserved","p":{"p75":[1,1]}}\n')
            with self.assertRaisesRegex(ValueError, "Changed original confidence"):
                validate_forecast(target)

    def test_published_source_reconstruction(self):
        path = ROOT / "reports/section79/confidence-results.json"
        data = json.loads(path.read_text())
        self.assertEqual(
            data["universe"],
            dict(
                offers=7653,
                common=6401,
                graded=6282,
                dnp=32,
                unresolved=87,
                use_unconfirmed=0,
            ),
        )
        r = next(
            s
            for s in data["reliability"]
            if s["category"] == "all"
            and s["method"] == "p75"
            and s["group"] == "at_least_90"
        )
        self.assertEqual(
            [
                r[k]
                for k in (
                    "issued",
                    "graded",
                    "wins",
                    "unknown",
                    "games",
                    "players",
                    "weeks",
                )
            ],
            [89, 84, 50, 5, 28, 30, 7],
        )
        self.assertAlmostEqual(r["mean_confidence"], 0.930289234)
        self.assertEqual(data["matched_grades"]["original_90"]["matched"], 72)
        self.assertEqual(
            data["independent_identities"]["original_90"][
                "distinct_athlete_event_category_thresholds"
            ],
            51,
        )
        self.assertLess(data["paired"][0]["game_interval"]["family95"][1], 0)
        self.assertGreater(data["paired"][1]["week_interval"]["family95"][0], 0)
        self.assertGreater(data["paired"][2]["week_interval"]["family95"][0], 0)


if __name__ == "__main__":
    unittest.main()
