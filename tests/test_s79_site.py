"""Independent readback checks for the Section 79 browser edition."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab.s79_site import ROOT, project, weekly_confirmation
from lab.s77_site import HISTORICAL

PACK = ROOT / "site/data/section79"
REPORTS = ROOT / "reports/section79"


class SelectionResearchPublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads((PACK / "index.json").read_bytes())
        cls.tables = {table["id"]: table for table in cls.index["datasets"]}

    def records(self, table, **filters):
        for part in self.tables[table]["partitions"]:
            fixed = part["constant_fields"]
            if any(k in fixed and fixed[k] != v for k, v in filters.items()):
                continue
            body = (PACK / part["path"]).read_bytes()
            self.assertEqual(sha256(body).hexdigest(), part["sha256"])
            for vector in json.loads(body):
                row = {**fixed, **dict(zip(part["value_fields"], vector, strict=True))}
                if all(row.get(k) == v for k, v in filters.items()):
                    yield row

    def test_aggregate_boundary_and_source_hashes(self):
        banned = {"player_id","player","offer_id","line","period_line","player_name","price",
                  "case_id","raw_point","quote","book","game_id","outcome","grade_body"}
        for ref in self.index["dataset_sources"]:
            root = ROOT if ref["name"].startswith("releases/") else REPORTS
            self.assertEqual(sha256((root / ref["name"]).read_bytes()).hexdigest(), ref["sha256"])
        for ds in self.tables.values():
            self.assertFalse(banned.intersection(c["key"] for c in ds["columns"]))
        self.assertEqual(project({"quote": 19.5, "offer_id": "secret", "week": 0, "known": 0}), {"known": 0})
        with self.assertRaises(ValueError):
            project({"method": {"quote": 10}})
        with self.assertRaises(ValueError):
            project({"brier": float("inf")})

    def test_frozen_website_coverage_matches_immutable_s78_results(self):
        filters = dict(method="saved-website-frozen", category="all", mask="common-all", side="under")
        expected = {1:(7,0), 3:(15,6), 6:(29,12), 12:(56,24)}
        for cap, outcome in expected.items():
            rows = list(self.records("pick_capacity", **filters, capacity=cap, week=None))
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual((row["wins"], row["losses"]), outcome)
            self.assertEqual(row["status"], HISTORICAL)
            self.assertEqual(row["wins"]+row["losses"]+row["statistical_dnp"]+row["unknown"]+row["push"],
                             row["selected"])

    def test_native_issued_orders_and_random_comparators_have_separate_scopes(self):
        row, = self.records("pick_native", method="issued-full", window="W9–12", capacity=12, side="under")
        self.assertEqual((row["wins"], row["losses"], row["statistical_dnp"], row["slots"]), (37,9,2,48))
        random, = self.records("pick_random", method="always-side", mask="common-all", capacity=12, side="under")
        self.assertEqual((random["seeds"], random["observed"]), (256,56))
        self.assertEqual(random["mean_wins"], 43.13671875)

    def test_prior_season_receiving_comparison_on_same_cases(self):
        rows = list(self.records("pick_carryover", category="rec", side="mixed", capacity=6))
        self.assertEqual({(r["eligible"], r["players"], r["games"]) for r in rows}, {(1484,203,97)})
        self.assertEqual({r["method"]:(r["wins"], r["losses"], r["unfilled"]) for r in rows},
                         {"carry-current":(24,18,6), "carry-prior1":(31,11,6)})
        self.assertTrue(all(r["game_low"]<0<r["game_high"] for r in rows))

    def test_signed_components_and_separate_controls(self):
        rows = self.records("pick_margin", category="all")
        n = 0
        for row in rows:
            if row.get("margin_n", 0):
                self.assertAlmostEqual(row["line_minus_actual"],
                    row["threshold_minus_raw"] + row["provider_minus_actual"], places=5)
                n += 1
        self.assertGreater(n, 0)
        confidence = json.loads((REPORTS/"confidence-results.json").read_bytes())["reliability"]
        self.assertEqual(len(list(self.records("pick_confidence"))), len(confidence))

    def test_relocated_weekly_issue_and_unwitnessed_grade_rejected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "2026/w15"
            (folder / "grades").mkdir(parents=True)
            issue = folder / "issue.json"
            issue.write_text("{}")
            (folder / "grades/current.json").write_text("{}")
            key = "releases/section79/forward/2026/w15/issue.json"
            sources = {key: {"sha256": sha256(issue.read_bytes()).hexdigest()}}
            for week, reason in ((14, "publication path"), (15, "witnessed public issue")):
                with self.assertRaisesRegex(ValueError, reason):
                    weekly_confirmation(root, lambda _: {"season":2026, "week":week},
                                        lambda *_: self.fail("Unqualified grade published"), sources)

    def test_registered_confirmation_preserves_distinct_origins(self):
        current = json.loads((REPORTS/"forward-current.json").read_bytes())
        issued = list(self.records("pick_confirmation", week=13))
        self.assertEqual({r["issue_sha256"] for r in issued}, {r["issue_sha256"] for r in current["issues"]})
        self.assertEqual({r["eligible"] for r in issued}, {current["eligible_unique_offers"]})
        self.assertTrue(all(r["status"] == "Week 13 witnessed pregame issue" for r in issued))
        for row in self.records("pick_confirmation", status="Registered for Week 14 onward"):
            self.assertNotIn("wins", row)
            self.assertNotIn("binary_brier", row)
