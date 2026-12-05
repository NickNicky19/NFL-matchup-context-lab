import unittest
from fractions import Fraction as F
from lab.s80_policy import Value
from lab.s81_saved import checked_law,coherence,model_value,freeze_order,matches
from lab.s81_saved_scores import label,probability,selection_pair,brier_pair


def native_row(cid,athlete,literal,issued,line=4.5):
    return dict(case_id=cid,athlete=athlete,week=9,game="g9",category="rec",position="WR",
                literal=literal,issued=issued,line=line,scale=1.,lean_margin=.1)


class SavedComparisons(unittest.TestCase):
    def test_binary_contract_and_coherence(self):
        self.assertEqual(checked_law([.75,0,.25]),F(1,4))
        with self.assertRaises(ValueError):checked_law([.7,.05,.25])
        got=coherence([('a',2.5,F(7,10)),('a',3.5,F(8,10)),('b',3.5,F(4,10)),('b',3.5,F(1,5))])
        self.assertEqual((got['groups'],got['adjacent_distinct_threshold_pairs'],got['monotonicity_violations'],
                          got['repeated_threshold_conflicts']), (2,1,1,1))

    def test_source_role_clock(self):
        c=dict(week=9,feature_week=8,origin='9/COMMON/rev/ORIGINAL_INPUT',pos='WR',team='MIN',opp='CHI',gsis='aa')
        o=dict(gsis='aa',role='WR',team='MIN',opponent='CHI')
        self.assertTrue(matches(c,o))
        self.assertFalse(matches(c,dict(o,gsis='bb')))
        self.assertFalse(matches(c,dict(o,opponent='DET')))
        for k in ('feature_week','last_feature_week'):
            with self.assertRaisesRegex(ValueError,'week'):matches(dict(c,**{k:9}),o)
        with self.assertRaisesRegex(ValueError,'origin'):matches(dict(c,origin='9/H2/rev/ORIGINAL_INPUT'),o)

    def test_fallback_and_partial_missing_use(self):
        r=native_row('i','a',4,5)
        vals={'C-direct':{},'contracted-residual':{},'earlier-prevalence':{'i':Value(probability=F(2,3))},'neutral':{}}
        self.assertEqual(model_value(r,'C-direct',vals,'full-fallback')[1],'earlier-prevalence')
        self.assertEqual(model_value(dict(r,category='rec_yd'),'C-direct',vals,'full-fallback'),(None,None))
        self.assertEqual(model_value(r,'C-direct',vals,'common-supported'),(None,None))
        g=dict(statistical_side='under',actual=0,offensive_appearance=False,source_state='unconfirmed')
        self.assertEqual(label(g,r),'unconfirmed')
        self.assertEqual(label(dict(g,offensive_appearance=True,source_state='qualified offensive appearance'),r),'under')
        with self.assertRaises(ValueError):label(dict(g,statistical_side='over'),r)

    def test_fixed_side_and_complete_athlete_and_future_mutation(self):
        rows=[native_row('i1','a',4,5),native_row('i2','b',5,6),native_row('i3','a',6,7)]
        values={r['case_id']:Value(probability=p) for r,p in zip(rows,[F(1,4),F(4,5),F(3,4)])}
        native={r['case_id']:Value(point=F(r['issued'])) for r in rows}
        a,_=freeze_order(rows,'C-direct',values,native,'ranking-only')
        self.assertEqual(a['all','over'],[('i2','over'),('i3','over')])
        b,_=freeze_order(rows,'C-direct',values,native,'complete-policy')
        self.assertEqual(b['all','under'],[('i1','under')])
        changed=[dict(r,actual=9000) for r in rows]
        self.assertEqual(a,freeze_order(changed,'C-direct',values,native,'ranking-only')[0])

    def test_missingness_shared_unknown_infinite_and_pair(self):
        row=native_row('i','a',4,5)
        vals={'i':Value(probability=F(1))}
        s,_=probability([row],'m',vals,{'i':'m'},{'i':'under'})
        self.assertEqual((s['brier'],s['log_loss_state'],s['zero_mass'],s['log_loss']),(1.,'infinite',1,None))
        a=[[('i','over')],[],[],[]]
        pair=selection_pair(a,a,{'i':'unknown'},{'i':row},10)
        self.assertEqual((pair['requested'],pair['net_unknown_bounds'],pair['overlap']), (24,[0,0],1))
        v=brier_pair([row],'a','b',{'a':vals,'b':{'i':Value(probability=F(1,2))}},{'i':'over'},10)
        self.assertEqual(v['delta'],-.25)
        self.assertEqual(v['week_interval'],[-.25,-.25])
