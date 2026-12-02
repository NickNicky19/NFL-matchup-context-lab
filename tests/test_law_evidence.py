"""Frozen comparator contracts. Tests do not estimate football accuracy."""
import hashlib
import json
import unittest
from pathlib import Path

from lab.law_evidence import board_offers, eligible_roles, Evidence

ROOT = Path(__file__).resolve().parents[1]


class LawEvidenceTests(unittest.TestCase):
    def test_owner_role_population(self):
        self.assertEqual(eligible_roles(None, "A", "fpts", {}), set())
        self.assertEqual(eligible_roles({"roles": ["QB"]}, "B", "pass_att", {}), {"QB"})
        self.assertEqual(eligible_roles({"roles": "Qualified WR/TE only per historical handoff"},
                                        "C", "rec", {}), {"WR", "TE"})
        self.assertIsNone(eligible_roles({"id": "unknown"}, "C", "rec", {}))
        self.assertEqual(eligible_roles({"id": "C-FORWARD-P2-v4/pass_yd"}, "C", "pass_yd",
                                       {"pass_yd": {"QB"}}), {"QB"})

    def test_exact_offer_key(self):
        game = {"id": "7", "home": "KC", "away": "NYG", "kickoff": "2026-12-03T20:00Z"}
        prop = {"key": "rec", "line_from": "dk", "line": 4.5, "sleeper": {"line": 5.5}}
        player = {"id": "122", "name": "Local sample", "pos": "WR", "game_id": "7",
                  "team": "KC", "opp": "NYG", "props": [prop]}
        board = {"players": [player], "games": [game], "season": 2026, "week": 13}
        keys = board_offers(board)
        self.assertEqual(keys, {(2026, 13, "7", "122", "rec", "dk", 4.5, "full_game"): "WR",
                                (2026, 13, "7", "122", "rec", "sleeper", 5.5, "full_game"): "WR"})
        with self.assertRaisesRegex(ValueError, "Duplicate board offer"):
            board_offers(dict(board, players=[player, player]))

    def test_frozen_no_fit_exports(self):
        root = ROOT / "site/data/laws"
        manifest = json.loads((root / "manifest.json").read_bytes())
        for dataset in manifest["datasets"]:
            for part in dataset["partitions"]:
                raw = (root / part["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
                self.assertEqual(len(json.loads(raw)), part["rows"])
        summary = manifest["summary"]
        self.assertEqual(summary["shape_overlap_by_owner"], {"A": 837, "B": 837, "C": 787})
        self.assertEqual(summary["exact_offer_probabilities"], 0)
        self.assertEqual(summary["w10_frozen_reception_law"]["issued"], 25)
        self.assertEqual(summary["w10_frozen_reception_law"]["n"], 18)
        self.assertAlmostEqual(summary["w10_frozen_reception_law"]["nll"], 1.7810908962499663)
        self.assertEqual(summary["a_calibrators_worse_than_own_base"], 8)

    def test_empty_bin_stays_unestimated(self):
        rows = json.loads((ROOT / "site/data/laws/reliability.json").read_bytes())
        for r in rows:
            self.assertLess(r["lower"], r["upper"])
            if r["n"]:
                self.assertLessEqual(0, r["observed_rate"])
                self.assertLessEqual(r["observed_rate"], 1)
            else:
                self.assertIsNone(r["observed_rate"])
                self.assertIsNone(r["mean_probability"])
        for side in ("Over", "Under", "Push"):
            passing = [r for r in rows if r["category"] == "pass_td" and r["side"] == side]
            self.assertEqual(sum(r["n"] for r in passing), 80)
            self.assertEqual(len(passing), 10)

    def test_private_cache_gate(self):
        with self.assertRaisesRegex(ValueError, "outside the public"):
            Evidence(ROOT / "site/data")
