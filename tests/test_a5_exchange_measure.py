from copy import deepcopy
from gzip import decompress
import json
from pathlib import Path
import unittest

from lab import a5_exchange_measure as x


def fixture():
    old_id = "a" * 64
    grade_id = "b" * 64
    rev = "c" * 40
    offers = [
        dict(
            id=i,
            week=9,
            g="even",
            p=str(i + 1),
            k="rec",
            book="b",
            line=0.5,
            period="player_game",
            origin="w9",
            source="literal",
            team="I",
            opp="J",
        )
        for i in range(2)
    ]
    base = dict(
        original_forecast_sha256=old_id,
        original_forecast_revision=rev,
        original_outcome_sha256=grade_id,
        later_grade_registry_persistence_utc="2026-12-01T10:00:00Z",
        rows=[
            dict(
                id=i,
                offer_identity_sha256=x.identity(o),
                source_class="literal",
                reviewed_statistical_verdict="OVER" if i == 0 else "UNKNOWN",
                reviewed_stat=1 if i == 0 else None,
            )
            for i, o in enumerate(offers)
        ],
    )
    src = {
        k: dict(sha256=str(i) * 64, observed="2026-12-03T12:00:00Z", updated_at=None)
        for i, k in enumerate(("roster-even-4", "scores-w09"), 1)
    }
    lookup = {
        "even": dict(
            status="STATUS_FINAL",
            teams={"I": "4", "J": "9"},
            source="scores-w09",
            kickoff="2026-11-02T13:00:00Z",
        )
    }
    delta = dict(
        original_c_pregrade_sha256=old_id,
        original_c_pregrade_revision=rev,
        original_c_grades_sha256=grade_id,
        frame_rows=2,
        conflict_quarantine=[],
        rows=[
            dict(
                id=1,
                offer_identity_sha256=x.identity(offers[1]),
                source_class="literal",
                previous_statistical_verdict="UNKNOWN",
                previous_statistic=None,
                final_statistical_verdict="UNDER",
                final_statistic=0,
                statistical_dnp=False,
                evidence_row_sha256="c" * 64,
                final_source_observations={
                    name: dict(
                        sha256=src[key]["sha256"], observed_utc=src[key]["observed"], source_updated_utc=None
                    )
                    for name, key in (("final_event", "scores-w09"), ("final_roster", "roster-even-4"))
                },
            )
        ],
    )
    diag = [
        x.canonical_hash([o[k] for k in ("week", "g", "p", "k", "book", "line", "period", "origin")])
        for o in offers
    ]
    delta["complete_edition_sha256"] = x.canonical_hash([[0, diag[0], 1, 1], [1, diag[1], 0, 0]])
    return offers, base, delta, src, lookup


class ImmutableBytes(unittest.TestCase):
    def test_three_comparator_codecs_reconstruct_exact_source_evidence(self):
        offers, old, delta, source, events = fixture()
        values, changes, commit = x.validate(offers, old, delta, source, events)
        self.assertEqual(values, [("OVER", 1), ("UNDER", 0)])
        for name, doc in x.representation(old, delta, values, changes).items():
            codec = x.compressed(x.encoded(doc))
            self.assertEqual(codec, x.compressed(x.encoded(doc)))
            b, p = x.reopen(
                json.loads(decompress(codec)), None if name == "cold_self_contained_history" else old
            )
            self.assertEqual(x.encoded(old), x.encoded(b))
            self.assertEqual(x.encoded(delta), x.encoded(p))
            self.assertEqual(x.validate(offers, b, p, source, events)[2], commit)

    def test_requires_both_case_bindings_retains_duplicate_rejection(self):
        offers, old, d, s, e = fixture()
        for patch in (
            {"id": True},
            {"id": 5},
            {"id": 0},
            {"offer_identity_sha256": "f" * 64},
            {"previous_statistical_verdict": "OVER"},
            {"source_class": "other"},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                v = deepcopy(d)
                v["rows"][0].update(patch)
                x.validate(offers, old, v, s, e)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            x.validate(offers, old, dict(d, rows=d["rows"] * 2), s, e)
        with self.assertRaises(ValueError):
            x.validate([offers[0], dict(offers[1], line=1.5)], old, d, s, e)
        with self.assertRaises(ValueError):
            x.validate(offers, dict(old, rows=old["rows"][:1] * 2), d, s, e)

    def test_disallows_known_withdrawn_or_invalid_updates_and_wrong_numbers(self):
        o, b, d, s, e = fixture()
        with self.assertRaises(ValueError):
            x.validate(o, b, dict(d, rows=[]), s, e)
        for patch in (
            {"final_statistical_verdict": "UNKNOWN", "final_statistic": None},
            {"final_statistical_verdict": "DNP"},
            {"final_statistic": True},
            {"statistical_dnp": True},
            {"final_statistical_verdict": "OVER"},
            {"evidence_row_sha256": "Z" * 64},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                changed = deepcopy(d)
                changed["rows"][0].update(patch)
                x.validate(o, b, changed, s, e)
        changedbase = deepcopy(b)
        changedbase["rows"][1].update(reviewed_statistical_verdict="DNP")
        with self.assertRaises(ValueError):
            x.validate(o, changedbase, d, s, e)

    def test_independent_source_receipts_and_original_issue_required(self):
        o, b, d, s, e = fixture()
        for field, value in (
            ("sha256", "f" * 64),
            ("observed_utc", "2026-12-01T11:01:00Z"),
            ("source_updated_utc", "2026-12-02T10:01:00Z"),
        ):
            f = deepcopy(d)
            f["rows"][0]["final_source_observations"]["final_roster"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "clock changed"):
                x.validate(o, b, f, s, e)
        with self.assertRaises(ValueError):
            x.validate(o, b, dict(d, original_c_pregrade_sha256="f" * 64), s, e)
        wrong = deepcopy(e)
        wrong["even"]["status"] = "STATUS_SCHEDULED"
        with self.assertRaises(ValueError):
            x.validate(o, b, d, s, wrong)

    def test_dense_unknown_state_corruption_and_omitted_witness_fail_closed(self):
        o, b, d, s, e = fixture()
        values, sets, _ = x.validate(o, b, d, s, e)
        views = x.representation(b, d, values, sets)
        arr = views["full_dense_update"]
        for patch in (
            {"label_order": [*reversed(x.LABELS)]},
            {"evidence_changes": []},
            {"evidence_changes": arr["evidence_changes"] * 2},
            {"final_by_ordinal": [[False, 1], [0, 0]]},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                x.reopen(dict(arr, **patch), b)
        addressed = deepcopy(views["full_addressed_update"])
        addressed["rows"][0]["final_statistic"] = 2
        with self.assertRaises(ValueError):
            x.reopen(addressed, b)

    def test_public_report_contains_actual_wire_bytes_not_claimed_native_performance(self):
        d = json.loads(
            (Path(__file__).resolve().parents[1] / "reports/audit5/exchange-measure.json").read_bytes()
        )
        self.assertEqual((d["issued_frame"], d["changed"], d["unchanged"]), (2303, 83, 2220))
        self.assertEqual(
            (d["bytes"]["actual_earlier_crosswalk"]["gzip_bytes"], d["bytes"]["actual_delta"]["gzip_bytes"]),
            (124881, 11025),
        )
        self.assertEqual(d["resident_prior_comparisons"][1]["bytes_avoided"], 3850)
        self.assertEqual(d["canonical_final_grade_sha256"], x.FINAL_SHA)
        self.assertEqual(d["clocks"]["final_roster"], dict(publisher_update_known=0, retrieval_known=83))
        self.assertNotIn("rows", d)
