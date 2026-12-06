"""Reject operational evidence from a different trigger, archive, release, or fit inventory."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lab import s83_ops as ops


class OperationalEvidence(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.archive = Path(self.temp.name, 'receipt.zip')

    def make_archive(self, filename='refresh-receipt.json'):
        with ZipFile(self.archive, 'w') as z:
            z.writestr(filename, b'{}')
        raw = self.archive.read_bytes()
        return {'name': ops.ARTIFACT, 'workflow_run': {'id': ops.VERIFIER},
                'size_in_bytes': len(raw), 'digest': 'sha256:' + ops.digest(raw)}

    def test_recompute_hosted_artifact_digest(self):
        metadata = self.make_archive()
        self.assertEqual(ops.artifact_body(self.archive, metadata), b'{}')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            ops.artifact_body(self.archive, dict(metadata, digest='sha256:' + '0' * 64))

    def test_wrong_outer_identity_or_inner_file(self):
        metadata = self.make_archive('replacement.json')
        with self.assertRaisesRegex(ValueError, 'archive contents'):
            ops.artifact_body(self.archive, metadata)
        with self.assertRaisesRegex(ValueError, 'verifier mismatch'):
            ops.artifact_body(self.archive, dict(metadata, workflow_run={'id': ops.WRITER}))

    def test_successful_push_or_manual_writer_is_ineligible(self):
        verifier = {'id': ops.VERIFIER, 'event': 'workflow_run'}
        for event in ['push', 'workflow_dispatch']:
            with self.subTest(event=event):
                writer = {'id': ops.WRITER, 'head_branch': 'main', 'path': '.github/workflows/research.yml',
                          'event': event, 'conclusion': 'success'}
                with self.assertRaisesRegex(ValueError, 'event'):
                    ops.verify_scheduled_binding({}, {'writer': writer, 'verifier': verifier})

    def test_changed_live_file_or_frozen_commitment_fails(self):
        source = {'pages_commit': 'p', 'site_tree': 't',
                  'pages_readback': {'latest_commit': 'p', 'verified_live_paths': {'index': 'a'}}}
        row = {'path': 'index', 'status': 200, 'body_bytes': 17, 'git_sha256': 'a', 'live_sha256': 'b'}
        observation = {'latest_build': {'commit': 'p', 'status': 'built'}, 'stable_during_check': True,
                       'source_site_tree': 't', 'api_pages_tree': 't', 'served': [row],
                       'frozen_commitments': [{'before_sha256': 's', 'after_sha256': 'r', 'bytes': 10}]}
        with self.assertRaisesRegex(ValueError, 'Hosted file mismatch'):
            ops.verify_live(source, observation)
        row['live_sha256'] = 'a'
        with self.assertRaisesRegex(ValueError, 'Changed frozen commitment'):
            ops.verify_live(source, observation)

    def test_pending_fit_gate_rejects_unexamined_private_files_or_potential_reply(self):
        preflight = ops.ROOT / 'reports/section81/fit-preflight.json'
        listing = {'holder': 'C owner-private evidence', 'direct_children': 2, 'pagination_complete': True}
        coverage = {'direct_folder_enumerations': [listing], 'C_private_files_opened': [{'proposal_ids_present': []}],
                    'additional_exact_proposal_fulltext_matches': 0, 'targeted_exact_proposal_filename_matches': 0}
        observed = {'original_preflight_sha256': ops.digest(preflight.read_bytes()),
                    'preflight_input_sha256': json.loads(preflight.read_bytes())['input_sha256'],
                    'private_source_coverage': coverage, 'issue_comments': [{'body_sha256': 'different'}]}
        with self.assertRaisesRegex(ValueError, 'Incomplete C-folder'):
            ops.fit_check(observed)
        listing['direct_children'] = 1
        with self.assertRaisesRegex(ValueError, 'C correspondence'):
            ops.fit_check(observed)

    def test_chicago_local_date_of_utc_receipt(self):
        time = ops.clock('2026-12-06T03:32:01Z')
        self.assertEqual(time['America/Chicago'], '2026-12-05T21:32:01-06:00')
        with self.assertRaisesRegex(ValueError, 'Missing UTC offset'):
            ops.clock('2026-12-06T03:32:01')
