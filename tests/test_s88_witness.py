"""Adversarial checks of the original scheduled Week 15 recovery and upload lag."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch
from urllib.error import HTTPError

from lab import weekly_issuance_evidence as ev


class UploadedMetadata(TestCase):
    def test_just_uploaded_404_does_not_reissue(self):
        missing = HTTPError("url", 404, "", None, None)
        with (patch.object(ev, "fetch_json", side_effect=[missing, missing, {"id": 123}]) as get,
              patch.object(ev.time, "sleep") as sleep):
            self.assertEqual(ev.uploaded_metadata("123"), {"id": 123})
        self.assertEqual(get.call_args_list, [call("/actions/artifacts/123")]*3)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_permanent_404_exhausts_and_other_errors_fail_immediately(self):
        for code, attempts in ((404, 5), (410, 1), (403, 1)):
            with (self.subTest(code=code),
                  patch.object(ev, "fetch_json", side_effect=HTTPError("url", code, "", None, None)) as get,
                  patch.object(ev.time, "sleep") as sleep):
                with self.assertRaises(HTTPError):
                    ev.uploaded_metadata(123)
                self.assertEqual(get.call_count, attempts)
                self.assertEqual(sleep.call_count, attempts - 1)
        with patch.object(ev, "fetch_json", return_value={"id": 321}):
            with self.assertRaisesRegex(ValueError, "upload ID"):
                ev.uploaded_metadata(123)


class RecoveryBinding(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.folder = cls.root / ev.folder(2026, 15)
        cls.meta = json.loads((cls.folder / "manifest.json").read_bytes())
        cls.proof = json.loads((cls.folder / "witness.json").read_bytes())
        cls.rows = json.loads((cls.folder / "team-player.json").read_bytes())["team_forecasts"]

    def test_original_recovery_rejects_different_upload_or_science(self):
        ev.local_issue(self.root, ev.folder(2026, 15))
        ev.verify_recovery_source(self.root, self.meta, self.rows)
        ev.check_recovery_proof(self.meta, self.proof)
        for change in ({"artifact_id": 1}, {"event": "push"}, {"archive_sha256": "0"*64}):
            with self.assertRaisesRegex(ValueError, "independent archive"):
                ev.check_recovery_proof(self.meta, self.proof | change)
        for change in ({"producer_first_capture": self.meta["issued_utc"]},
                       {"board_sha256": "0"*64}, {"source_board": "1"*40}):
            with self.assertRaisesRegex(ValueError, "packet changed"):
                ev.verify_producer(self.root, self.meta | change, self.rows)
        with self.assertRaisesRegex(ValueError, "event clocks"):
            ev.verify_producer(self.root, self.meta, [self.rows[0]])

    def test_later_acquisition_cannot_change_the_pinned_board(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            readback = "reports/section87/website-readback.json"
            (root / readback).parent.mkdir(parents=True)
            (root / readback).write_bytes((self.root / readback).read_bytes())
            ev.verify_producer(root, self.meta, self.rows)
            rev = self.meta["source_board"]
            path = root / "releases/2026/w15" / rev
            path.mkdir(parents=True)
            points = [[r["event"], "", "", 0, r["kickoff"]] for r in self.rows]
            origin = dict(first_captured_at="2026-12-18T02:10Z", season=2026, week=15,
                          issued_at=self.meta["producer_issued_utc"], revision=rev,
                          points=points, board_blob=self.meta["board_blob"])
            spec = dict(git_blob=self.meta["board_blob"], path=ev.sources.BOARD_PATH,
                        sha256=self.meta["board_sha256"])
            (path / "origin.json").write_bytes(ev.encode(origin))
            with self.assertRaisesRegex(ValueError, "No canonical"):
                ev.verify_producer(root, self.meta, self.rows)
            catalog = dict(revision=rev, source_repository=ev.sources.REPO, files=[spec])
            (path / "sources.json").write_bytes(ev.encode(catalog))
            ev.verify_producer(root, self.meta, self.rows)
            for change in ({"board_blob":"0"*40}, {"first_captured_at":"2026-12-16T00:00Z"}):
                (path / "origin.json").write_bytes(ev.encode(origin | change))
                with self.assertRaisesRegex(ValueError, "Original Website"):
                    ev.verify_producer(root, self.meta, self.rows)
            (root / readback).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "readback"):
                ev.verify_producer(root, self.meta, self.rows)
