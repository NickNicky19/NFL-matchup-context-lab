"""Read public aggregate bytes independently of the Addendum A implementation."""
import hashlib
import json
import unittest
from lab.s81a_site import ROOT, publishable


class MarketViews(unittest.TestCase):
    pack = ROOT / "site/data/section81a"

    def rows(self, table, **constraints):
        index = json.loads((self.pack / "index.json").read_bytes())
        dataset, = [r for r in index["datasets"] if r["id"] == table]
        for part in dataset["partitions"]:
            raw = (self.pack / part["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            for values in json.loads(raw):
                row = part["constant_fields"] | dict(zip(part["value_fields"], values, strict=True))
                if all(row.get(k) == v for k, v in constraints.items()):
                    yield row

    def test_direct_evidence_and_private_boundary(self):
        refs = json.loads((self.pack / "index.json").read_bytes())["dataset_sources"]
        for ref in refs:
            directory = ref["download_url"].split("/main/", 1)[1]
            self.assertTrue(directory.startswith(("reports/section81a/", "reports/ranking-supplement/",
                                                   "releases/section81a/venue-coverage/")))
            source = ROOT / directory
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), ref["sha256"])
        self.assertEqual(publishable({"name":"private", "line":1.5, "price":-120, "game_id":"private",
                                      "offer_id":"private", "known":0}), {"known":0})
        with self.assertRaisesRegex(ValueError, "regular-season"):
            publishable({"week":0})
        with self.assertRaisesRegex(ValueError, "Non-scalar"):
            publishable({"source":{"private":"record"}})

    def test_recovered_quotes_and_settlements_have_separate_units(self):
        rows = list(self.rows("additional_lines", source_scope="Later official editorial reads"))
        self.assertEqual(sum(row["source_records"] for row in rows), 5)
        self.assertEqual([sum(row[k] for row in rows) for k in ("statistical_more", "statistical_less", "statistical_tie",
                                                               "witnessed_terms", "venue_settled")], [3,2,0,0,0])
        self.assertEqual({row["target"] for row in rows}, {"Longest Reception", "Fantasy Score"})

    def test_recovered_cases_are_distinct_from_source_versions(self):
        source, = self.rows("additional_licensed", category="all")
        self.assertEqual((source["source_records"], source["observations"], source["same_instant_pairs"]),
                         (20202, 20876, 1140))
        self.assertEqual((source["athletes"], source["games"], source["venue_settled"]), (227, 32, 0))
        scored, = self.rows("additional_recovered_effects", objective="binary Over Brier")
        self.assertEqual((scored["matched"], scored["weeks"]), (173, 2))
        self.assertAlmostEqual(scored["delta"], -0.0185080028307271)
        self.assertLess(scored["game_high"], 0)
        self.assertLess(scored["week_high"], 0)
        future, = self.rows("additional_personal_history", source_scope="Separately observed upcoming publisher term")
        self.assertEqual(future["issued"], 0)
        self.assertEqual(future["prospective_issues_created"], 0)

    def test_sensitivity_has_separate_identity_and_original_reversals(self):
        prior = list(self.rows("additional_coherence", edition="Original recovered-line law"))
        amended = list(self.rows("additional_coherence", edition="Post-score integer-line sensitivity"))
        self.assertEqual(sum(r["reversals"] for r in prior if r.get("reversals") is not None), 2)
        self.assertEqual(sum(r["reversals"] for r in amended if r.get("reversals") is not None), 0)
        self.assertGreater(len(amended), 0)
        args = dict(stage="Probability sensitivity", frame="weekly-standard", category="all", method="player-shrink8")
        rows = list(self.rows("additional_amendment", **args))
        self.assertEqual({r["edition"] for r in rows}, {"Original frozen law", "Post-score integer-line sensitivity"})
        self.assertEqual(len({r["brier_binary"] for r in rows}), 1)

    def test_current_board_venue_labels(self):
        current = json.loads((ROOT / "reports/section81a/capture-current.json").read_bytes())
        records = list(self.rows("additional_capture", generated_at=current["board_generated_at"]))
        counts = {r["venue"]: r["source_records"] for r in records if r.get("source_records") is not None}
        self.assertEqual(counts, current["board_terms"])
        venue, = [r for r in records if "qualified_venue_terms" in r and r["venue"] == "PrizePicks"]
        self.assertEqual(venue["eligible"], current["observed_statistical_offers"])
        self.assertEqual(venue["qualified_venue_terms"], current["qualified_prizepicks_offers"])

    def test_partial_grades_and_offense_baseline(self):
        for row in self.rows("additional_products"):
            self.assertEqual(row["eligible"], sum(row[field] for field in ("known", "incomplete", "missing", "undefined")))
        for row in self.rows("additional_style"):
            self.assertAlmostEqual(row["observed_departure"], row["observed"] - row["offense_expected"])
            self.assertAlmostEqual(row["forecast_departure"], row["analog_expected"] - row["offense_expected"])
        for row in self.rows("additional_scoring"):
            self.assertEqual(row["complete"] + row["partial"], row["player_games"])
            self.assertEqual(row["settled"], 0)
