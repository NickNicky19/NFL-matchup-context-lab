"""Independent rejection tests for immutable archive, origin, probability and workflow evidence."""

from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest import TestCase
import zipfile

from lab import play_grade_integrity as grades
from lab import weekly_issuance_evidence as weekly
from reports.audit4 import qa_carry_forward as carry
from reports.audit4 import qa_expanded_origin as expanded
from reports.audit4 import qa_support_origin as support


def fixture(raw):
    team = dict(
        event="E",
        team="A",
        opponent="B",
        category="pass_att",
        point=30,
        nflverse_game="G",
        kickoff="2026-12-04T01:15Z",
    )
    qb = dict(
        event="E", team="A", opponent="B", player_id="P", player="P", position="QB", forecasts=raw
    )
    return (
        dict(version="original", team_forecasts=[team], player_forecasts=[qb]),
        dict(version="chart", team_forecasts=[]),
        dict(version="allocation", groups=[]),
    )


class IndependentAuditEvidence(TestCase):
    def test_zip_member_scope(self):
        self.assertEqual(carry.safe_names(["audit/source.json"]), {"audit/source.json"})
        for names in (
            ["x", "x"],
            ["./x"],
            ["../x"],
            ["a/../b"],
            ["/x"],
            ["a\\b"],
            ["."],
            [""],
            ["a\x00b"],
        ):
            with self.subTest(names=names), self.assertRaises(ValueError):
                carry.safe_names(names)

    def test_require_unchanged_history_between_matching_blobs(self):
        original = {"immutable/origin": "a", "registration": "b"}
        carry.require_continuity(original, dict(original), "new")
        for after, touched in (
            ({"immutable/origin": "c", "registration": "b"}, []),
            (dict(original), {"immutable/origin"}),
            ({"registration": "b"}, []),
        ):
            with self.subTest(after=after, touched=touched), self.assertRaises(ValueError):
                carry.require_continuity(original, after, touched)

    def test_exact_requirement_rows(self):
        rows = [
            {"id": f"prior-{i}", "status": "PARTIAL", "attribution": "previous reviewer"}
            for i in range(233)
        ]
        self.assertEqual(
            carry.check_matrix({"requirements": rows}, [*rows, {"id": "new", "status": "PASS"}])[
                "unchanged"
            ],
            233,
        )
        modified = deepcopy(rows)
        modified[0]["attribution"] = "new reviewer"
        for result in (rows[:-1], rows + [rows[0]], modified):
            with self.assertRaises(ValueError):
                carry.check_matrix({"requirements": rows}, result)

    def test_new_frozen_case_membership_resists_changes(self):
        r = dict(
            event="A",
            player_id="P",
            category="pass_att",
            candidate_alpha=0.5,
            reason="supported",
            kickoff="2026-12-04T01:15Z",
            candidate=32,
        )
        freeze = dict(
            eligible=1,
            case_commitments=[
                ["A", "P", "pass_att", 0.5, "supported", support.sha(support.compact(r))]
            ],
            candidate_case_sha256=support.sha(support.compact([r])),
            by_event={
                "A": {
                    "eligible": 1,
                    "kickoff": r["kickoff"],
                    "case_sha256": support.sha(support.compact([r])),
                }
            },
        )
        support.membership_proof([r], freeze)
        for changes in (
            {"candidate": 33},
            {"player_id": "other"},
            {"kickoff": "2026-12-06T01:15Z"},
            {"candidate_alpha": 0},
            {"event": "B"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                support.membership_proof([r | changes], freeze)
        with self.assertRaises(ValueError):
            support.membership_proof([r, r], freeze)

    def test_distribution_mean_and_probability_range(self):
        self.assertEqual(expanded.check_law({"point": 1.25, "p": [0, 0.75, 0.25]}), 1)
        for f in (
            {"p": [-0.1, 0.7, 0.4], "point": 1.5},
            {"p": [0.2, 0.8], "point": 1.0},
            {"law": [[1, 0.5], [1, 0.5]], "point": 1},
            {"p": [0, float("inf")], "point": 0},
        ):
            with self.assertRaises(ValueError):
                expanded.check_law(f)

    def test_genuine_signed_probabilities_must_be_rejected_in_grade_ingestion(self):
        self.assertEqual(len(grades.targets(*fixture({"halves_100_joint": [0, 0.6, 0.4]}))), 4)
        for v in ([-0.1, 0.6, 0.5], [0.2, 1.1, -0.3], [0, True, 0], [float("nan"), 0.75, 0.25]):
            with self.subTest(v=v), self.assertRaises(ValueError):
                grades.targets(*fixture({"halves_100_joint": v}))
        for v in (-0.2, 1.2, True, float("nan")):
            with self.assertRaises(ValueError):
                grades.targets(*fixture({"h1_ge100": v}))

    def test_push_or_unrelated_writer_fails_even_when_named_artifact_matches(self):
        ref = dict(
            name=weekly.name(2026, 14),
            expired=False,
            digest="sha256:" + "a" * 64,
            workflow_run={"id": 999},
            id=7,
            size_in_bytes=9,
        )
        owner = dict(
            id=999,
            repository={"full_name": weekly.REPO},
            head_branch="main",
            path=".github/workflows/research.yml",
            event="schedule",
            html_url=f"https://github.com/{weekly.REPO}/actions/runs/999",
            head_sha="a" * 40,
        )
        for mutation in (
            {"event": "push"},
            {"head_branch": "alternate"},
            {"repository": {"full_name": "example/other"}},
            {"path": ".github/workflows/verify-refresh.yml"},
            {"id": 998},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                weekly.witness_archive(
                    Path("."),
                    ref,
                    2026,
                    14,
                    fetch=lambda _: owner | mutation,
                    read=lambda _: self.fail("Wrong run must be rejected before archive download"),
                )

    def test_artifact_digest_size_members_and_expiry_fail_closed(self):
        body = BytesIO()
        with zipfile.ZipFile(body, "w") as z:
            z.writestr("manifest.json", "{}")
        b = body.getvalue()
        ref = dict(
            name=weekly.name(2026, 14),
            expired=False,
            digest="sha256:" + weekly.digest(b),
            workflow_run={"id": 999},
            id=7,
            size_in_bytes=len(b),
        )
        owner = dict(
            id=999,
            repository={"full_name": weekly.REPO},
            head_branch="main",
            path=".github/workflows/research.yml",
            event="schedule",
            html_url=f"https://github.com/{weekly.REPO}/actions/runs/999",
            head_sha="a" * 40,
        )
        for replaced in (
            {"expired": True},
            {"size_in_bytes": len(b) + 1},
            {"digest": "sha256:" + "d" * 64},
            {},
        ):
            with self.subTest(replaced=replaced), self.assertRaises(ValueError):
                weekly.witness_archive(
                    Path("."), ref | replaced, 2026, 14, fetch=lambda _: owner, read=lambda _: b
                )
