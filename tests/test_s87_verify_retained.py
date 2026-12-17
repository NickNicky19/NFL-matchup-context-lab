"""Prove degraded publication integrity without giving credit for a refresh."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from lab import verify_refresh as vr
from lab.release import append_status


class RetainedSource(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.dir, *args], text=True).strip()

    def persist(self, record):
        self.path.write_text(json.dumps(record))
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "Observation")
        return self.git("rev-parse", "HEAD")

    def persist_other_path_in_same_commit(self, path):
        path.parent.mkdir()
        path.write_text("{}")
        self.git("add", ".")
        self.git("commit", "--quiet", "--amend", "--no-edit")
        self.rev = self.git("rev-parse", "HEAD")

    def next_status(self, old, number):
        detail = dict(old, lab_checkout_sha=self.git("rev-parse", "HEAD"),
                      lab_run_attempt=1, lab_trigger="workflow_dispatch", lab_schedule=None,
                      lab_run_url=f"run-{number}", checked_at=f"2026-12-17T23:0{number}:00Z",
                      state="Degraded", detail="Source refresh failed")
        detail.pop("history", None)
        return append_status(old, detail)

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.git("init", "--quiet")
        self.git("config", "user.name", "github-actions[bot]")
        self.git("config", "user.email", "writer@example.invalid")
        self.path = self.dir / "site/data/status.json"
        self.path.parent.mkdir(parents=True)
        self.initial = dict(state="Current", lab_run_url="run-1",
                            checked_at="2026-12-17T23:01:00Z",
                            source_revision="a"*40, selection_manifest_sha256="b"*64)
        self.anchor = self.persist(self.initial)
        first = self.next_status(self.initial, 2)
        self.persist(first)
        self.current = self.next_status(first, 3)
        self.rev = self.persist(self.current)
        self.run = dict(conclusion="failure", event="workflow_dispatch", run_attempt=1, html_url="run-3")
        self.job = dict(started_at="2026-12-17T23:02:10Z", completed_at="2026-12-17T23:04:00Z", steps=[])
        for i, (name, outcome) in enumerate([
            ("Capture upcoming venue weather at its own observation time", "skipped"),
            ("Prepare the first qualified successor week using the verified producer", "skipped"),
            (vr.STEPS[-1], "success"), (vr.HEALTH_STEP, "failure")
        ], 1):
            self.job["steps"].append(dict(number=i, name=name, status="completed",
                                          conclusion=outcome, started_at="2026-12-17T23:03:34Z",
                                          completed_at="2026-12-17T23:03:34Z"))

    def check(self):
        return vr.retained_publication(self.dir, self.rev, self.run, self.current, self.job)

    def test_independent_ranking_changes_can_accompany_repeated_degradation(self):
        self.assertEqual(self.check()["commit"], self.anchor)
        path = self.dir / "site/data/ranking_updates/current.json"
        self.persist_other_path_in_same_commit(path)
        self.assertEqual(self.check()["source_checked_at"], self.initial["checked_at"])

    def test_rewriting_an_earlier_observation_or_source_is_rejected(self):
        for delta in [dict(source_revision="c"*40), dict(selection_manifest_sha256="d"*64),
                      dict(season=2027), dict(checked_at="2026-12-17T23:01:57Z"), dict(history=[])]:
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "Retained source"):
                vr.retained_publication(self.dir, self.rev, self.run, self.current | delta, self.job)

    def test_replacing_bytes_without_updating_the_manifest_is_rejected(self):
        p = self.dir / "site/data/research/changed.json"
        self.persist_other_path_in_same_commit(p)
        with self.assertRaisesRegex(ValueError, "data changed"):
            self.check()

    def test_even_a_restored_data_change_between_refreshes_is_rejected(self):
        p = self.dir / "site/data/selections/index.json"
        p.parent.mkdir()
        p.write_text("{}")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "Unexpected selection change")
        self.git("rm", "--quiet", str(p))
        self.git("commit", "--quiet", "-m", "Revert")
        self.current = self.next_status(self.current, 4)
        self.rev = self.persist(self.current)
        self.run["html_url"] = "run-4"
        with self.assertRaisesRegex(ValueError, "data changed"):
            self.check()

    def test_degraded_binding_requires_retention_evidence(self):
        self.run.update(head_sha=self.anchor, run_started_at="2000-01-01T00:00:00Z",
                        updated_at="2100-01-01T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            vr.git_binding(self.dir, self.rev, self.run, self.current)
        parent = vr.git_binding(self.dir, self.rev, self.run, self.current, retained=self.check())
        self.assertEqual(parent, self.current["lab_checkout_sha"])

    def test_green_writer_or_contradictory_steps_do_not_attest_retention(self):
        self.run["conclusion"] = "success"
        with self.assertRaises(ValueError):
            self.check()
        self.run["conclusion"] = "failure"
        self.job["steps"][0]["conclusion"] = "success"
        with self.assertRaisesRegex(ValueError, "skipped"):
            self.check()

    def test_old_artifact_absence_is_explicit_and_never_passes_for_fresh_sources(self):
        claim = dict(id=12, name="github-pages", digest="sha256:" + "0"*64, created_at="2026-12-14T04:58:21Z")
        retained = self.check()
        self.assertEqual(vr.producer_artifact_check([claim], [], retained),
                         {"index_unverified_ids": [12], "scope": "RETAINED_CLAIM_ONLY"})
        with self.assertRaises(ValueError):
            vr.producer_artifact_check([claim], [], None)
        for scope in (retained, None):
            self.assertEqual(vr.producer_artifact_check([claim], [claim], scope)["scope"], "INDEX_MATCH")
            for listings in ([claim | {"digest": "bad"}], [claim | {"id": 14}], [claim, claim]):
                with self.subTest(listings=listings), self.assertRaises(ValueError):
                    vr.producer_artifact_check([claim], listings, scope)
