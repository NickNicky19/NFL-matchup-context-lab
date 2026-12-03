from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from lab.statistical_grades import event_status, score, show
from lab.statistical_shadow import MODELS
from lab.environment_io import sha
from lab.release import encoded, validate_pack


class ProspectiveGrades(unittest.TestCase):
    def setUp(self):
        self.case=dict(game='2026_13_A_B',espn='101',player='gs-1',team='A',opponent='B',kickoff='2026-12-05T18:00Z',
                       position='WR',category='receptions',threshold=3.5,over=dict(zip(MODELS,(.4,.6,.5))))
        self.source={('2026_13_A_B','gs-1','A'):dict(position='WR',targets=2,receptions=0)}
        self.game=dict(home='B',away='A',kickoff=self.case['kickoff'],state='post',completed=True,detail='Final')
        self.batch=SimpleNamespace(games={'101':self.game},receipt={'source_committed_at':'2026-12-05T21:30Z'})
        self.seen='2026-12-06T06:00Z'

    def grade(self,cases=None,actuals=None,data=None):
        cases=cases if cases is not None else [self.case]
        return score(cases,self.source if actuals is None else actuals,[self.batch] if data is None else data,
                     self.seen,expected_hash=sha(encoded(cases)))

    def test_zero_requires_positive_use_and_independent_final(self):
        rows,keys,status=self.grade()
        self.assertEqual((rows[0]['graded'],rows[0]['verified_zeros'],len(keys),status),(1,1,1,{'known':1}))
        self.assertAlmostEqual(rows[0]['player_brier'],.36)
        self.assertAlmostEqual(rows[0]['player_minus_role_brier'],.2)
        self.source[next(iter(self.source))]['targets']=0
        rows,keys,status=self.grade()
        self.assertEqual((rows[0]['graded'],keys,status),(0,[],{'offensive participation unresolved':1}))

    def test_early_missing_cancelled_rescheduled_and_wrong_team(self):
        self.assertEqual(event_status(self.case,[self.batch],'2026-12-05T19:00Z'),'Awaiting post-final statistical revision')
        for change in [dict(detail='postponed'),dict(completed=False),dict(away='C'),dict(home='A',away='B'),dict(kickoff='2026-12-05T19:00Z')]:
            b=SimpleNamespace(games={'101':dict(self.game,**change)},receipt=self.batch.receipt)
            rows,keys,states=self.grade(data=[self.batch,b])
            self.assertFalse(keys)
            self.assertIsNone(rows[0]['player_brier'])
        self.assertEqual(self.grade(actuals={})[2],{'missing player-game':1})

    def test_corrected_actual_and_support_abstention_have_separate_counts(self):
        other=dict(self.case,player='gs-2',over={})
        actuals=deepcopy(self.source)
        actuals[('2026_13_A_B','gs-2','A')]=dict(position='WR',targets=7,receptions=5)
        original,keys,_=self.grade(cases=[self.case,other],actuals=actuals)
        actuals[('2026_13_A_B','gs-1','A')].update(targets=6,receptions=4)
        corrected,updated,_=self.grade(cases=[self.case,other],actuals=actuals)
        r=corrected[0]
        self.assertEqual((r['known_outcomes'],r['graded'],r['support_abstentions']),(2,1,1))
        self.assertEqual(keys,updated)
        self.assertAlmostEqual(r['player_brier'],.16)
        self.assertAlmostEqual(original[0]['player_brier'],.36)

    def test_untouched_case_bytes_and_unknown_grade_export(self):
        with self.assertRaisesRegex(ValueError,'original|committed'):
            score([dict(self.case,player='altered')],self.source,[self.batch],self.seen,expected_hash=sha(encoded([self.case])))
        rows,_,_=self.grade(data=[])
        with TemporaryDirectory() as d:
            path=Path(d)/'site'
            for attempt in range(2):
                show(path,{},rows,'Awaiting finals',self.seen,'test')
            self.assertEqual(validate_pack(path/'index.json')['datasets'][0]['row_count'],1)
            self.assertIsNone(json.loads((path/'grades.json').read_bytes())[0]['neutral_brier'])
