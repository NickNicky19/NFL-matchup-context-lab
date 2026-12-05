import unittest
from decimal import Decimal

from lab.s81a_qa import check_chart, sequence_check


class AddendumReferenceTests(unittest.TestCase):
    def test_signed_first_five_include_each_credited_attempt_in_original_order(self):
        source = [(i,i*10,v) for i,v in enumerate([-2,0,3,7,-1,45])]
        r=dict(target='first_five',state='known',opportunities=6,partial=7,value=7,
               plays=[[play,yards] for _,play,yards in source[:5]])
        self.assertTrue(sequence_check(r,list(reversed(source))))
        with self.assertRaisesRegex(ValueError,'signed first-five'):
            sequence_check(dict(r,value=9),source)

    def test_zero_maximum_requires_an_actual_opportunity(self):
        r=dict(target='longest_reception',state='undefined',opportunities=0,value=None,plays=[])
        sequence_check(r,[])
        with self.assertRaisesRegex(ValueError,'maximum'):
            sequence_check(dict(r,value=0),[])
        sequence_check(dict(r,state='known',value=0,opportunities=1,plays=[[91,0]]),[(9,91,0)])

    def test_negative_penalty_creates_correct_lower_bound(self):
        r=dict(components={'declared':(0,1,'blocked mapping')},missing=['declared'],score=None,
               score_bounds=['-1.00','0.00'])
        check_chart(r,{'declared':Decimal('-1')})
        with self.assertRaisesRegex(ValueError,'envelope'):
            check_chart(dict(r,score_bounds=['0.00','1.00']),{'declared':Decimal('-1')})
