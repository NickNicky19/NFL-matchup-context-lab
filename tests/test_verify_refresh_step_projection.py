"""The Lab writer's actual attempt index once omitted a successful final Pages step."""

from copy import deepcopy
import unittest
from unittest.mock import Mock

from lab import verify_refresh as audit


class WriterStepProofs(unittest.TestCase):
    def setUp(self):
        self.run = dict(
            id=47236474671,
            run_attempt=1,
            head_sha="5fdf9c84d27bd2da9af22e036c1a1e49f70cfab6",
            run_started_at="2026-12-04T00:28:16Z",
            updated_at="2026-12-04T00:32:28Z",
        )
        self.job = dict(
            id=144716870427,
            run_id=self.run["id"],
            run_attempt=1,
            head_sha=self.run["head_sha"],
            head_branch="main",
            name="build",
            status="completed",
            conclusion="success",
            started_at="2026-12-04T00:28:22Z",
            completed_at="2026-12-04T00:32:27Z",
            html_url=f"https://github.com/{audit.REPO}/actions/runs/47236474671/job/144716870427",
            check_run_url=f"{audit.API}/check-runs/144716870427",
        )
        self.job["steps"] = [
            dict(
                name=name,
                number=n,
                status="completed",
                conclusion="success",
                started_at="2026-12-04T00:29:00Z",
                completed_at="2026-12-04T00:29:01Z",
            )
            for name, n in zip(audit.STEPS, (6, 18, 19, 20))
        ]
        self.job["steps"][-1].update(
            started_at="2026-12-04T00:31:05Z", completed_at="2026-12-04T00:32:03Z"
        )
        self.partial = deepcopy(self.job)
        self.partial["steps"][-1].update(
            status="in_progress", conclusion=None, completed_at=None
        )

    def test_actual_null_then_final_pages_step_requires_completed_success(self):
        fetch = Mock(return_value=self.job)
        self.assertEqual(
            audit.verified_writer_job(self.partial, self.run, fetch=fetch), self.job
        )
        url = fetch.call_args.args[0]
        self.assertIn("/actions/jobs/144716870427?", url)
        self.assertIn("audit_attempt=1", url)
        fetch.reset_mock()
        self.assertIs(
            audit.verified_writer_job(self.job, self.run, fetch=fetch), self.job
        )
        fetch.assert_not_called()

    def test_only_failed_post_publication_health_is_eligible_for_readback(self):
        job = deepcopy(self.job)
        run = self.run | {"conclusion": "failure"}
        job["conclusion"] = "failure"
        job["steps"].insert(0, job["steps"][0] | {"name": "Offline contracts", "number": 5})
        job["steps"].append(dict(
            name=audit.HEALTH_STEP, number=21, status="completed", conclusion="failure",
            started_at="2026-12-04T00:32:04Z", completed_at="2026-12-04T00:32:05Z",
        ))
        self.assertIs(audit.verified_writer_job(job, run), job)
        for index, changed in [
            (-1, {"name": "Other step"}), (-1, {"number": 9}),
            (-1, {"started_at": "2026-12-04T00:32:02Z"}),
            (-1, {"conclusion": "success"}), (-2, {"conclusion": "failure"}),
            (0, {"conclusion": "skipped"}),
        ]:
            bad = deepcopy(job)
            bad["steps"][index].update(changed)
            with self.subTest(change=changed), self.assertRaises(ValueError):
                audit.verified_writer_job(bad, run, fetch=lambda _: bad, pause=lambda _: None)
        bad = deepcopy(job)
        bad["steps"].append(bad["steps"][-1] | {"number": 22, "name": "Other failure"})
        with self.assertRaisesRegex(ValueError, "outside"):
            audit.verified_writer_job(bad, run)

    def test_bounded_readback_accepts_delayed_complete_projection_and_rejects_permanent_gap(
        self,
    ):
        wait = Mock()
        fetch = Mock(side_effect=[self.partial, self.partial, self.job])
        self.assertEqual(
            audit.verified_writer_job(self.partial, self.run, fetch=fetch, pause=wait),
            self.job,
        )
        self.assertEqual([call.args[0] for call in wait.call_args_list], [5, 15])
        with self.assertRaisesRegex(ValueError, "missing after bounded"):
            audit.verified_writer_job(
                self.partial,
                self.run,
                fetch=Mock(return_value=self.partial),
                pause=lambda t: None,
            )

    def test_wrong_job_attempt_sha_repo_or_time_cannot_supply_missing_evidence(self):
        for key, value in [
            ("id", 9),
            ("run_id", 3),
            ("run_attempt", 2),
            ("head_sha", "b" * 40),
            ("head_branch", "test"),
            ("html_url", "https://github.com/another/k"),
            ("check_run_url", "https://api.github.com/repos/wrong/job"),
            ("started_at", "2026-12-04T00:25:00Z"),
            ("completed_at", "2026-12-04T00:32:26Z"),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "disagrees"):
                audit.verified_writer_job(
                    self.partial,
                    self.run,
                    fetch=Mock(return_value=self.job | {key: value}),
                )

    def test_failure_duplicate_identity_changed_step_and_fabricated_time_rejected(self):
        for stage, change in [
            (0, {"name": "a different step"}),
            (1, {"conclusion": "skipped"}),
            (-1, {"started_at": "2026-12-04T00:31:06Z"}),
            (-1, {"completed_at": "2026-12-04T00:35:00Z"}),
            (-1, {"number": 6}),
        ]:
            fake = deepcopy(self.job)
            fake["steps"][stage].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.verified_writer_job(
                    self.partial, self.run, fetch=Mock(return_value=fake)
                )
        failed = deepcopy(self.partial)
        failed["steps"][-1].update(status="completed", conclusion="failure")
        unused = Mock()
        with self.assertRaisesRegex(ValueError, "unsuccessfully"):
            audit.verified_writer_job(failed, self.run, fetch=unused)
        unused.assert_not_called()
