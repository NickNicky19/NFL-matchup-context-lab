"""Git-bound week 14 public grades. Fixtures use only immutable aggregate metadata."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from lab import verify_audit1 as audit

ROOT = Path(__file__).resolve().parents[1]
GENESIS = "82589133b8d5316500b8d33278cfd068fc63f276b33bd98907b89d692d2579fc"
SECOND = "eb74d87fba2875164e27426ec0b597fc7ab37e39f7e96975907422a874135ef6"


class W14GradePointers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "qa")
        self.git("config", "user.email", "test@localhost")
        self.relative = Path("releases/section79/forward/2026/w14")
        self.folder = self.root / self.relative / "grades"
        self.folder.mkdir(parents=True)
        self.pointer = self.folder / "current.json"
        for p in ("issue.json", "witness.json"):
            shutil.copyfile(ROOT / self.relative / p, self.folder.parent / p)
        self.old = self.read(GENESIS)
        self.new = self.read(SECOND)
        src = self.old["source_revision"]
        authority = self.root / "releases/forward-outcomes/2026/w14"
        authority.mkdir(parents=True)
        shutil.copyfile(ROOT / "releases/sequence-rankings/2026" / src / "source.json", authority / (src + ".json"))
        self.source = authority / (self.new["source_revision"] + ".json")
        shutil.copyfile(ROOT / self.source.relative_to(self.root), self.source)
        self.write(self.old)
        self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], stderr=subprocess.PIPE)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test")

    def read(self, key):
        return audit.parse((ROOT / self.relative / "grades" / (key + ".json")).read_bytes())

    def write(self, row):
        raw = audit.canonical(row)
        (self.folder / (audit.sha(raw) + ".json")).write_bytes(raw)
        self.pointer.write_bytes(raw)

    def test_scoped_paths_and_advance(self):
        for n in (78, 79, 84):
            self.assertTrue(audit.pointer_path(f"releases/section{n}/forward/2026/w14/grades/current.json"))
        self.assertFalse(audit.pointer_path("releases/section80/forward/2026/w14/grades/current.json"))
        self.assertTrue(audit.pointer_path("releases/section79/forward/2026/w15/grades/current.json"))
        self.assertFalse(audit.pointer_path("releases/section79/forward/2026/w16/grades/current.json"))
        self.assertFalse(audit.pointer_path("releases/section80/forward/2026/w15/grades/current.json"))
        self.write(self.new)
        self.commit()
        evidence = audit.release_file_evidence(self.root, audit.first_changes(self.root))
        key = self.pointer.relative_to(self.root).as_posix()
        self.assertEqual(evidence["versioned_pointers"][key]["current_revision"], SECOND)
        self.assertEqual(evidence["versioned_pointer_files"], 1)

    def test_no_unlinked_commitment(self):
        self.write(dict(self.new, previous_grade_sha256="f" * 64))
        self.commit()
        with self.assertRaisesRegex(ValueError, "Missing W14 predecessor"):
            audit.first_changes(self.root)

    def test_no_rollback_or_replace(self):
        self.write(self.new)
        self.commit()
        self.write(self.old)
        self.commit()
        with self.assertRaisesRegex(ValueError, "fresh immutable target"):
            audit.first_changes(self.root)

    def test_no_early_finals_or_changed_membership(self):
        self.write(dict(self.new, observed_at=self.old["observed_at"]))
        self.commit()
        with self.assertRaisesRegex(ValueError, "chronology"):
            audit.first_changes(self.root)
        self.new["lists"][-1]["membership_sha256"] = "a" * 64
        self.git("reset", "-q", "--hard", "HEAD^")
        self.write(self.new)
        self.commit()
        with self.assertRaisesRegex(ValueError, "changed original order"):
            audit.first_changes(self.root)

    def test_no_duplicate_or_overfilled_counts(self):
        self.new["lists"][0]["win"] += 1
        self.write(self.new)
        self.commit()
        with self.assertRaisesRegex(ValueError, "counts"):
            audit.first_changes(self.root)

    def test_no_missing_grade_source(self):
        self.write(dict(self.new, source_revision="0" * 64))
        self.commit()
        with self.assertRaisesRegex(ValueError, "Missing W14 outcome"):
            audit.first_changes(self.root)

    def test_original_intakes_are_bound_to_earlier_receipts(self):
        from unittest.mock import patch
        from lab import verify_forward_pointers as weekly
        for (week, revision), (_, receipt, _, _) in weekly.INTAKES.items():
            grade_path = ROOT / f"releases/section79/forward/2026/w{week}/grades/current.json"
            # The current pointer advances. Follow its immutable chain to the original intake.
            row = audit.parse(grade_path.read_bytes())
            by_private = {}
            for edition in grade_path.parent.glob("*.json"):
                if edition == grade_path:
                    continue
                body = edition.read_bytes()
                self.assertEqual(edition.stem, audit.sha(body))
                saved = audit.parse(body)
                self.assertNotIn(saved["private_grade_sha256"], by_private)
                by_private[saved["private_grade_sha256"]] = saved
            self.assertEqual(row, by_private[row["private_grade_sha256"]])
            seen = set()
            while row["source_revision"] != revision:
                self.assertNotIn(row["private_grade_sha256"], seen)
                seen.add(row["private_grade_sha256"])
                prior = by_private[row["previous_grade_sha256"]]
                self.assertEqual(row["forecast_issue_sha256"], prior["forecast_issue_sha256"])
                self.assertGreaterEqual(row["known"], prior["known"])
                self.assertTrue(set(prior["qualified_final_games"]) <= set(row["qualified_final_games"]))
                self.assertLessEqual(audit.instant(prior["observed_at"]), audit.instant(row["observed_at"]))
                row = prior
            self.assertEqual(row["source_revision"], revision)
            receipt_path = self.root / receipt
            receipt_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / receipt, receipt_path)
            self.commit()
            origin = self.git("rev-parse", "HEAD").decode().strip()
            intake = self.root / f"reports/section92/intake-w{week}.json"
            intake.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / intake.relative_to(self.root), intake)
            binding = (origin,) + weekly.INTAKES[week, revision][1:]
            with patch.dict(weekly.INTAKES, {(week, revision): binding}):
                def verify(r):
                    return weekly.verify_progress(self.root, r, None, None, origin, {})
                self.assertEqual(verify(row)["revision"], revision)
                with self.assertRaisesRegex(ValueError, "chronology"):
                    verify(dict(row, observed_at="2026-12-01T01:00:00Z"))
                with self.assertRaisesRegex(ValueError, "finals"):
                    verify(dict(row, qualified_final_games=["2026_13_DAL_SEA"]))
                with self.assertRaisesRegex(ValueError, "Missing W"):
                    verify(dict(row, week=29-week))
                intake.unlink()
                self.assertEqual(verify(row)["revision"], revision)
                shutil.copyfile(ROOT / intake.relative_to(self.root), intake)
                # Changing the working receipt as well cannot rewrite the original Git commitment.
                damaged = intake.read_bytes() + b" "
                intake.write_bytes(damaged)
                receipt_path.write_bytes(audit.canonical({binding[-1]: audit.sha(damaged),
                                                          binding[-2]: revision}))
                with self.assertRaisesRegex(ValueError, "original commitment"):
                    verify(row)
