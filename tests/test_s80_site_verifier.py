"""The Section 77 runner can report availability without mutating a grade or release."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lab import rs_refresh, verify_audit1 as audit


class RunnerAvailabilityHistory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "qa@localhost")
        self.git("config", "user.name", "qa")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], stderr=subprocess.PIPE).decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "retained evidence")
        return self.git("rev-parse", "HEAD")

    def test_legacy_exception_is_bound_to_exact_commits_and_bytes(self):
        path = self.root / audit.LEGACY_RUNNER_STATUS
        path.parent.mkdir(parents=True)
        versions = {}
        for i, change in enumerate(("A","M")):
            body = audit.canonical({"reviewed_at": str(i)})
            path.write_bytes(body)
            commit = self.commit()
            versions[commit] = (change,audit.sources.git_blob(body))
        with patch.object(audit, "LEGACY_RUNNER_VERSIONS", versions):
            records = audit.release_file_evidence(self.root, audit.first_changes(self.root))
            self.assertEqual(records["immutable_release_files"], 0)
            self.assertEqual(records["legacy_runner_availability"]["versions"], {c:v[1] for c,v in versions.items()})
            with patch.dict(versions, {commit: ("M", "0"*40)}), self.assertRaisesRegex(ValueError, "Unrecognized"):
                audit.first_changes(self.root)
            path.write_text('{"reviewed_at":"2"}\n')
            self.commit()
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                audit.first_changes(self.root)

    def test_new_observations_are_idempotent_and_append_only(self):
        base = self.root / "releases/section77/forward-grades"
        receipts = base / "runner/observations"
        a = {"reviewed_at":"2026-12-04T12:00Z","qualified_outcomes":None}
        b = dict(a, reviewed_at="2026-12-04T21:00Z")
        rs_refresh.persist_runner_observation(base, a)
        rs_refresh.persist_runner_observation(base, a)
        self.commit()
        rs_refresh.persist_runner_observation(base, b)
        self.commit()
        changes = audit.first_changes(self.root)
        self.assertEqual(len(changes), 2)
        self.assertEqual({json.loads(path.read_bytes())["reviewed_at"] for path in receipts.iterdir()},
                         {a["reviewed_at"], b["reviewed_at"]})
        (receipts / ("0"*64+".json")).write_bytes(audit.canonical(a))
        self.commit()
        with self.assertRaisesRegex(ValueError, "does not match its bytes"):
            audit.first_changes(self.root)
