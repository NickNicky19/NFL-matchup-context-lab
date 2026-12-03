"""Public references, protected projections, chronological constraints and independent readback."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab import shared_evidence as share


class SharedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(share.REGISTRY.read_bytes())
        cls.receipt = json.loads(share.REPORT.read_bytes())

    def test_bound_public_products(self):
        with share.pinned_data(self.registry) as roots:
            out = share.verify(self.registry, roots, expected=self.receipt)
        self.assertEqual(out["public_partitions"], 192)
        self.assertEqual(len(out["products"]), 16)
        self.assertEqual(sum(v["rows"] for v in out["products"].values()), 85543)
        self.assertEqual(out["products"]["expected-coherent-player-opportunities"]["rows"], 1314)
        self.assertEqual(out["products"]["defensive-rank-support"]["revision"], self.registry["supplement_revision"])

    def test_unqualified_newer_revision_and_outside_root_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "source.json").write_text('["later revision"]')
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                share.read_locked(root, "source.json", "0" * 64)
            with self.assertRaisesRegex(ValueError, "outside"):
                share.read_locked(root, "../source.json", "0" * 64)

    def test_projection_excludes_source_fields_and_keeps_missing(self):
        spec = next(r for r in self.registry["products"] if r["id"] == "expected-player-period-products")
        case = {k: 0 for k in spec["schema"]["required"]}
        case.pop("p0")
        case.update(source_body="outside schema", price="outside schema")
        out = share.projection(case, spec)
        self.assertNotIn("price", out)
        self.assertNotIn("source_body", out)
        self.assertIsNone(out["p0"])
        del case["event"]
        with self.assertRaisesRegex(ValueError, "Missing source fields"):
            share.projection(case, spec)

    def test_role_and_duplicate_identity_rejected(self):
        base = dict(week=1, event="e1", player_id="p1", nflverse_game="2026_1_A_B", gsis="g1", team="A",
                    opponent="B", position="RB", participation_state="Offensive snaps")
        self.assertEqual(len(share.bridge_rows([base, dict(base)])), 1)
        with self.assertRaisesRegex(ValueError, "Disagreement"):
            share.bridge_rows([base, dict(base, position="TE")])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            share.index([base, dict(base)], ("week", "event", "player_id"))
        with self.assertRaisesRegex(ValueError, "Unbound"):
            share.identity(dict(base, player_id=None), ("player_id",))

    def test_cannot_treat_current_workload_and_late_forecasts_as_pregame(self):
        with self.assertRaisesRegex(ValueError, "Target-week"):
            share.record_invariants("prior-workload", dict(week=7, last_feature_week=7))
        late = dict(cutoff="2026-12-04T00:00Z", issuance="2026-12-04T02:00Z", kickoff="2026-12-04T01:15Z")
        with self.assertRaisesRegex(ValueError, "pregame"):
            share.record_invariants("expected-team-play-distributions", late)
        with self.assertRaisesRegex(ValueError, "Unqualified clock"):
            share.utc("2026-12-04T00:00:00")

    def test_unavailable_is_distinct_from_zero(self):
        with self.assertRaisesRegex(ValueError, "DNP or unknown"):
            share.record_invariants("corrected-grade-bindings", dict(grade_state="dnp", revised_grade=0))
        with self.assertRaisesRegex(ValueError, "verified-zero"):
            share.record_invariants("corrected-grade-bindings", dict(grade_state="verified", revised_grade=0,
                                                                     is_verified_statistical_zero=True, source_conflict=True))
        with self.assertRaisesRegex(ValueError, "withholding"):
            share.record_invariants("position-group-credits", dict(actual_total=0, withheld_reasons=["unassigned"]))
        share.record_invariants("position-group-credits", dict(actual_total=0, withheld_reasons=[]))

    def test_account_for_remaining_players_and_unrounded_team_budget(self):
        r = dict(season=2026, event="game", team="A", model="m", category="pass_att", team_budget=20,
                 player_id="p", share=.7, point=14)
        residual = dict(r, player_id="other", share=.3, point=6)
        share.verify_allocations([r, residual])
        with self.assertRaisesRegex(ValueError, "remaining-player"):
            share.verify_allocations([r])
        with self.assertRaisesRegex(ValueError, "conserve"):
            share.verify_allocations([r, dict(residual, point=5)])
        with self.assertRaisesRegex(ValueError, "normalize"):
            share.verify_allocations([r, dict(residual, share=.2)])

    def test_recipient_tool_detects_byte_mutation_and_separates_authorship(self):
        with TemporaryDirectory() as tmp, share.pinned_data(self.registry) as roots:
            directory = Path(tmp)
            name = "team-efficiency"
            share.verify(self.registry, roots, selected=[name], out=directory, expected=self.receipt)
            source = directory / (name + ".ndjson")
            observe = share.readback(source, name, "B", self.registry, self.receipt)
            self.assertEqual(observe["rows"], 64)
            self.assertIsNone(observe["production_admission"])
            self.assertIn("independent", observe["recipient_authorship"])
            rows = source.read_bytes().splitlines(keepends=True)
            source.write_bytes(b"".join(rows[::-1]))
            with self.assertRaisesRegex(ValueError, "order"):
                share.readback(source, name, "B", self.registry, self.receipt)
            source.write_bytes(b"".join(rows[:-1]))
            with self.assertRaisesRegex(ValueError, "differs"):
                share.readback(source, name, "B", self.registry, self.receipt)
            with self.assertRaisesRegex(ValueError, "unauthorized"):
                share.verify(self.registry, roots, selected=["corrected-grade-bindings"])


if __name__ == "__main__":
    unittest.main()
