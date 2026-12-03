import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from lab import outcome_feed, support_adjustment as policy, support_adjustment_grades as grading
from lab import support_adjustment_issue as issue, support_adjustment_study as study
from lab.evaluate import instant
from lab.factor_support import estimate


def peers(values, games=None):
    return [
        dict(player_id=str(i), week=i + 1, nflverse_game=g, actual=y, other_average=10)
        for i, (y, g) in enumerate(
            zip(values, games or ["g" + str(j) for j in range(len(values))], strict=True)
        )
    ]


class SupportAdjustmentTest(unittest.TestCase):
    def test_support_distinguishes_trace_unknown_zero_and_neutral(self):
        unknown = policy.gate(1, None)
        self.assertEqual(policy.decision("pass_att", 1, unknown), (0, "neutral_support_unknown"))
        self.assertEqual(policy.decision("pass_att", 1, policy.gate(1, []))[1], "unsupported_neutral")
        self.assertEqual(
            policy.decision("pass_att", 1, policy.gate(1, peers([10, 10, 10])))[1],
            "evidence_supported_neutral",
        )
        self.assertEqual(
            policy.decision("pass_att", 0.9, unknown), (None, "abstained_missing_original_support")
        )
        self.assertEqual(policy.decision("rec_yd", 1.1, unknown)[0], 0)

    def test_game_deletion_checks_observed_sign_including_zero(self):
        stable = peers([20, 20, 20])
        f = estimate(stable)[0]
        g = policy.gate(f, stable)
        self.assertTrue(g["usable"])
        self.assertEqual(g["loo_min"], 1.2)
        self.assertEqual(policy.decision("rec_yd", f, g)[0], 0)
        self.assertEqual(policy.decision("pass_cmp", f, g)[0], 0.5)
        unstable = peers([0, 10, 32])
        f = estimate(unstable)[0]
        g = policy.gate(f, unstable)
        self.assertFalse(g["usable"])
        self.assertLess(g["loo_min"], 1)
        self.assertGreater(g["loo_max"], 1)
        for values in ([12, 10, 10], [10, 10, 5]):
            rows = peers(values)
            self.assertEqual(policy.gate(estimate(rows)[0], rows)["state"], "sign_not_stable_after_one_game")

    def test_fixed_membership_distinct_games_and_duplicate_rejection(self):
        a = peers([5, 5, 5], ["1", "1", "2"])
        f = estimate(a)[0]
        self.assertEqual(policy.gate(f, a)["state"], "fewer_than_three_distinct_games")
        self.assertEqual(policy.gate(f, [*a[:2], dict(a[2], nflverse_game=None)])["usable"], None)
        with self.assertRaisesRegex(ValueError, "Repeated peer"):
            policy.gate(f, [a[0], a[0], a[1]])
        with self.assertRaisesRegex(ValueError, "disagrees"):
            policy.gate(0.75, a)
        self.assertEqual(policy.gate(f, a), policy.gate(f, list(reversed(a))))

    def test_identification_bounds_and_statistical_ties(self):
        rows = [
            dict(
                week=6,
                event="1",
                player_id="p",
                actual=3,
                none=2,
                half=2.5,
                full=3,
                candidate=None,
                grade="native",
                line=3,
            ),
            dict(
                week=6,
                event="2",
                player_id="q",
                actual=0,
                none=1,
                half=0.8,
                full=0.6,
                candidate=1,
                grade="known",
                line=0.5,
            ),
        ]
        b = study.bounds(rows)
        self.assertEqual((b["lower"], b["upper"], b["unknown_decisions"]), (0.75, 1, 1))
        self.assertEqual(policy.metrics(rows, policy.ARMS)["matched"], 1)
        self.assertEqual(
            policy.metrics(rows, ("none", "half", "full"))["scores"]["none"]["statistical_directions"],
            {"under_push": 1, "over_loss": 1},
        )

    def test_authenticated_zero_correction_partial_cancellation_and_late(self):
        ko = "2026-12-04T01:15:00Z"
        observed = instant("2026-12-03T21:37:34Z")
        packet = dict(issued_at="2026-12-03T21:32:26Z", candidate_case_sha256="c" * 64)
        cases = [
            dict(
                event="1",
                week=13,
                player_id="p",
                category="rec",
                base_source="provider_projection",
                none=1.1,
                half=1.2,
                full=1.3,
                candidate=1.1,
                kickoff=ko,
            )
        ]

        def batch(i, stats=None, *, kickoff=ko, state="post"):
            receipt = dict(file_revision=str(i) * 40, sha256=str(i) * 64, state="FILE_PRESENT")
            return outcome_feed.Week(
                receipt,
                {"1": dict(kickoff=kickoff, state=state, completed=state == "post")},
                {("1", "p"): stats} if stats is not None else {},
            )

        first = batch(1, dict(gp=1, off_snp=12, rec=0))
        correction = batch(2, dict(gp=1, off_snp=12, rec=2))
        out, r = grading.grade(cases, packet, observed, [first])
        self.assertEqual((out["known"], r[0]["actual"], r[0]["grade"]), (1, 0, "known"))
        out, r = grading.grade(cases, packet, observed, [first, correction, batch(3, dict(gp=1, off_snp=10))])
        self.assertEqual(
            (r[0]["actual"], r[0]["retained"], r[0]["value_source_revision"]), (2, True, "2" * 40)
        )
        for later in (batch(3, state="cancelled"), batch(3, kickoff="2026-12-05T01:15:00Z")):
            out, r = grading.grade(cases, packet, observed, [first, later])
            self.assertEqual((out["known"], out["observed_finals"]), (0, 0))
        out, _ = grading.grade(cases, packet, instant(ko), [first])
        self.assertEqual((out["late"], out["prospective"], out["known"]), (1, 0, 0))

    def test_source_cache_rejects_corruption_and_never_fetches_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.json"
            path.write_bytes(b"[]")
            hashed = hashlib.sha256(b"[]").hexdigest()
            spec = dict(path="source.json", bytes=2, sha256=hashed)

            def unexpected(_):
                raise AssertionError("Unnecessary network access")

            self.assertEqual(grading.read_blob(path.parent, spec, unexpected), [])
            path.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "differs"):
                grading.read_blob(path.parent, spec, unexpected)

    def test_complete_witness_and_independently_reproduced_public_counts(self):
        seal, when = grading.frozen(issue.src.ROOT)
        self.assertEqual(
            (seal["eligible"], len(seal["by_event"]), len(seal["case_commitments"])), (1498, 14, 1498)
        )
        self.assertLess(when, min(instant(r["kickoff"]) for r in seal["by_event"].values()))
        self.assertEqual(sum(r["adjusted_half"] for r in seal["by_category_and_base"]), 452)
        self.assertEqual(sum(r["points_changed"] for r in seal["by_category_and_base"]), 439)
        proof = json.loads((issue.src.ROOT / policy.WITNESS).read_bytes())
        revised = copy.deepcopy(proof)
        revised["case_sha256"] = "0" * 64
        first = issue.selection_git.verified_history(issue.src.ROOT, policy.ORIGIN)
        with self.assertRaisesRegex(ValueError, "not bound"):
            issue.verify_witness(issue.src.ROOT, revised, seal, first)
        revised = copy.deepcopy(proof)
        revised["observed"]["available_at"] = "2026-12-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "chronology"):
            issue.verify_witness(issue.src.ROOT, revised, seal, first)


if __name__ == "__main__":
    unittest.main()
