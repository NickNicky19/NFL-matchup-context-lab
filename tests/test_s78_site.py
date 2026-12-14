"""Source-backed acceptance of the extended history browser and its public boundary."""
import gzip
import hashlib
import json
from pathlib import Path
import unittest

from lab.s78_site import projection

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports/section78"
PACK = ROOT / "site/data/section78"


class ExtendedHistoryPublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads((PACK / "index.json").read_bytes())
        cls.tables = {d["id"]:d for d in cls.index["datasets"]}

    def rows(self, table, **conditions):
        for part in self.tables[table]["partitions"]:
            fixed=part["constant_fields"]
            if any(k in fixed and fixed[k] != v for k,v in conditions.items()):
                continue
            for vec in json.loads((PACK / part["path"]).read_bytes()):
                r={**fixed, **dict(zip(part["value_fields"], vec, strict=True))}
                if all(r.get(k)==v for k,v in conditions.items()):
                    yield r

    def test_source_hashes_are_live_and_case_terms_are_excluded(self):
        for ref in self.index["dataset_sources"]:
            base = ROOT if ref["name"].startswith("releases/") else REPORTS
            self.assertEqual(hashlib.sha256((base / ref["name"]).read_bytes()).hexdigest(),
                             ref["sha256"],ref["name"])
        banned={"line","price","quote","player","offer_id","case_id","gsis","game_id","player_id","book","rank_score"}
        for d in self.tables.values():
            self.assertFalse(banned.intersection(c["key"] for c in d["columns"]),d["id"])
        self.assertEqual(projection({"case_id":"private","book":"private","known":0}),{"known":0})
        with self.assertRaises(ValueError):
            projection({"category":{"line":25}})

    def test_long_windows_require_full_support_and_both_clocks(self):
        for clock in ("calendar","appearance-game"):
            rows=list(self.rows("history_interactions",archive="original_preslate",category="rec",clock=clock))
            pooled=[r for r in rows if not r.get("week")]
            arms={(r["player_window"],r["defense_window"]) for r in pooled}
            self.assertTrue(all((p,d) in arms for p in [*range(4,18),"all"] for d in [*range(4,18),"all"]))
            impossible=next(r for r in pooled if (r["player_window"],r["defense_window"])==(17,17))
            self.assertEqual((impossible["supported"],impossible["scored"]),(0,0))
            self.assertIsNone(impossible.get("binary_brier"))

    def test_panel_reproduces_source_player_and_defense_units(self):
        k=dict(archive="original_preslate",category="rec",clock="appearance-game",player_window=4,defense_window=8)
        actual=next(r for r in self.rows("history_interactions",**k) if not r.get("week"))
        with gzip.open(REPORTS/"grid-panels.ndjson.gz","rt") as f:
            expected=next(r for r in map(json.loads,f) if r["edition"]==k["archive"] and
                          all(r[v]==k[v] for v in k if v!="archive"))
        self.assertEqual((actual["eligible"],actual["scored"],actual["games"]),
                         (expected["eligible"], expected["scored"], expected["scored_games"]))
        for field in ("wins","losses","mae","binary_brier"):
            self.assertEqual(actual[field],expected[field])
        self.assertEqual(actual["n_all"],expected["matched_all"]["n"])

    def test_qualified_zeros_have_no_invented_offer_or_winner(self):
        blocked=list(self.rows("history_contracts"))
        self.assertEqual({r["category"] for r in blocked},{"anytime_td","fpts"})
        self.assertTrue(all(r["eligible_exact_offers"]==0 for r in blocked))
        live=list(self.rows("history_confirmation",objective="Frozen selection list"))
        for name in ("forward","transport"):
            issue=json.loads((REPORTS/(name+"-issue.json")).read_bytes())
            witness=json.loads((REPORTS/(name+"-witness.json")).read_bytes())
            self.assertEqual(hashlib.sha256((REPORTS/(name+"-issue.json")).read_bytes()).hexdigest(),witness["public_sha256"])
            received=[r["ordered_hash"] for r in live if r["cohort"]==issue["id"] and r["week"]==issue["week"]]
            self.assertCountEqual(received,[row["sha256"] for row in issue["lists"]])
        # The same cohort is registered across weeks. Verify each witnessed
        # edition separately, including duplicate orders at small capacities.
        for path in (ROOT/"releases/section78/forward").glob("*/*/grades/current.json"):
            issue=json.loads((path.parent.parent/"issue.json").read_bytes())
            received=[(r["method"],r["side"],r["capacity"],r["ordered_hash"]) for r in live
                      if (r["season"],r["week"],r["cohort"])==(issue["season"],issue["week"],issue["id"])]
            self.assertCountEqual(received,[(r["model"],r["side"],r["capacity"],r["sha256"]) for r in issue["lists"]])

    def test_prospective_grid_requires_witness_and_original_grade_bindings(self):
        from copy import deepcopy
        from lab.s78_site_rows import upcoming_grid
        files = {name:json.loads((REPORTS/name).read_bytes()) for name in
                 ("forward-grid-issue.json","forward-grid-grade.json","forward-grid-witness.json")}
        attempted=deepcopy(files)
        attempted["forward-grid-grade.json"]["grade_input_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"grade differs"):
            upcoming_grid(attempted.__getitem__,lambda *args:None)
        attempted=deepcopy(files)
        attempted["forward-grid-witness.json"]["observed_at"]=files["forward-grid-issue.json"]["cohort_first_kickoff"]
        with self.assertRaisesRegex(ValueError,"pregame witness"):
            upcoming_grid(attempted.__getitem__,lambda *args:None)
        issue=files["forward-grid-issue.json"]
        rows=list(self.rows("history_future_grid",category="ALL"))
        self.assertEqual(len(rows),issue["designs"])
        self.assertEqual(sum(r["supported"]>0 for r in rows),issue["common_expected_workload_designs"])
        self.assertTrue(all(r["eligible"]==issue["case_count"] for r in rows))
