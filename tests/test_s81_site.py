"""Check that the independent-facing aggregate views preserve their source populations."""
from hashlib import sha256
import io
import json
import unittest
from unittest.mock import patch

from lab.s81_site import ROOT, projection, packed_rows
from lab.sources import read_url


class IncrementalPublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = ROOT / "site/data/section81"
        cls.index = json.loads((cls.pack / "index.json").read_bytes())
        cls.datasets = {r["id"]: r for r in cls.index["datasets"]}

    def rows(self, dataset, **fields):
        for part in self.datasets[dataset]["partitions"]:
            fixed = part["constant_fields"]
            if any(k in fixed and fixed[k] != v for k, v in fields.items()):
                continue
            raw = (self.pack / part["path"]).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), part["sha256"])
            for values in json.loads(raw):
                row = fixed | dict(zip(part["value_fields"], values, strict=True))
                if all(row.get(k) == v for k, v in fields.items()):
                    yield row

    def test_bound_source_and_private_field_removal(self):
        for source in self.index["dataset_sources"]:
            path = "section80" if source["name"] == "mechanism-results.json" else "section81"
            data = (ROOT / "reports" / path / source["name"]).read_bytes()
            self.assertEqual(sha256(data).hexdigest(), source["sha256"])
        self.assertEqual(projection({"offer_id":"private", "line":42.5, "wins":0}), {"wins":0})
        with self.assertRaisesRegex(ValueError, "regular-season"):
            projection({"weeks":[{"private":True}]})
        with self.assertRaisesRegex(ValueError, "Non-scalar"):
            projection({"source":{"case_id":"private"}})
        with self.assertRaises(ValueError):
            list(packed_rows({"columns":["category", "wins"], "rows":[["rec"]]}))

    def test_decision_units_preserved(self):
        scope = dict(method="C-0_cal", category="all", policy="common-supported")
        for frame, count in [("broad", 1414), ("strict", 30)]:
            row, = self.rows("incremental_probability", **scope, frame=frame)
            self.assertEqual(count, row["graded"])
            self.assertAlmostEqual(2 * row["brier"], row["multiclass_sum_brier"])
        for ds, wins in [("incremental_policy", 17), ("incremental_ranking", 18)]:
            row, = self.rows(ds, **scope, frame="broad", side="under", capacity=6)
            self.assertEqual((wins, 24), (row["wins"], row["requested"]))
        original, = self.rows("incremental_original", side="under", capacity=12, period="W9–12")
        self.assertEqual((37, 9, 2), (original["wins"], original["losses"], original["dnp"]))

    def test_auth_scope_for_existing_ranking_reader(self):
        hosts = ["https://api.github.com/", "http://api.github.com/", "https://github.com/",
                 "https://api.github.com.example/", "https://raw.githubusercontent.com/"]
        for idx, url in enumerate(hosts):
            with (self.subTest(url=url), patch.dict("os.environ", {"GITHUB_TOKEN":"unit-test"}),
                  patch("lab.sources.urlopen", return_value=io.BytesIO(b"ok")) as fetch):
                self.assertEqual(b"ok", read_url(url))
                request = fetch.call_args.args[0]
                self.assertEqual(idx == 0, "Authorization" in request.unredirected_hdrs)
                self.assertNotIn("Authorization", request.headers)
