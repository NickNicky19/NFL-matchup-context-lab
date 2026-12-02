import io
import json
import stat
import unittest
import warnings
from zipfile import ZipFile, ZipInfo

from lab.audit_archives import sha256, verified_members, verify_manifest


class ArchiveValidation(unittest.TestCase):
    def archive(self, items):
        raw = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with ZipFile(raw, 'w') as writer:
                for name, body in items:
                    writer.writestr(name, body)
        self.addCleanup(raw.close)
        archive = ZipFile(raw)
        self.addCleanup(archive.close)
        return archive

    def test_verify_hashes_lengths_and_complete_membership(self):
        files = [dict(path='README.md', bytes=6, sha256=sha256(b'notes\n'))]
        entries = [('intake/manifest.json',json.dumps({'files':files})),('intake/README.md',b'notes\n')]
        archive = self.archive(entries)
        obj = verify_manifest(archive, 'intake/manifest.json', verified_members(archive))
        self.assertEqual(obj['files'], files)
        for changes in (entries[:-1], entries + [('intake/extra', b'')], entries[:-1] + [('intake/README.md',b'notes!')]):
            with self.subTest(changes=len(changes)):
                bad = self.archive(changes)
                with self.assertRaisesRegex(ValueError, 'Manifest'):
                    verify_manifest(bad,'intake/manifest.json',verified_members(bad))

    def test_verify_rejects_aliases_and_duplicate_files(self):
        for name in ('../data','/top','dir//file','data\\file','dir/./file'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                verified_members(self.archive([(name,'danger')]))
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            verified_members(self.archive([('history','a'),('history','b')]))

    def test_reject_symlink(self):
        link = ZipInfo('link')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaisesRegex(ValueError,'member type'):
            verified_members(self.archive([(link,'../../outside')]))
