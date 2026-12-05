from collections import defaultdict
import unittest
from lab.s81a_expanded import credits
from lab.s81a_expanded_scores import evaluate

class ExpandedCreditTests(unittest.TestCase):
    def test_individual_signed_carries_and_tied_max(self):
        amounts=[-3,0,6,-1,6,10]
        ledger={('g','A','qb'):{'longest_rush':[(i,i+100,v) for i,v in enumerate(amounts)]}}
        r=dict(event='g',team='A',gsis_id='qb',carry_sequence=[100,101,102,103,104],first_five_qualified=8,periods={'FULL':{'rush_att':6}},longest_rush=10,longest_rush_plays=[105])
        self.assertEqual(credits(ledger,r,'first_five')[:2],(8,6))
        self.assertEqual(credits(ledger,r,'longest_rush')[2],[(105,10)])
        ledger['g','A','qb']['longest_rush'].pop()
        r.update(periods={'FULL':{'rush_att':5}},longest_rush=6,longest_rush_plays=[102,104])
        self.assertEqual(credits(ledger,r,'longest_rush')[2],[(102,6),(104,6)])
    def test_maximum_without_qualifying_play_and_partial(self):
        ledger={('g','A','rb'):{'longest_rush':[],'longest_reception':[]}}
        r=dict(event='g',team='A',gsis_id='rb',periods={'FULL':{}},carry_sequence=[],first_five_qualified=None,longest_reception=None,longest_reception_plays=[])
        self.assertIsNone(credits(ledger,r,'longest_reception')[0])
        self.assertEqual(credits(ledger,r,'first_five'),(None,0,[],0))
    def test_later_future_mutation_leaves_previous_reference_intact(self):
        rows=[dict(position='QB',target='longest_rush',season=2026,week=i,event=str(i),team='A',person='P',state='known',value=v) for i,v in enumerate([1,3,5,7,9],1)]
        forecasts=[]
        x=evaluate(rows,forecasts)[0]
        rows[-1]["value"]=-5
        changed=[]
        evaluate(rows,changed)
        for term in ("personal_recent4","league","complete_policy"):
            self.assertEqual(forecasts[0][term],changed[0][term])
        self.assertEqual(x['personal_recent4']['mae'],5)
        self.assertEqual(x['league']['mae'],5)
