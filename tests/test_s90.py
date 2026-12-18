from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from lab.s90 import build,grade,compare,encoded,digest,summarize,base,forecast
from lab import s90_forward as f


def person(key,p=(1,3),d=(1,3),raw=3):
    row=dict(season=2026,week=16,game='g'+key,gsis=key,book='sleeper',category='rec',period='FULL',
             line=2.5,kickoff='2026-12-25T21:00Z',components=dict(player=p,defense=d))
    row['offer_id']=digest([2026,16,row['game'],key,'rec','FULL','sleeper',2.5])
    row['methods']={k:dict(over=p,side='under') for k in ('player','p50d50','p75d25')}
    row['methods']['raw']=dict(point=raw,rank_score=abs(raw-2.5),side=base.side(raw-2.5))
    return row


def packet():
    return dict(cases=[person('a'),person('b'),person('c',d=None)],week=16,season=2026,
                issued_at='2026-12-21T00:01Z')


class Weekly90(TestCase):
    def test_ties_pool_and_abstention(self):
        p=packet()
        g=build(p)['order']['rec']
        self.assertEqual(g['lists']['under/player'],sorted(g['common']))
        self.assertEqual(g['lists']['over/fixed'],sorted(g['common']))
        self.assertEqual(g['lists']['over/p50d50'],[])
        self.assertEqual(len(g['common']),2)
        p['cases'][0]['methods']['p50d50']['side']='over'
        with self.assertRaises(ValueError):build(p)

    def test_conflict_and_late(self):
        for attr,val in [('kickoff','2026-12-21T00:01Z'),('line',5.5),('book','dk'),('week',14)]:
            p=packet()
            p['cases'][0][attr]=val
            with self.assertRaises(ValueError):build(p)
        p=packet()
        p['cases'].append(p['cases'][0])
        with self.assertRaises(ValueError):build(p)

    def test_preserve_slots(self):
        p=packet()
        outcomes={r['offer_id']:v for r,v in zip(p['cases'],[('under',0),('dnp',None),('unresolved',None)])}
        plan=build(p)
        v=summarize(p,plan,outcomes)['categories']['rec']['under']['player']['six']
        self.assertEqual((v['win'],v['loss'],v['zero'],v['dnp'],v['empty']),(1,0,1,1,4))
        plan['order']['rec']['lists']['under/player'].reverse()
        with self.assertRaises(ValueError):summarize(p,plan,outcomes)

    def test_no_false_zero(self):
        with self.assertRaises(ValueError):grade([1],'over',{1:('unresolved',0)},{},6)
        with self.assertRaises(ValueError):grade([1],'over',{1:('under',3)},{1:dict(line=2.5)},6)

    def test_shared_unknown(self):
        rows={k:dict(game=k)for k in 'abc'}
        labels=dict(a=('under',0),b=('unknown',None),c=('under',1))
        d=compare(['a','b'],['a','c'],'under',labels,rows)
        self.assertEqual((d['shared_wins'],d['unknown_bounds'],d['net']),(1,[-1,0],-1))

    def test_private_before_public(self):
        p=packet()
        pub=dict(cohort_first_kickoff='2026-12-25T21:00Z',case_identity_sha256='a',case_count=3)
        with TemporaryDirectory() as tmp,patch.object(base,'public_issue',return_value=pub):
            root=Path(tmp)
            parent=root/'issue.json'
            parent.write_bytes(encoded(pub))
            f.attach(root,p,pub,parent,lambda:pub['cohort_first_kickoff'])
            self.assertFalse((root/f.ISSUE).exists())
            f.attach(root,p,pub,parent,lambda:'2026-12-21T00:02Z')
            doc=f.json.loads((root/f.ISSUE).read_bytes())
            self.assertTrue((root/'s90-orders.json.gz').exists())
            self.assertNotIn('cases',doc)
            self.assertEqual(doc['common'],2)
            f.attach(root,p,pub,parent,lambda:'2026-12-26T00:02Z')
            self.assertEqual((root/f.ISSUE).read_bytes(),encoded(doc))
            self.assertFalse(f.eligible(dict(season=2026,week=15)))
            self.assertFalse(f.eligible(dict(season=2027,week=16)))
