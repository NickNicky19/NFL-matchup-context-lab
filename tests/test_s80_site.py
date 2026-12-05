"""Independent readback of published Section 80 aggregate tables and denominators."""
from hashlib import sha256
import json
import unittest

from lab.s80_site import ROOT, project

PACK = ROOT / "site/data/section80"
REPORTS = ROOT / "reports/section80"


class BalancedPublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads((PACK/"index.json").read_bytes())
        cls.datasets = {t["id"]:t for t in cls.index["datasets"]}

    def rows(self, table, **filters):
        for part in self.datasets[table]["partitions"]:
            constants = part["constant_fields"]
            if any(k in constants and constants[k]!=v for k,v in filters.items()):
                continue
            body = (PACK/part["path"]).read_bytes()
            self.assertEqual(sha256(body).hexdigest(),part["sha256"])
            for values in json.loads(body):
                row = {**constants,**dict(zip(part["value_fields"],values,strict=True))}
                if all(row.get(key)==v for key,v in filters.items()):
                    yield row

    def test_public_sources_and_private_field_boundary(self):
        for ref in self.index["dataset_sources"]:
            self.assertEqual(sha256((REPORTS/ref["name"]).read_bytes()).hexdigest(), ref["sha256"])
        private = {"athlete_id","name","player_id","offer_id","line","price","quote","book","raw_point","game_id","case_id"}
        for ds in self.datasets.values():
            self.assertFalse(private.intersection(c["key"] for c in ds["columns"]))
        self.assertEqual(project({"line":1.5,"offer_id":"private","wins":0}),{"wins":0})
        with self.assertRaisesRegex(ValueError,"Unexpected week list"):
            project({"weeks":["private"]})

    def test_four_original_primary_pairs_each_mask_and_denominator(self):
        frames = {"Qualified side terms":"","Statistical sensitivity":"policy-statistical/"}
        for frame, prefix in frames.items():
            doc = json.loads((REPORTS/(prefix+"policy-primary.json")).read_bytes())
            for pair in doc["primary"]:
                common = dict(comparison=pair["comparison"],side=pair["side"],mask=frame,capacity=6)
                primary, = self.rows("balanced_primary",**common)
                self.assertEqual(primary["delta"],pair["paired"]["delta"])
                self.assertEqual((primary["week_low"],primary["week_high"]),tuple(pair["intervals"]["week"]["4"]))
                for arm, expected in pair["arms"].items():
                    row, = self.rows("balanced_policy",**common,arm=arm,scope="complete-policy",period="W5–12",category="all")
                    for k in ("wins","losses","unknown","dnp","push","unfilled","filled","requested","games"):
                        self.assertEqual(row[k],expected[k])
                    self.assertEqual(row["requested"],48)
                    self.assertEqual(row["wins"]+row["losses"]+row["unknown"]+row["dnp"]+row["push"]+row["unfilled"],48)

    def test_grade_coverage_and_unsupported_contracts_stay_separate(self):
        rows = list(self.rows("balanced_history",mask="retained-threshold",window=17,category="all",capacity=6))
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["target_weeks"],"None")
            self.assertEqual(row["requested"],0)
            self.assertIsNone(row.get("correct_per_slot"))
        for cat in ("fpts","anytime_td"):
            r, = self.rows("balanced_policy",category=cat,comparison="raw-provider",scope="complete-policy",
                           side="over",mask="Qualified side terms",period="W5–12",capacity=6,arm="website")
            self.assertEqual(r["support_status"],"Exact statistical contract unqualified")
            self.assertEqual(r["supported"],0)

    def test_contraction_and_prospective_checks_have_different_denominators(self):
        d = json.loads((REPORTS/"probability-results.json").read_bytes())
        self.assertEqual(d["distinct_nonempty_orders_checked"],419)
        for row in self.rows("balanced_tickets",mask="common",category="all"):
            self.assertLessEqual(row["all_hit"],row["fully_decided"])
        current = json.loads((REPORTS/"forward-confirmation.json").read_bytes())
        pairs = {(r["method"],r["side"]):r for r in self.rows("balanced_forward") if r.get("side")}
        self.assertEqual(len(pairs),4)
        for point in current["primary"]:
            row = pairs[point["pair"],point["side"]]
            self.assertEqual((row["requested_slots"],row["weeks"]),(point["requested_slots"],point["weeks"]))
