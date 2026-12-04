from dataclasses import replace
from fractions import Fraction as F
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

import numpy as np

from lab.s77_windows import put
from lab.s79_residual import (CATEGORY, LOCAL, PERSON, PRIMARY, ROBUST, BLEND, Donor, ResidualBank, earlier_hits,
                              resolve_donors, donor_record, read_donors)
from lab.s79_residual_scores import binary_auc, exact_rank, summarize


def donors():
    return [Donor(2026,5,f'game{i//4}',f'p{i}','rec','WR','H',F(2),F(i%5),F(40),F(i%2)) for i in range(20)]


def forecast(bank,**kwargs):
    return bank.forecast(**(dict(season=2026,week=6,person='p1',role='WR',raw=F(2),line=F(3,2),snaps=F(40),p075=F(1,7))|kwargs))


class ResidualContracts(unittest.TestCase):
    def test_exact_transport_half_tie_and_uniform_smoothing(self):
        self.assertEqual(earlier_hits([F(-2),F(0),F(0),F(3)],0),2)
        ds=donors()
        bank=ResidualBank(ds)
        laws,stats=forecast(bank)
        self.assertEqual(stats['games'],5)
        self.assertEqual(laws[CATEGORY],(F(13,22),2))
        self.assertEqual(laws[LOCAL][0],(12+16*F(13,22))/36)
        self.assertEqual(laws[PRIMARY][0],F(1,4)+laws[LOCAL][0]/2)
        self.assertEqual(laws[PERSON][0],8*laws[LOCAL][0]/9)
        self.assertEqual(laws[ROBUST],(F(13,22),2))
        self.assertEqual(laws[BLEND][0],(3*laws[PRIMARY][0]+F(1,7))/4)
        # Independent brute integration for a signed residual with an exact boundary.
        for line in (F(1,2),F(3,2),F(5,2),F(7,2)):
            expected=sum(max(F(0),min(F(1),(d.error+bank.band-line+2)/(2*bank.band))) for d in ds)
            self.assertEqual(forecast(bank,line=line)[0][ROBUST][0],(expected+1)/22)

    def test_support_order_and_chronology(self):
        ds=donors()
        self.assertEqual(forecast(ResidualBank(ds[::-1])),forecast(ResidualBank(ds)))
        self.assertFalse(forecast(ResidualBank(ds[:-1]))[0])
        self.assertFalse(forecast(ResidualBank([replace(d,game='same') for d in ds]))[0])
        self.assertFalse(forecast(ResidualBank(ds),raw=None)[0])
        with self.assertRaises(ValueError):
            forecast(ResidualBank(ds),week=5)
        with self.assertRaises(ValueError):
            forecast(ResidualBank(ds),season=2025)
        with self.assertRaises(ValueError):
            ResidualBank([*ds,ds[0]])
        with self.assertRaises(ValueError):
            ResidualBank([ds[0],replace(ds[1],category='rush_yd')])
        dist,info=forecast(ResidualBank(ds),snaps=None)
        self.assertEqual(info['local_n'],0)
        self.assertEqual(dist[LOCAL],dist[CATEGORY])
        self.assertNotIn(BLEND,forecast(ResidualBank(ds),p075=None)[0])

    def test_donor_ledger_is_exact_and_presence_explicit(self):
        r=dict(season=2026,week=5,case_id='a',game='g',person='p',category='rec',team='M',opponent='N',role='RB',
               target_expected_snaps=30,literal_provider=1.5,line=1.5)
        g=dict(actual=0,offensive_appearance=True,source_state='qualified offensive appearance')
        rows=[r,dict(r,case_id='b',line=2.5)]
        ds,states=resolve_donors(rows,{'a':g,'b':g})
        self.assertEqual(len(ds),1)
        self.assertEqual(ds[0].actual,0)
        self.assertEqual(ds[0].prevalence,0)
        self.assertEqual(states['accepted'],1)
        _,states=resolve_donors(rows,{'a':g,'b':dict(g,actual=None,offensive_appearance=False,source_state='unresolved')})
        self.assertEqual(states['conflicting_group'],1)
        _,states=resolve_donors([r,dict(r,case_id='b',literal_provider=2)],{'a':g,'b':g})
        self.assertEqual(states['conflicting_group'],1)
        with TemporaryDirectory() as temp:
            path=Path(temp)/'donors.gz'
            put(path,[donor_record(d) for d in ds])
            self.assertEqual(list(read_donors(path)),ds)

    def test_rank_and_zero_mass(self):
        r=dict(category='rec',line=1.5,scaled_gap=.02)
        tiny=F(1,2)+F(1,10**30)
        self.assertEqual(exact_rank(r,PRIMARY,tiny,F(1)),('over',tiny))
        self.assertIsNone(exact_rank(r,PRIMARY,F(1,2),None))
        self.assertEqual(exact_rank(r,'saved-website',None,F(2)),('over',F(1,50)))
        self.assertEqual(exact_rank(r,'saved-raw',None,F(2)),('over',F(5,12)))
        r.update(season=2026,week=5,game='g',person='x',actual=1,qualified=True,state='under',
                 ranks={'p':('over',F(1))},laws={'p':(F(1),None)})
        score=summarize([r],'p')
        self.assertEqual(score['log_loss_state'],'infinite')
        self.assertIsNone(score['log_loss'])
        self.assertEqual(score['brier'],1)
        self.assertEqual(binary_auc(np.array([.5,.5,.75]),np.array([1,0,1])),.75)

    def test_week_frozen_before_target_actual(self):
        # Model has no observed-target argument. Future populations can expand only for the next origin.
        ds=donors()
        base=forecast(ResidualBank(ds))
        for mutated in [replace(d,week=6,game='late'+d.game,actual=F(999)) for d in ds]:
            with self.assertRaises(ValueError):
                forecast(ResidualBank([*ds,mutated]))
        self.assertEqual(base,forecast(ResidualBank(ds)))


if __name__=='__main__':
    unittest.main()
