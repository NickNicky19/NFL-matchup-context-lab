import json
from pathlib import Path
import unittest

from lab import factor_support as audit


class FactorSupportTest(unittest.TestCase):
    def test_zero_fills_require_identity_independent_agreement_and_no_conflict(self):
        obs = dict(team="LAR", opponent="ARI", position="RB", event_id="123")
        official = dict(
            **obs, event="123", gsis="00-one", source_conflict=False, corrected=0, independent_value=0
        )
        self.assertEqual(audit.fill_state(None, obs, official), "qualified_zero")
        self.assertEqual(audit.fill_state(None, dict(obs, event_id=None), official), "qualified_zero")
        self.assertEqual(audit.fill_state(0, obs, dict(official, corrected=9)), "original_known")
        for difference, reason in (
            (dict(position="WR"), "historical_position_conflict"),
            (dict(event="456"), "event_conflict"),
            (dict(gsis=None), "unresolved_gsis"),
            (dict(team="PIT"), "team_or_opponent_conflict"),
            (dict(source_conflict=True), "source_conflict"),
            (dict(independent_value=None), "no_corroborated_corrected_value"),
        ):
            with self.subTest(difference=difference):
                self.assertEqual(audit.fill_state(None, obs, dict(official, **difference)), reason)
        self.assertEqual(
            audit.fill_state(None, obs, dict(official, corrected=-2, independent_value=-2)),
            "qualified_nonzero",
        )

    def test_peer_game_prior_and_evidence_neutral(self):
        peers = [
            dict(actual=4, other_average=2),
            dict(actual=4, other_average=2),
            dict(actual=4, other_average=2),
        ]
        self.assertEqual(audit.estimate(peers)[0], 1.25)
        self.assertEqual(audit.estimate(peers, n=1)[0], 1.111)
        self.assertEqual(audit.estimate([]), (1.0, 1.0))
        self.assertEqual(audit.estimate([dict(actual=0, other_average=2)])[0], 0.889)
        with self.assertRaisesRegex(ValueError, "Nonpositive"):
            audit.estimate([dict(actual=0, other_average=0)])

    def test_similarity_endpoints_and_zero_target_fallback(self):
        peers = [dict(other_average=v) for v in (1, 2, 4, 8, 9)]
        self.assertEqual(audit.selected(peers, 4, 3), peers[1:4])
        self.assertEqual(audit.selected(peers, 0, 3), peers[2:])
        self.assertEqual(audit.selected(peers, None, 3, True), peers)

    def test_reject_ambiguous_player_event_and_same_week(self):
        a = dict(
            week=1,
            player_id="X",
            category="rec",
            nflverse_game="2026_01_NYG_DAL",
            event="A",
            team="DAL",
            opponent="NYG",
        )
        with self.assertRaisesRegex(ValueError, "Multiple"):
            audit.independent_index([a, dict(a, event="B")])
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            audit.independent_index([a, dict(a, player_id="Y", event="B")])
        with self.assertRaisesRegex(ValueError, "Out-of-scope"):
            audit.read_history(
                Path(), {"weekly_inputs": [dict(season=2026, week=13)]}, {"observations": {}}, [], {}
            )

    def test_signed_change_zero_coverage_and_dnp(self):
        rows = [
            dict(
                week=7,
                event=g,
                player_id="p",
                category="rec",
                actual=y,
                none=2.0,
                half=2.1,
                full=2.2,
                grade=state,
            )
            for g, y, state in (
                ("a", 3, "native"),
                ("b", 0, "repaired"),
                ("c", None, "unknown"),
                ("d", None, "dnp"),
            )
        ]
        scores = audit.grade(rows, True)
        self.assertEqual((scores["graded"], scores["forecasts"], scores["games"]), (2, 4, 2))
        self.assertEqual(
            (scores["full_closer"], scores["raw_closer"], scores["missing"], scores["statistical_dnp"]),
            (1, 1, 1, 1),
        )
        self.assertEqual(scores["full_minus_raw_mae"], 0.0)
        self.assertEqual(scores, audit.grade(list(reversed(rows)), True))
        self.assertNotIn("point_scores", audit.grade(rows))
        self.assertEqual(audit.grade([], True)["full_minus_raw_mae"], None)

    def test_independent_source_counts_and_full_denominators(self):
        result = json.loads((audit.src.ROOT / "reports/audit3/factor-support.json").read_bytes())
        c = result["all_targets"]
        self.assertEqual((c["targets"], c["upper"], c["lower"], c["unsupported_neutral"]), (1498, 92, 6, 26))
        self.assertEqual(c["targets"], sum(r["targets"] for r in result["target_by_category"].values()))
        self.assertEqual(c["targets"], sum(r["targets"] for r in result["target_by_bound"].values()))
        self.assertEqual(c["bound_by_rounding_only"], 0)
        self.assertEqual(c["target_rows_with_unresolved_peer_event"], 0)
        h = result["historical_all"]
        self.assertEqual(
            (h["eligible"], h["graded"], h["missing"], h["statistical_dnp"]), (8664, 7159, 1485, 20)
        )
        self.assertEqual(h["graded"], sum(r["graded"] for r in result["historical_by_band"].values()))
        for s in result["historical_by_band"].values():
            self.assertEqual(s["eligible"], s["graded"] + s["missing"] + s["statistical_dnp"])
            self.assertEqual(s["graded"], s["full_closer"] + s["raw_closer"] + s["equal_absolute_error"])

    def test_rounding_and_bin_boundaries(self):
        for value, label in zip((0.75, 0.899, 0.9, 1.0, 1.1, 1.101, 1.25), audit.BANDS, strict=True):
            self.assertEqual(audit.band(value), label)
        for value in (0.749, 1.251, 0.9999):
            with self.assertRaises(ValueError):
                audit.band(value)


if __name__ == "__main__":
    unittest.main()
