from unittest import TestCase
from unittest.mock import patch

from lab import pages


class NativeBuildReadback(TestCase):
    def test_hashes_are_checked_only_after_exact_build_completes(self):
        pages_status = {"html_url": pages.PUBLIC, "source": {"branch": "gh-pages", "path": "/"}}
        previous = {"commit": "old", "status": "built"}
        queued = {"commit": "release", "status": "queued"}
        built = {"commit": "release", "status": "built"}
        git_results = ["", "science", "science", "release", "tree", "tree",
                       "science refs/heads/main\nrelease refs/heads/gh-pages"]
        with patch.object(pages, "check_site"), patch.object(pages, "git", side_effect=git_results), \
             patch.object(pages, "api", side_effect=[pages_status, queued, previous, queued, built]), \
             patch.object(pages.time, "sleep") as sleep, patch.object(pages, "verify", return_value=2) as verify:
            pages.main()
        self.assertEqual(sleep.call_count, 2)
        verify.assert_called_once_with(pages.ROOT / "site", "release")
