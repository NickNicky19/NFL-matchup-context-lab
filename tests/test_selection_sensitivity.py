import json
from pathlib import Path
import unittest

from lab import selection_sensitivity as sc


def fixture():
    c = dict(
        id=0,
        week=9,
        g="game",
        p="player",
        k="rec",
        origin="origin",
        book="book",
        line=1.5,
        team="A",
        opp="B",
        pos="TE",
        period="player_game",
        source="literal_saved_provider_projection",
        points={"0": 1, "0.5": 1.1, "1": 1.2},
        verdict="UNKNOWN",
        actual=None,
        participation="unknown",
    )
    p = dict(
        week=9,
        event="game",
        player_id="player",
        category="rec",
        period="player_game",
        book="book",
        line=1.5,
        team="A",
        opponent="B",
        position="TE",
        none=1,
        half=1.1,
        full=1.2,
        actual=0,
        grade="repaired",
    )
    return c, p


class SelectionGradeTests(unittest.TestCase):
    def test_zero_preserves_original_case(self):
        c, p = fixture()
        old = dict(c)
        d = sc.attach(c, p, {})
        self.assertEqual((d["actual"], d["y"], d["verdict"]), (0, 0, "UNDER"))
        self.assertEqual(c, old)
        self.assertEqual(d["original_verdict"], "UNKNOWN")

    def test_known_grades_cannot_be_revised_silently(self):
        c, p = fixture()
        for y, verdict, actual, grade in [
            (0, "UNDER", None, "unknown"),
            (0, "UNDER", 1, "repaired"),
            (None, "DNP", 0, "repaired"),
        ]:
            with self.subTest(y=y, verdict=verdict):
                with self.assertRaisesRegex(ValueError, "known statistical result"):
                    sc.attach(
                        {**c, "actual": y, "verdict": verdict}, {**p, "actual": actual, "grade": grade}, {}
                    )

    def test_nonappearance_and_participation(self):
        c, p = fixture()
        zero = sc.attach(c, p, {sc.target(c): "Nonoffensive snaps only"})
        self.assertEqual(zero["label_evidence"], "Nonoffensive snaps only")
        dnp = sc.attach(c, {**p, "grade": "dnp", "actual": None}, {})
        self.assertEqual((dnp["y"], dnp["verdict"]), (None, "DNP"))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            sc.attach(c, {**p, "grade": "dnp"}, {})
        f = sc.attach({**c, "source": "reconstructed_exact_saved_history_values"}, None, {})
        self.assertEqual((f["y"], f["verdict"]), (None, "UNKNOWN"))

    def test_reject_changed_book_threshold_model_role_and_duplicates(self):
        c, p = fixture()
        for amendment in (
            {"book": "other"},
            {"line": 2.5},
            {"source": "other"},
            {"period": "half"},
            {"team": "other"},
            {"points": {**c["points"], "0": 1.5}},
        ):
            with self.subTest(amendment=amendment):
                with self.assertRaises(ValueError):
                    sc.attach({**c, **amendment}, p, {})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            sc.make_lookup([c, c], sc.offer)
        with self.assertRaisesRegex(ValueError, "Missing"):
            sc.attach(c, None, {})

    def test_sharp_bound_couples_the_same_unknown_label(self):
        rows = [
            dict(verdict="UNKNOWN", y=None, probs={"0_raw": [0.2, 0, 0.8], "neutral": [0.5, 0, 0.5]}),
            dict(verdict="DNP", y=None, probs={"0_raw": [0.6, 0, 0.4], "neutral": [0.5, 0, 0.5]}),
        ]
        b = sc.bound_binary(rows, "0_raw", "neutral")
        self.assertEqual(b["population"], 1)
        self.assertAlmostEqual(b["lower"], 0.04 - 0.25)
        self.assertAlmostEqual(b["upper"], 0.64 - 0.25)

    def test_cumulative_thresholds_drop_ties_and_keep_unresolved(self):
        rows = [
            dict(verdict=v, y=y, g="game", week=12, probs={"0_raw": [1 - p, 0, p]})
            for p, v, y in ((0.9, "OVER", 1), (0.9, "UNKNOWN", None), (0.5, "UNDER", 0))
        ]
        out = next(
            x
            for x in sc.risk_coverage(rows, "0_raw")
            if x["side"] == "over" and x["minimum_confidence"] == 0.9
        )
        self.assertEqual((out["selected"], out["decided"], out["unknown"]), (2, 1, 1))
        self.assertEqual(out["risk"], 0)

    def test_strict_point_abstention_is_neither_push_nor_missing_actual(self):
        rows = [
            dict(actual=y, none=p, line=4, grade=g)
            for y, p, g in (
                (1, 4, "native"),
                (4, 7, "repaired"),
                (None, 4, "unknown"),
                (None, 3, "dnp"),
                (2, 1, "native"),
                (2, 7, "native"),
            )
        ]
        tally = sc.strict_point_sides(rows, "none")
        self.assertEqual(
            (
                tally["known_outcome_with_point_tied_to_line"],
                tally["statistical_push"],
                tally["unknown_outcome"],
            ),
            (1, 1, 1),
        )
        self.assertEqual((tally["hit"], tally["miss"], tally["statistical_dnp"]), (1, 1, 1))
        self.assertEqual(sum(tally.values()), 6)

    def test_received_independent_witness_covers_only_its_four_games(self):
        path = Path(__file__).resolve().parents[1] / "reports/audit3/selection-sensitivity.json"
        w = json.loads(path.read_bytes())["b_exact_case_readback"]
        self.assertEqual((w["joins"], w["zero_joins"], w["dnp_joins"], w["disagreements"]), (21, 7, 14, 0))
        self.assertEqual((w["four_game_lab"]["eligible"], w["four_game_lab"]["lab_only_numeric"]), (177, 4))
        self.assertEqual(
            w["v1_week12_on_lab_repaired_view"], dict(eligible=618, known=580, dnp=9, unknown=29)
        )
        self.assertEqual(w["b_partial_v2"]["after"], dict(known=525, statistical_dnp=9, unknown=84))

    def test_released_case_and_order_reconciliation(self):
        path = Path(__file__).resolve().parents[1] / "reports/audit3/selection-sensitivity.json"
        report = json.loads(path.read_bytes())
        self.assertEqual(report["privately_retained"]["crosswalk_cases"], 2303)
        self.assertEqual(report["privately_retained"]["ordered_lists"], 96)
        self.assertEqual(sum(r["cases"] for r in report["transitions"]), 2303)
        row = next(
            r
            for r in report["selections"]
            if (r["model"], r["week"], r["side"], r["capacity"], r["view"])
            == ("alpha_1", None, "under", 12, sc.NEW)
        )
        self.assertEqual((row["wins"], row["losses"], row["dnp"], row["unknown"]), (37, 9, 2, 0))
        ties = [
            r["known_outcome_with_point_tied_to_line"]
            for r in report["corrected_provider_strict_sides"]
            if r["category"] == "all"
        ]
        self.assertEqual(ties, [28, 32, 36])
