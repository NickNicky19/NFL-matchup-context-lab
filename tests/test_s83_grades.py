"""Challenge the retained-ref source path before any owner grade is appended."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lab import s77_owner_refresh as owner, s83_grades as ages
from lab.selection_policy import encoded


class SourceObservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.commit = 'a' * 40
        raw = encoded({"ref":"refs/heads/main", "object":{"type":"commit", "sha":self.commit,
                       "url":owner.API + '/git/commits/' + self.commit}})
        self.ref = raw
        self.receipt = {"url":owner.API + '/git/ref/heads/main',"http_status":200,
                        "response_bytes":len(raw),"response_sha256":owner.grade.hashed(raw)}
        (self.folder/'head-response.json').write_bytes(raw)
        self.record(self.commit, self.receipt)

    def record(self, commit, proof):
        (self.folder/'readback.json').write_bytes(encoded({"main_commit":commit,"requests":[proof]}))

    def test_exact_authenticated_head(self):
        self.assertEqual(self.commit, owner.retained_head(self.folder))

    def test_other_commit_cannot_borrow_valid_http_response(self):
        self.record('b'*40, self.receipt)
        with self.assertRaisesRegex(ValueError, 'recorded commit'):
            owner.retained_head(self.folder)

    def test_wrong_endpoint_cannot_borrow_valid_bytes(self):
        self.record(self.commit, {**self.receipt,"url":owner.API+'/git/ref/heads/other'})
        with self.assertRaisesRegex(ValueError, 'recorded commit'):
            owner.retained_head(self.folder)

    def test_tampered_body_is_rejected_before_the_grading_call(self):
        (self.folder/'head-response.json').write_bytes(self.ref.replace(b'refs/heads/main', b'refs/heads/test'))
        source = {"revision":"e"*64}
        with patch("lab.s82_shadow_grade.intake",return_value=(source, '2026-12-06T04:00Z')), \
             patch.object(owner, 'local_run') as grader, \
             self.assertRaisesRegex(ValueError,'recorded commit'):
            ages.run_ledgers(self.folder/'cases',self.folder)
        grader.assert_not_called()

    def test_valid_head_cannot_substitute_a_different_commit_document(self):
        (self.folder/'pointer.json').write_bytes(encoded({"revision":"e"*64}))
        with patch("lab.s82_shadow_grade.intake",return_value=({"revision":"e"*64},'2026-12-06T04:00Z')), \
             patch.object(owner.subprocess,'check_output',return_value=b'{"revision":"different"}'), \
             self.assertRaisesRegex(ValueError,'Git commit'):
            owner.reopen_observation(self.folder)
