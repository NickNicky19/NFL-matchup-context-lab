"""Exercise the same coverage handoff as the canonical scheduled writer."""
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab import s81a_capture as capture, s81a_site as site


class ScheduledMarketCoverage(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.reports = self.root / "reports" / "section81a"
        self.reports.parent.mkdir()
        for name in ("section81a", "ranking-supplement"):
            (self.reports.parent / name).symlink_to(site.ROOT / "reports" / name, target_is_directory=True)
        self.first = json.loads((self.reports / "capture-current.json").read_bytes())
        capture.publish_coverage(self.root, self.first)
        self.file, = (self.root / "releases/section81a/venue-coverage").glob("*/*.json")

    def test_first_inspection_is_deduplicated_and_full_file_is_bound(self):
        first_time = capture.timestamp(self.first["inspected_at"])
        later = dict(self.first, inspected_at=(first_time + timedelta(hours=1)).isoformat())
        self.assertEqual(capture.publish_coverage(self.root, later), self.first)
        index = site.make_pack(self.reports, self.root / "published")
        table, = (d for d in index["datasets"] if d["id"] == "additional_capture")
        source, = table["complete_sources"]
        self.assertEqual(source["sha256"], sha256(self.file.read_bytes()).hexdigest())
        self.assertNotEqual(self.file.stem, source["sha256"])
        self.assertTrue(source["download_url"].endswith(self.file.relative_to(self.root).as_posix()))
        self.assertEqual(json.loads(self.file.read_bytes())["inspected_at"], self.first["inspected_at"])

    def test_changed_term_count_rejected(self):
        row = dict(self.first, qualified_prizepicks_offers=1)
        self.file.write_bytes(capture.encode(row))
        with self.assertRaisesRegex(ValueError, "Unbound source observation"):
            site.make_pack(self.reports, self.root / "published")

    def test_wrong_origin_directory_rejected(self):
        self.file.parent.rename(self.file.parent.with_name("0" * 40))
        with self.assertRaisesRegex(ValueError, "Unbound source observation"):
            site.make_pack(self.reports, self.root / "published")

    def test_observation_cannot_predate_its_board(self):
        generated = capture.timestamp(self.first["board_generated_at"])
        changed = dict(self.first, inspected_at=(generated - timedelta(seconds=1)).isoformat())
        self.file.write_bytes(capture.encode(changed))
        with self.assertRaisesRegex(ValueError, "Unbound source observation"):
            site.make_pack(self.reports, self.root / "published")
