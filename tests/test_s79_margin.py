import unittest
from fractions import Fraction as F

from lab.s79_margin import KEY, cluster_summary, standardize, terms, workload


class FrozenMarginTests(unittest.TestCase):
    def test_exact_decomposition_and_directional_exception(self):
        margin, credit = terms(10.5, 8.49, 10.7, 9, 'under')
        self.assertEqual(margin, (F('2.01'), F('-.51'), F('1.5'), F('2.21')))
        self.assertEqual(credit,'raw_only_correct')
        other, _ = terms(10.5, 8.49, 10.7, 9,'over')
        self.assertEqual(tuple(-x for x in margin[:3]),other[:3])
        self.assertEqual(terms(10,10,9,8,'under')[1],'ties')

    def test_no_imputation_in_exhausted_stratum(self):
        rows=[dict(week=w,category='rec',status='wins') for w in (5,6)]
        result=standardize(rows,{(5,'rec'):(1,1),(6,'rec'):(2,4)})
        self.assertEqual(result['matched_for_standardization'],2)
        self.assertEqual(result['outside_selected_matched'],1)
        self.assertEqual(result['outside_selected_expected_wins'],1/3)
        self.assertEqual(result['same_week_category_expected_wins'],1.5)
        with self.assertRaises(ValueError):
            standardize(rows,{(5,'rec'):(0,1),(6,'rec'):(2,4)})

    def test_snap_scope_and_supported_boundaries(self):
        offer={k:k for k in KEY}
        offer['target_expected_snaps']=40
        key=tuple(offer[k] for k in KEY)
        h={key:{(20,'positive')}}
        self.assertEqual(workload(offer,'under',h),'0.50–<0.80')
        self.assertEqual(workload(dict(offer,role='unexpected'),'under',h),'unmatched role/event/identity')
        self.assertEqual(workload(offer,'dnp',h),'statistical DNP')
        h[key].add((21,'positive'))
        self.assertEqual(workload(offer,'under',h),'ambiguous participation')
        self.assertEqual(workload(offer,'under',{key:{(0,'nonoffensive')}}),'zero offensive snaps')

    def test_single_cluster_does_not_claim_an_interval(self):
        result=cluster_summary([dict(week=5,status='wins',credit='full_only_correct')],'week')
        self.assertIsNone(result['full_minus_raw_accuracy_interval'])
        self.assertIsNone(result['leave_one_out_hit_rate_range'])
