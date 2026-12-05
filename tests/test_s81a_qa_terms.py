import unittest
from fractions import Fraction

from lab.s81a_qa_board import board


class IndependentTermClockTests(unittest.TestCase):
    def raw(self, side, line, stamp):
        return dict(week=3,scheduled_kickoff='2026-09-27T17:00:00+00:00',event='A_B',athlete='GS-1',category='rec',
                    variant='standard',side=side,line=line,quote_at=stamp,actual=4,position='WR')

    def test_hypothetical_weekly_origin_uses_exact_clock_and_recency(self):
        at='2026-09-27T16:30:00+00:00'
        values=[self.raw('under','4.5',at),self.raw('over','4.5',at),self.raw('over','5.5','2026-09-27T16:30:01+00:00')]
        _,cases=board(values)
        self.assertEqual(list(cases),[(3,'A_B','GS-1','rec',Fraction(9,2))])
        self.assertFalse(board([values[0],self.raw('over','4.5','2026-09-26T16:29:59+00:00')])[1])

    def test_conflicting_latest_threshold_fails_cleanly(self):
        stamp='2026-09-27T16:00:00+00:00'
        items=[self.raw('over','2.5',stamp),self.raw('over','3.5',stamp),self.raw('under','2.5',stamp)]
        self.assertFalse(board(items)[1])
        self.assertFalse(board(list(reversed(items)))[1])
