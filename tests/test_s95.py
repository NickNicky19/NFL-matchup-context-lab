from fractions import Fraction as F
from pathlib import Path
import unittest
import json
from lab.s95 import order,midpoint,side,PLAYER,LEAGUE,MARKET,MIX,SHRINK
from lab.s95_transfer import summarize

class TestReliability(unittest.TestCase):
    def test_exact_midpoint_and_neutral_ties(self):
        for x in (F(0),F(1,2),F(1),F(1,2)+F(1,10**21)):
            p=midpoint(x,F(1,2))
            self.assertEqual(sum(map(F,p)),1)
            self.assertEqual(side(x),side(F(p[2])))
        self.assertEqual(side(F(midpoint(F(3,4),F(1,4))[2])),None)
        with self.assertRaises(ValueError):
            midpoint(F(2),F(0))

    def test_precision_direction_and_one_athlete(self):
        def row(name,player,p):
            return dict(category="rec",case=name,line='3/2',event='one',athlete=player,
                        laws={PLAYER:midpoint(p,p),LEAGUE:midpoint(F(1),F(1))})
        rows=[row("a","a",F(3,4)),row("b","b",F(3,4)+F(1,10**20)),
              row("b2","b",F(1,2)),row("c","c",F(1,4))]
        own=order(rows,"complete-policy",PLAYER,"over","all")
        self.assertEqual(own,dict(members=['b','a'],eligible=2,board_abstain=1))
        self.assertEqual(order(rows,"fixed-side",PLAYER,"over","rec")["members"],["b","a","c"])

    def test_missing_scores_and_auc(self):
        result=summarize([(F(1,2),1),(F(1,2),0),(None,1),(F(0),None)])
        self.assertEqual((result['n'],result['auc'],result['half_neutral']['brier']),(2,.5,.25))

    def test_all_original_orders_and_grades(self):
        p=Path("reports/section95")
        issued=json.loads((p/'transfer.json').read_bytes())
        self.assertEqual(issued['orders_preserved'],54)
        a=json.loads((p/'market.json').read_bytes())
        baseline=json.loads((p.parent/'section94/market.json').read_bytes())
        def key(r):return r['category'],r['mode'],r['side'],r['method']
        archive={key(r):r for r in baseline['lists']}
        pooled={key(r):r for r in a['lists'] if not r['week']}
        for k,r in pooled.items():
            self.assertEqual(r['wins']+r['losses']+r['unknown']+r['dnp']+r['empty'],r['requested'])
            if r['method']==SHRINK:
                self.assertEqual(r['overlap'][PLAYER]['shared'],r['filled'])
            elif r['method']!=MIX:
                self.assertEqual([r['wins'],r['losses'],r['sweeps'],r['unknown'],r['dnp']],
                                 [archive[k][v] for v in ('wins','loss','sweeps','unknown','dnp')])
        for r in a['scores']:
            if r['method']==MARKET:
                self.assertAlmostEqual(r['delta'],0)
