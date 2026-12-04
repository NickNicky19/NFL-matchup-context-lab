from pathlib import Path
import subprocess
import tempfile
import unittest

from lab import verify_audit1 as audit


class RankingHistoryReplay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dir = self.root / "releases/sequence-rankings/2026"
        self.dir.mkdir(parents=True)
        self.git("init", "-q")
        self.git("config", "user.name", "qa")
        self.git("config", "user.email", "test@localhost")
        self.day = "2026-12-04T00:10:00Z"

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.root), *args], stderr=subprocess.PIPE
        )

    def commit(self):
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "case")

    def edition(self, number, previous):
        assets = {
            "weekly.csv.gz": dict(
                sha256=str(number) * 64,
                updated_at="2026-12-03T12:00:00Z",
                asset_id=number,
            )
        }
        key = audit.sha(
            audit.canonical(["official-sequence-period-update/1", 2026, assets])
        )
        loc = self.dir / key
        loc.mkdir()
        r = dict(
            revision=key,
            season=2026,
            model="official-sequence-period-update/1",
            prior_revision=previous,
            as_of=self.day,
            events=["2026_01_DAL_NYG"],
            last_week=1,
            assets=assets,
            pack_sha256={},
        )
        for name, field in [
            ("sequence_rankings", "editions"),
            ("period_rankings", "seasons"),
        ]:
            blob = audit.canonical(
                {
                    field: {"2026": dict(as_of=self.day, revision=key)},
                    "datasets": [{"partitions": [{"season": 2026}]}],
                }
            )
            (loc / (name + ".json")).write_bytes(blob)
            r["pack_sha256"][name] = audit.sha(blob)
        body = audit.canonical(r)
        (loc / "source.json").write_bytes(body)
        return {"revision": key, "receipt_sha256": audit.sha(body)}

    def point(self, p):
        (self.dir / "current.json").write_bytes(audit.canonical(p))

    def initial(self):
        a = self.edition(1, None)
        b = self.edition(2, a["revision"])
        self.point(b)
        self.commit()
        return a, b

    def test_two_genesis_editions_and_successive_advance(self):
        a, b = self.initial()
        c = self.edition(3, b["revision"])
        self.point(c)
        self.commit()
        verified = audit.first_changes(self.root)
        self.assertEqual(len(verified), 10)
        self.assertEqual(
            verified["releases/sequence-rankings/2026/current.json"],
            self.git("rev-parse", "HEAD^").decode().strip(),
        )

    def test_original_members_and_moving_pointers_have_separate_receipt_identities(
        self,
    ):
        self.assertEqual(
            audit.release_file_evidence(self.root, {}), {"immutable_release_files": 0}
        )
        _, b = self.initial()
        changes = audit.first_changes(self.root)
        receipt = audit.release_file_evidence(self.root, changes)
        self.assertEqual(receipt["immutable_release_files"], 6)
        self.assertEqual(receipt["versioned_pointer_files"], 1)
        ptr = "releases/sequence-rankings/2026/current.json"
        self.assertEqual(
            receipt["versioned_pointers"][ptr]["current_revision"], b["revision"]
        )
        self.assertNotIn(ptr, receipt["immutable_release_members"])
        self.assertEqual(
            set(receipt["immutable_release_members"]), set(changes) - {ptr}
        )
        for name, item in receipt["immutable_release_members"].items():
            self.assertEqual(item["sha256"], audit.sha((self.root / name).read_bytes()))

    def test_historical_rollback_and_restore_rejected(self):
        a, b = self.initial()
        self.point(a)
        self.commit()
        self.point(b)
        self.commit()
        with self.assertRaisesRegex(ValueError, "fresh immutable target"):
            audit.first_changes(self.root)

    def test_fork_or_orphan_and_changed_pointer_source_digest_rejected(self):
        _, b = self.initial()
        self.edition(3, b["revision"])
        self.commit()
        with self.assertRaisesRegex(ValueError, "Unreferenced"):
            audit.first_changes(self.root)
        self.point(b | {"receipt_sha256": "0" * 64})
        self.commit()
        with self.assertRaisesRegex(ValueError, "fresh immutable target"):
            audit.first_changes(self.root)

    def test_mutation_of_earlier_immutable_member_and_unrelated_pointer_rejected(self):
        a, b = self.initial()
        path = self.dir / a["revision"] / "sequence_rankings.json"
        path.write_text("{}")
        self.commit()
        with self.assertRaisesRegex(ValueError, "amended or deleted"):
            audit.first_changes(self.root)
        self.git("reset", "--hard", "HEAD^")
        other = self.root / "releases/foreign/current.json"
        other.parent.mkdir()
        other.write_text("{}")
        self.commit()
        other.write_text("[]")
        self.commit()
        with self.assertRaisesRegex(ValueError, "amended or deleted"):
            audit.first_changes(self.root)

    def test_pointer_removal_or_omission_rejected(self):
        self.edition(1, None)
        self.commit()
        with self.assertRaisesRegex(ValueError, "lacks its pointer"):
            audit.first_changes(self.root)
        self.git("reset", "--hard", "HEAD")
        self.point({"revision": "0" * 64})
        self.commit()
        (self.dir / "current.json").unlink()
        self.commit()
        with self.assertRaisesRegex(ValueError, "deleted, moved or replaced"):
            audit.first_changes(self.root)


