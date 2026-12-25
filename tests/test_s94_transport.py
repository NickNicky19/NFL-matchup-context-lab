import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab.play_grade_extended import acquire, src


class TestPinnedAsset(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)
        self.url = src.LOCK[src.SCHEDULE]["url"]
        self.fixed = "https://api.github.com/repos/nflverse/nflverse-data/releases/assets/7"
        self.item = dict(browser_download_url=self.url, url=self.fixed, id=7, size=4, state="uploaded",
                         digest="sha256:" + src.digest(b"good"), updated_at="2026-12-24T00:00:00Z", name=src.SCHEDULE)
        self.target = self.cache / src.digest(b"good") / src.SCHEDULE

    def check(self, returned, expected, fail=False):
        catalog = dict(tag_name=self.url.split("/download/")[1].split("/")[0], assets=[self.item])
        with patch("lab.sources.read_url", side_effect=[json.dumps(catalog),b"race"]), patch(
                "lab.s77_owner_refresh.fetch", return_value=(returned, {})) as alternate:
            if fail:
                with self.assertRaises(ValueError):
                    acquire(src.SCHEDULE,self.cache)
            else:
                receipt, path = acquire(src.SCHEDULE,self.cache)
                self.assertEqual(receipt["url"],self.url)
                self.assertEqual(path.read_bytes(),b"good")
            if expected:
                alternate.assert_called_once_with(self.fixed,maximum=4,accept="application/octet-stream")
            else:
                alternate.assert_not_called()

    def test_identical_catalog_identity(self):
        self.check(b"good", True)

    def test_different_bytes_never_persist(self):
        self.check(b"oops",True,True)
        self.assertFalse(self.target.exists())

    def test_unbound_url_never_fetched(self):
        self.item["url"] += "1"
        self.check(b"good",False,True)
        self.assertFalse(self.target.exists())

    def test_corrupt_cache_is_not_repaired_silently(self):
        self.target.parent.mkdir()
        self.target.write_bytes(b"race")
        self.check(b"good",False,True)
        self.assertEqual(self.target.read_bytes(),b"race")
