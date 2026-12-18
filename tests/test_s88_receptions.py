from unittest import TestCase
from lab.s88_receptions import REPORT, REG, read, design, features, keep, verify_readback, instant, sha
from lab.s88_review import grade, score


def offer(key, game, line=4.5, book='A', point=4.1):
    return dict(id=key, week=7, athlete=key, event=game, position='WR', book=book, line=line,
                full=point, raw=5, targets=4, prior_sum=13, side=None, rank=None)


class Comparisons(TestCase):
    def setUp(self):
        self.p=[offer('a',1),offer('b',1),offer('c',2),offer('d',3,book='B'),
                offer('e',4,line=5.5),offer('f',5,point=5),offer('g',6,point=4.5)]
        self.p[0].update(rank=2,side='under')

    def test_explicit_sides_and_held_order(self):
        g=design(self.p)['under']
        self.assertEqual(g['peers']['a']['exact'],['c'])
        self.assertEqual(g['peers']['a']['broad'],['c','e'])
        self.assertEqual(g['pools']['full_raw'],list('eabcd'))
        self.assertEqual(g['pools']['raw_raw'],['e'])
        self.assertTrue(keep(self.p[0]))
        for x in (None,12,9):
            self.assertFalse(keep(dict(self.p[0],prior_sum=x)))

    def test_score_rejects_substitution(self):
        c={r['id']:dict(y=0,state='known') for r in self.p}
        c['c']=dict(y=None,state='unknown')
        g=design(self.p)
        s=score({7:self.p},{7:g},c)['under']['first_six_match']['exact']
        self.assertEqual(s['difference'],1)
        self.assertEqual(s['unresolved_bounds'],[0,1])
        g['under']['peers']['a']['exact']=['b']
        with self.assertRaises(ValueError):
            score({7:self.p},{7:g},c)

    def test_no_implicit_zero(self):
        for x,state,expect in [(0,'known','win'),(None,'unknown','unknown'),(None,'dnp','dnp'),(4,'known','push')]:
            self.assertEqual(grade(dict(line=4),dict(y=x,state=state),'under'),expect)
        with self.assertRaises(ValueError):
            grade(dict(line=4),dict(y=0,state='unknown'),'under')

    def test_eligibility_clock(self):
        p=dict(proj=dict(rec_tgt=4,_presence=dict(present_fields=['rec_tgt'],invalid_fields=[],
                                                 original_components=dict(rec_tgt=4))))
        for logs in ([7],[8],[6,6]):
            with self.assertRaises(ValueError):
                features(dict(p,log=[dict(w=w) for w in logs]),7)
        self.assertEqual(features(dict(p,log=[]),7),(4,None))

    def test_readbacks(self):
        self.assertEqual(sha((REPORT/'registration.json').read_bytes()),REG)
        d=read(REPORT/'w15-issue.json')
        proof=read(REPORT/'w15-readback.json')
        t=instant(d['issued'])
        verify_readback(REPORT/'w15-issue.json',proof,t,instant(d['first_kickoff']))
        with self.assertRaises(ValueError):
            verify_readback(REPORT/'w15-issue.json',proof,t,t)
