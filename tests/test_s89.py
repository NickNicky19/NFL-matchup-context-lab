import unittest
from lab import s89_forward as forward, s89_panel as panel, s89_score as score


def row(i,raw,full):
    return dict(id=str(i),athlete=str(i),line=4.5,raw=raw,full=full,half=full,event=str(i),week=8)


class Balanced(unittest.TestCase):
    def test_ties_and_order(self):
        a=[row(2,4.4,5),row(1,4.40,5),row(3,6,4),row(4,None,6),row(5,4.5,4.5)]
        self.assertEqual(panel.select(a,'over','raw'),['3'])
        self.assertEqual(panel.select(a,'over','raw',True),['2','1'])
        self.assertEqual(panel.select(a,'under','raw'),['2','1'])
        self.assertEqual(panel.select(a,'under','raw',True),['3'])
        with self.assertRaises(ValueError):panel.select(a+a,'over','half')

    def test_outcomes(self):
        for y,state,result in [(0,'known','win'),(None,'statistical DNP','dnp'),(None,'unresolved','unknown'),(4,'known','push')]:
            self.assertEqual(score.grade({'line':4},dict(y=y,state=state),'under'),result)
        with self.assertRaises(ValueError):score.grade({'line':4},dict(y=0,state='unresolved'),'under')
        with self.assertRaises(ValueError):score.grade({'line':4},dict(y=None,state='known'),'under')

    def test_common_selections_cancel(self):
        r={i:row(i,1,1) for i in range(3)}
        a=score.contrast([0,1],[0,2],r,{0:'win',1:'unknown',2:'win'})
        self.assertEqual((a['net'],a['shared'],a['unknown_max']),(-1,1,0))
        self.assertEqual(a['week_n'],10)
        self.assertEqual(a['adjusted_p'],1)

    def test_coverage(self):
        r={i:row(i,1,1) for i in range(3)}
        v=score.tally([0,1,2],6,r,{i:dict(y=0 if not i else None) for i in r},{0:'win',1:'dnp',2:'unknown'})
        self.assertEqual((v['rate'],v['confirmed'],v['upper'],v['zero']),(1,1/6,2/6,1))

    def test_slate(self):
        for t in [(2026,15),(2027,1),(2026,19)]:self.assertFalse(forward.supported(*t))
        self.assertTrue(forward.supported(2026,16))
        with self.assertRaises(ValueError):
            forward.plan(dict(week=15,season=2026),{},dict(week=16,season=2026))

    def test_future_missing_slots(self):
        r=forward.aggregate({'orders':{'rec/under/full/own':['a','b','c']}},
             {'cases':[dict(id=k,line=2.5)for k in 'abc']},
             dict(a=dict(actual=0,state='KNOWN'),b=dict(actual=None,state='DNP'),c=dict(actual=None,state='UNRESOLVED')))
        self.assertEqual(next(iter(r.values())),dict(requested=6,filled=3,unfilled=3,WIN=1,LOSS=0,PUSH=0,DNP=1,UNKNOWN=1))

    def test_reconcile(self):
        q=panel.read(panel.REPORT/'scorecard.json')
        self.assertEqual(q['terms'],sum(q['states'].values()))
        self.assertEqual(q['common'],4648)
        for c in panel.CATS:
            for s in panel.SIDES:
                v=q['categories'][c][s]
                for k,b in v['six'].items():
                    self.assertEqual(b['requested'],60)
                    self.assertEqual(b['win'],sum(x['win']for x in b['weekly'].values()))
                    self.assertEqual(b['win']+b['loss']+b['push']+b['dnp']+b['unknown']+b['unfilled'],60)
                self.assertEqual(v['six']['full'],v['six']['fixed_full'])
