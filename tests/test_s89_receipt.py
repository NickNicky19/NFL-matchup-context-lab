"""Exercise the public supplement validation with the first registered issue."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from lab import verify_audit1 as audit


class CategoryLedger(unittest.TestCase):
    def test_first_week_and_rejected_editions(self):
        source = Path(__file__).resolve().parents[1]
        rel = "releases/selections/2026/w16/category-89/issue.json"
        parent = "releases/selections/2026/w16/freeze.json"
        protocol = "reports/section89/forward-protocol.json"
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            audit.selection_git, "verified_history", return_value={"commit": "first"}
        ):
            root = Path(tmp)
            for key in (rel, parent, protocol):
                (root / key).parent.mkdir(parents=True, exist_ok=True)
                (root / key).write_bytes((source / key).read_bytes())
            self.assertTrue(audit.category_issue(root, rel, "first"))
            for name in (rel.replace("w16", "w15"), rel.replace("issue", "private"), rel + ".gz"):
                self.assertFalse(audit.category_issue(root, name, "first"))
            with self.assertRaisesRegex(ValueError, "Late"):
                audit.category_issue(root, rel, "different")
            original = json.loads((root / rel).read_bytes())
            for update in (dict(parent="0" * 64), dict(protocol="a" * 64),
                           dict(issued=json.loads((root / parent).read_bytes())["slate_deadline"]),
                           dict(lists={}), dict(line=1), dict(supported=original["terms"]+1)):
                (root / rel).write_text(json.dumps(dict(original, **update)))
                with self.assertRaises(ValueError):
                    audit.category_issue(root, rel, "first")

    def test_supplement_belongs_to_freeze_and_does_not_hide_orphans(self):
        root = Path(__file__).resolve().parents[1]
        path = 'releases/selections/2026/w16/category-89/issue.json'
        changes = {p.relative_to(root).as_posix(): 'first'
                   for p in (root/'releases/selections').glob('*/w*/freeze.json')}
        changes[path] = 'first'
        with patch.object(audit.selection_git, 'verified_history', return_value={'commit':'first'}):
            self.assertIn(root / path.split('category-89')[0] / 'freeze.json', audit.selection_seals(root, changes))
            for bad in [path.replace('issue','other'),path.replace('/w16/','/w15/'),
                        'releases/selections/2026/w01/grades/'+('0'*64)+'.json',
                        'releases/selections/2026/w01/first_git.json']:
                with self.assertRaises(ValueError):
                    audit.selection_seals(root,dict(changes, **{bad:'first'}))
            with self.assertRaises(ValueError):
                audit.selection_seals(root,dict(changes, **{path:'later'}))
