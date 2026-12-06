"""Check chronology, unknown-credit denominators and current-event observation binding."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import unittest

from lab import s84_punt as p


def history():
    rows=[]
    for week,value in enumerate((0,3,6),1):
        rows.extend([dict(event=f'2026_{week:02d}_A_B',season=2026,week=week,team='A',opponent='B',actual=value),
                     dict(event=f'2026_{week:02d}_C_D',season=2026,week=week,team='C',opponent='D',actual=value+3)])
    return rows


class PuntOutlookTests(unittest.TestCase):
    def test_zero_credit_has_opportunity_support_unknown_does_not(self):
        rows=history()
        result=p.estimate(rows,'A','D')
        self.assertEqual(result['offense_known'],3)
        self.assertEqual(Fraction(*result['expected_fraction']),Fraction(9,2))
        rows[0]['actual']=None
        result=p.estimate(rows,'A','D')
        self.assertFalse(result['supported'])
        self.assertEqual(result['offense_unknown'],1)
        self.assertEqual(result['offense_known'],2)

    def test_later_rows_cannot_change_earlier_prediction(self):
        rows=history()
        before=p.estimate(rows,'A','D')
        for week in (13,14):
            rows.append(dict(event=f'2026_{week:02d}_A_D',season=2026,week=week,team='A',opponent='D',actual=200))
        self.assertEqual(before,p.estimate(rows,'A','D'))
        self.assertEqual(before,p.estimate(list(reversed(rows)),'A','D'))

    def test_duplicate_and_misassigned_week_rejected(self):
        rows=history()
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            p.estimate(rows+[rows[0]],'A','D')
        rows[0]=dict(rows[0],week=2)
        with self.assertRaisesRegex(ValueError,'identity'):
            p.estimate(rows,'A','D')

    def test_fractional_and_negative_team_counts_rejected(self):
        for v in (-1,1.5,True):
            rows=history();rows[0]['actual']=v
            with self.assertRaisesRegex(ValueError,'count'):
                p.estimate(rows,'A','D')

    def scoreboard(self):
        source={'season':{'year':2026},'week':{'number':13},'events':[{
            'id':'e1','date':'2026-12-06T18:00Z','status':{'type':{'state':'pre','completed':False}},
            'competitions':[{'competitors':[{'team':{'abbreviation':'BUF'}},{'team':{'abbreviation':'NE'}}]}]}]}
        raw=p.encoded(source)
        receipt=dict(url=p.URL,status=200,bytes=len(raw),sha256=sha256(raw).hexdigest(),
                     started_utc='2026-12-06T12:00Z',observed_utc='2026-12-06T12:00:01Z')
        games=[dict(espn='e1',teams=['BUF','NE'],kickoff='2026-12-06T18:00Z')]
        return source,raw,receipt,games

    def test_wrong_source_week_and_unauthenticated_capture_rejected(self):
        source,raw,receipt,games=self.scoreboard()
        p.scoreboard(raw,receipt,games)
        with self.assertRaisesRegex(ValueError,'Unbound'):
            p.scoreboard(raw+b' ',receipt,games)
        source['week']['number']=14
        raw=p.encoded(source);receipt.update(bytes=len(raw),sha256=sha256(raw).hexdigest())
        with self.assertRaisesRegex(ValueError,'season/week'):
            p.scoreboard(raw,receipt,games)

    def test_changed_kickoff_or_team_cannot_reuse_current_status(self):
        source,raw,receipt,games=self.scoreboard()
        for key,value in [('kickoff','2026-12-06T21:00Z'),('teams',['BUF','NYJ'])]:
            altered=deepcopy(games);altered[0][key]=value
            with self.assertRaisesRegex(ValueError,'identity or kickoff'):
                p.scoreboard(raw,receipt,altered)


if __name__=='__main__':
    unittest.main()
