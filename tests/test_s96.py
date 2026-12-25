"""No third-party cases required. Exact prices and clocks on constructed terms."""
from copy import deepcopy
from fractions import Fraction as F
import json
import unittest

from lab import s96 as s


def sample(seconds=0):
    from datetime import datetime, timezone, timedelta
    cut = datetime(2026, 9, 20, 16, 30, tzinfo=timezone.utc)
    t = (cut-timedelta(seconds=seconds)).isoformat()
    r = {key:'test' for key in s.KEY}
    r.update(case='test',line='5/2',law_threshold='5/2',cutoff=cut.isoformat(),
             frame=s.rules.WEEKLY, book='draftkings',variant='over-under',
             scheduled_kickoff=(cut+timedelta(hours=1)).isoformat(),
             observations={side:dict(price_american=price,quote_at=t)
                           for side,price in [('over',-150),('under',100)]})
    r['laws']={s.MIX:['3/10','0','7/10'],
               s.MARKET:s.rules.paired_probability(r['book'],F('5/2'),r['observations'])}
    return r


class TestPriceReview(unittest.TestCase):
    def test_fresh(self):
        self.assertEqual(s.stage(sample(3600),'over'),'qualifies')
        self.assertEqual(s.stage(sample(3601),'over'),'older')
        with self.assertRaises(ValueError):
            s.stage(sample(-1),'over')
        self.assertEqual(s.stage(sample(),'under'),'other_direction_or_tie')

    def test_price_boundary(self):
        r=sample()
        # Exactly 60% implied. One part in 10^18 cannot be dropped.
        r['laws'][s.MIX]=['2/5','0','3/5']
        self.assertEqual(s.stage(r,'over'),'below_or_equal_price')
        x=F(3,5)+F(1,10**18)
        r['laws'][s.MIX]=[1-x,0,x]
        self.assertEqual(s.stage(r,'over'),'qualifies')
        r['laws'][s.MIX]=[x,0,1-x]
        self.assertEqual(s.stage(r,'under'),'no_market_majority')

    def test_incompatible(self):
        for k in ['quote_at','price_american']:
            r=sample()
            r['observations']['under'][k]=99 if k=='price_american' else sample(1)['cutoff'].replace('16:30','16:29')
            with self.assertRaises(ValueError):
                s.stage(r,'over')
        for k,v in [('line','3/2'),('book','unknown')]:
            r=sample()
            r[k]=v
            with self.assertRaises(ValueError):
                s.stage(r,'over')

    def test_price_movement(self):
        r=sample(10)
        later=deepcopy(r)
        later['frame']=s.rules.CLOCK
        later['cutoff']='2026-09-20T16:31:00+00:00'
        self.assertEqual(s.change(r,later,'over'),'no_later_snapshot')
        later['observations']=sample(5)['observations']
        self.assertEqual(s.change(r,later,'over'),'flat')
        later['line']=later['law_threshold']='7/2'
        self.assertEqual(s.change(r,later,'over'),'different_line')
        for k in ('athlete','event','period','book','team','opponent','category'):
            other=dict(later,**{k:'different'})
            with self.assertRaises(ValueError):
                s.change(r,other,'over')

    def test_published_aggregate(self):
        root=s.ROOT/'reports/section96'
        result=json.loads((root/'screen.json').read_bytes())
        self.assertEqual(s.digest((root/'design.md').read_bytes()),result['design'])
        for x in result['scores']:
            self.assertEqual(x['requested'],x['lists']*6)
            self.assertEqual(x['filled']+x['empty'],x['requested'])
            self.assertEqual(x['wins']+x['losses']+x['unknown']+x['dnp'],x['filled'])
            self.assertEqual(sum(x['movement'].values()),x['filled'])
            parts=[y for y in result['composition'] if all(y[k]==x[k] for k in ('arm','side','week'))]
            for k in ('filled','wins','losses','dnp','unknown'):
                self.assertEqual(sum(y[k] for y in parts),x[k])
        for x in result['paired']:
            self.assertEqual(sum(x['week_net'].values()),x['net'])
            self.assertTrue(x['lower']<=x['net']<=x['upper'])


class TestSample(unittest.TestCase):
    def test_structural_only(self):
        from lab.s96_sample import audit
        t='2026-12-12T17:01:01.000000001Z'
        x=dict(id='a',event_id='synthetic',league='nfl',market_type='player_test',
               sportsbook='draftkings',player_id='p',player_name='test',home_team='h',away_team='a',
               timestamp=t,price_updated_at=t,event_start_time='2026-12-12T18:00:00Z',
               line=2.5,odds_american=-105,is_live=False,is_main_line=True,is_alternate_line=False,
               selection='Over',selection_type='over')
        def run(**updates):
            y=dict(x,id='b',selection='Under',selection_type='under')
            y.update(updates)
            b=json.dumps(dict(data=[x,y])).encode()
            return audit(b,dict(research_rights_checked=True,started='2026-12-12T17:05:00Z',
                                received='2026-12-12T17:05:01Z',period='full_game',book='draftkings',
                                season_type='regular',event_id='synthetic',market_type='player_test',sha256=s.digest(b)))
        self.assertEqual(run()['admitted'],0)
        self.assertEqual(run()['candidate_groups'],{'structural_match':1})
        for kw in (dict(line=3.5),dict(timestamp=t.replace('001Z','002Z')),dict(player_id=None),
                   dict(is_live=True),dict(market_segment='1st_half'),dict(sportsbook='fanduel'),
                   dict(event_start_time='2026-12-12T17:05:01Z'),dict(price_updated_at=None)):
            self.assertNotIn('structural_match',run(**kw)['candidate_groups'])
        with self.assertRaises(ValueError):
            run(id='a')
