"""Publication checks on source-backed, grouped Section 77 records."""

from hashlib import sha256
import json
from pathlib import Path
import unittest

from lab.s77_site import selected
from lab.s77_site_rows import window_attributes

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "site/data/section77"


def rows(ds):
    for part in ds["partitions"]:
        data = (PACK / part["path"]).read_bytes()
        assert sha256(data).hexdigest() == part["sha256"]
        for record in json.loads(data):
            keys = part["value_fields"]
            assert len(record) == len(keys)
            assert set(keys).isdisjoint(part["constant_fields"])
            yield {**part["constant_fields"], **dict(zip(keys, record))}


class HistoryWindowPublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads((PACK / "index.json").read_bytes())
        cls.datasets = {ds["id"]: ds for ds in cls.index["datasets"]}

    def test_source_hashes_bind_actual_public_aggregate(self):
        for s in self.index["dataset_sources"]:
            raw = (ROOT / "reports/section77" / s["name"]).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), s["sha256"], s["name"])

    def test_no_raw_quote_or_case_id_in_public_schema(self):
        private = {
            "book",
            "price",
            "line",
            "odds",
            "exact_offer",
            "offer_id",
            "case_id",
            "quote",
            "odds_id",
            "source_locator",
            "rank_score",
            "event",
            "player_id",
        }
        for ds in self.datasets.values():
            self.assertEqual(ds["encoding"], "field-arrays-v1")
            self.assertFalse(private & {c["key"] for c in ds["columns"]})
            self.assertEqual(ds["rows"], sum(p["rows"] for p in ds["partitions"]))
        self.assertEqual(
            selected({"eligible": 0, "price": -116}, "eligible"), {"eligible": 0}
        )
        with self.assertRaises(ValueError):
            selected({"eligible": ["private key"]}, "eligible")

    def test_observation_units_and_pooled_week(self):
        self.assertEqual(
            window_attributes("decay3")["recency"], "3-observation half-life"
        )
        self.assertEqual(window_attributes("own4_def12")["player_window"], 4)
        self.assertEqual(window_attributes("own4_def12", team=True)["team_window"], 4)
        self.assertEqual(window_attributes("cal4")["calendar_window"], 4)
        candidates = [
            r
            for r in rows(self.datasets["window_expanded"])
            if r.get("matched_panel")
            and r["season"] == 2025
            and r.get("week") == 13
            and (r["category"], r["period"], r["metric"], r["comparison"])
            == ("qb_pass", "H1", "MAE", "weekly available-window common intersection")
        ]
        self.assertEqual({r["calendar_window"] for r in candidates}, set(range(3, 13)))
        self.assertEqual(
            len(
                {
                    (r["matched_panel"], r["matched"], r["games"], r["reference_value"])
                    for r in candidates
                }
            ),
            1,
        )
        self.assertGreater(candidates[0]["matched"], 0)

    def test_eight_expanded_primary_intervals_match_both_seasons(self):
        source = json.loads(
            (ROOT / "reports/section77/expanded-primary.json").read_bytes()
        )["rows"]
        actual = {
            (x["season"], x["category"], x["model"]): x
            for x in rows(self.datasets["window_leaders"])
            if x["source_report"] == "expanded-primary.json"
        }
        self.assertEqual(len(actual), len(source))
        for original in source:
            r = actual[original["season"], original["target"], original["model"]]
            self.assertEqual([r["ci_low"], r["ci_high"]], original["game_interval"])
            self.assertEqual(
                [r["week_ci_low"], r["week_ci_high"]], original["week_interval"]
            )
            self.assertEqual(r["matched"], original["matched"])
            self.assertIs(r["admitted"], False)

    def test_source_and_reconstructed_lists_remain_separate(self):
        ds = self.datasets["window_ranked"]
        final = {
            x["model"]: x
            for x in rows(ds)
            if x["source_report"] == "originals-website.json"
            and x.get("window") == "W9-12"
            and x["side"] == "under"
            and x["capacity"] == 12
            and x["view"] in {"section77_statistical_outcomes", "C_final"}
            and x.get("week") is None
        }
        self.assertEqual(
            (final["original_preslate"]["wins"], final["original_preslate"]["losses"]),
            (37, 9),
        )
        self.assertEqual(
            (
                final["later_week_archive"]["wins"],
                final["later_week_archive"]["losses"],
            ),
            (32, 16),
        )
        self.assertNotEqual(
            final["C_pregrade_website"]["origin"], final["original_preslate"]["origin"]
        )
        self.assertTrue(all(x["venue_settled"] == 0 for x in final.values()))