class OriginalCaseReplay(unittest.TestCase):
    def test_period_ordinal_final_coverage_and_scores_verified(self):
        s = [
            {
                "event": "g",
                "target": "x",
                "period": "Q1",
                "threshold": 1,
                "forecasts": {"f": {"point": 2, "p": 0.5}},
            }
        ]
        summary = dict(
            eligible=1,
            known=1,
            unknown=0,
            zero_outcomes=1,
            distinct_graded_games=1,
            venue_graded=0,
            score_panels=[
                dict(
                    target="x",
                    period="Q1",
                    arm="f",
                    n=1,
                    brier=0.25,
                    natural_log_loss=0.693147181,
                    mae=2,
                    signed_bias=2,
                    rmse=2,
                )
            ],
        )
        r = dict(
            changed_statistical_grades=[[0, 0]],
            previous_known_retained_after_source_gap=[],
            corrected_previously_known=0,
            current_source_states={"qualified official period": 1},
            candidate_sha256="a" * 64,
            summary=summary,
        )
        v = {}
        audit.period_grade_state(r, s, v, {"g"})
        self.assertEqual(v, {0: 0})
        for field, value in [
            ("changed_statistical_grades", [[1, 0]]),
            ("changed_statistical_grades", [[0, 0], [0, 0]]),
            ("changed_statistical_grades", [[0, True]]),
            ("previous_known_retained_after_source_gap", [0]),
            ("summary", summary | {"score_panels": []}),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.period_grade_state(r | {field: value}, s, {}, {"g"})
        with self.assertRaisesRegex(ValueError, "Unqualified"):
            audit.period_grade_state(r, s, {}, set())

    def test_sequence_case_cannot_be_reordered_relabelled_early_or_regress(self):
        subjects = [dict(event="g", target="x", role="RB", forecasts={})]
        c = dict(
            index=0,
            qualification=True,
            signed_yards=-3,
            offensive_appearance=True,
            state="Known signed credit",
        )
        row = dict(
            eligible=1,
            known=1,
            venue_settlements_verified=0,
            case_grades=[c],
            outcome_states={c["state"]: 1},
            score_panels=[],
        )
        vals = {}
        audit.sequence_grade_state(row, subjects, vals, {"g"})
        self.assertEqual(vals, {0: True})
        for bad in [
            c | {"index": 1},
            c | {"qualification": None},
            c | {"state": "Known nonqualification"},
            c | {"signed_yards": True},
        ]:
            with self.assertRaises(ValueError):
                audit.sequence_grade_state(
                    row | {"case_grades": [bad]}, subjects, {}, {"g"}
                )
        with self.assertRaisesRegex(ValueError, "before its final"):
            audit.sequence_grade_state(row, subjects, {}, set())
        gap = dict(
            index=0,
            qualification=None,
            signed_yards=None,
            offensive_appearance=False,
            state="Unresolved appearance or historical role",
        )
        with self.assertRaisesRegex(ValueError, "became unknown"):
            audit.sequence_grade_state(
                row | {"case_grades": [gap]}, subjects, vals, {"g"}
            )
