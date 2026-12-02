import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab.forward import grade_origins
from lab.sources import git_blob


class ForwardGradeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        self.week = self.cache/'output/data/weeks/2026_w13.json'
        self.week.parent.mkdir(parents=True)
        self.kickoff = '2026-12-03T15:00Z'
        self.checked = '2026-12-04T02:00Z'
        self.origin = {
            'season': 2026, 'week': 13, 'model': 'fixture', 'revision': 'a'*40,
            'first_captured_at': '2026-12-02T16:31Z', 'issued_at': '2026-12-02T16:00Z',
            'points': [['10', '1', 'rec', 2, self.kickoff, 'OBSERVED_PREGAME'],
                       ['10', '2', 'rec', 3, self.kickoff, 'OBSERVED_PREGAME'],
                       ['10', '3', 'rec', 8, self.kickoff, 'LATE']],
        }
        self.game = {'id': '10', 'state': 'post', 'kickoff': self.kickoff}

    def save(self, known=0):
        self.week.write_text(json.dumps({
            'season': 2026, 'week': 13, 'games': [self.game], 'players': [
                {'id': '1', 'game_id': '10', 'st': {'off_snp': 1, 'rec': known}},
                {'id': '2', 'game_id': '10', 'st': {'rec': 0}},
            ]
        }))

    def test_withdrawn_week_and_same_source_replay(self):
        self.save()
        grade, = grade_origins([self.origin], self.cache, 'b'*40, self.checked)
        self.assertEqual((grade['known'], grade['unknown'], grade['late'], grade['mae']), (1, 1, 1, 2))
        self.assertEqual(grade['outcome_source_sha256'], hashlib.sha256(self.week.read_bytes()).hexdigest())
        self.assertEqual(grade['outcome_source_blob'], git_blob(self.week.read_bytes()))
        self.assertEqual(grade_origins([self.origin], self.cache, 'b'*40, self.checked, [grade]), [grade])
        self.week.unlink()
        retained, = grade_origins([self.origin], self.cache, 'c'*40, self.checked, [grade])
        self.assertEqual(retained, grade | {'outcome_source_state': 'Previous verified weekly file retained'})
        # Another forecast revision for the same subject cannot inherit this grade.
        missing, = grade_origins([self.origin | {'revision': 'd'*40}], self.cache, 'c'*40, self.checked, [grade])
        self.assertEqual(missing['known'], 0)
        self.assertIsNone(missing['outcome_source_revision'])

    def test_revision_sensitivity_and_freeze(self):
        self.save(known=1)
        first, = grade_origins([self.origin], self.cache, 'b'*40, self.checked)
        self.save(known=2)
        revised, = grade_origins([self.origin], self.cache, 'c'*40, self.checked, [first])
        self.assertEqual((first['mae'], revised['mae']), (1, 0))
        self.assertNotEqual(first['outcome_source_blob'], revised['outcome_source_blob'])
        with self.assertRaisesRegex(ValueError, 'disagrees'):
            grade_origins([self.origin], self.cache, 'c'*40, self.checked, [first | {'eligible': 50}])

    def test_finality_and_kickoff_binding(self):
        self.save()
        with self.assertRaisesRegex(ValueError, 'kickoff'):
            grade_origins([self.origin], self.cache, 'b'*40, '2026-12-03T14:59Z')
        self.game['kickoff'] = '2026-12-03T17:00Z'
        self.save()
        shifted, = grade_origins([self.origin], self.cache, 'b'*40, self.checked)
        self.assertEqual(shifted['known'], 0)
        self.game['state'] = 'in'
        self.game['kickoff'] = self.kickoff
        self.save()
        ongoing, = grade_origins([self.origin], self.cache, 'b'*40, self.checked)
        self.assertEqual(ongoing['known'], 0)
