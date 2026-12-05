import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from lab.s81a_capture import decision_quote, private_edition, venue_name, publish_coverage, exact_line_law, exact_statistical_result


class PrizePicksCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.body=b'original test evidence'
        self.rec=dict(source_sha256=hashlib.sha256(self.body).hexdigest(),event='g',entity='p',team='a',opponent='b',target='QB longest rush',
                      period='full',source_revision='original/r1',observed_at='2026-12-05T12:00:00Z',kickoff='2026-12-06T18:00:00Z',
                      venue='PrizePicks',line='13.50',sides=['More'],variant='special',native_offer='native-1',
                      source_published_at='2026-12-05T11:59:00Z',rule_edition='native-rule',
                      qualified_origin='2026-12-05T11:59:00Z',witness_at='2026-12-05T12:01:00Z',reviewed_class='witnessed')
    def test_offer_clock_and_variant(self):
        c='2026-12-05T13:00:00Z'
        self.assertIsNotNone(decision_quote([self.rec],self.rec,'More',c))
        self.assertIsNone(decision_quote([self.rec],self.rec,'Less',c))
        self.assertIsNone(decision_quote([self.rec],self.rec,'More','2026-12-05T12:00:00Z'))
        self.assertIsNone(decision_quote([self.rec],dict(self.rec,variant='standard'),'More',c))
        self.assertIsNone(decision_quote([self.rec],dict(self.rec,team='z'),'More',c))
        self.assertIsNone(decision_quote([self.rec],self.rec,'More',self.rec['kickoff']))
    def test_same_origin_conflicts_and_recovered_scope(self):
        cutoff='2026-12-05T13:00:00Z'
        self.assertIsNone(decision_quote([self.rec,dict(self.rec,line='14.5')],self.rec,'More',cutoff))
        late=dict(self.rec,observed_at='2026-12-09T12:00:00Z',reviewed_class='recovered')
        self.assertEqual(decision_quote([late],late,'More',cutoff)['reviewed_class'],'recovered')
    def test_qualified_archive_supplies_scoped_identity(self):
        cutoff='2026-12-05T13:00:00Z'
        recovered=dict(self.rec, native_offer=None, supplier='a', supplier_offer='17', reviewed_class='recovered')
        self.assertEqual(decision_quote([recovered], self.rec, 'More', cutoff), recovered)
        for change in [dict(supplier=None),dict(supplier_offer=None),dict(reviewed_class='witnessed')]:
            self.assertIsNone(decision_quote([dict(recovered,**change)], self.rec, 'More', cutoff))
        self.assertIsNone(decision_quote([recovered,dict(recovered,supplier='b')], self.rec, 'More', cutoff))

    def test_separate_editions_and_corrections(self):
        x=private_edition(self.root,'offer',self.rec,self.body)
        self.assertEqual(x,private_edition(self.root,'offer',self.rec,self.body))
        settlement=dict(self.rec,offer_edition_sha256=x,native_entry='example',state='Reboot',side='More')
        private_edition(self.root,'settlement',settlement,self.body)
        with self.assertRaises(ValueError):private_edition(self.root,'settlement',dict(settlement,side='Less'),self.body)
        for actual in ('13.50','13.40'):
            private_edition(self.root,'statistic',dict(self.rec,actual=actual,state='known'),self.body)
        self.assertEqual(len(list((self.root/'statistic').glob('*'))),2)
        self.assertEqual(len(list((self.root/'settlement').glob('*'))),1)
    def test_source_labels_and_digest(self):
        self.assertEqual(venue_name('ours','model'),'House')
        self.assertEqual(venue_name(None,'fixed'),'Fixed research threshold')
        self.assertEqual(venue_name('dk','model'),'DraftKings')
        with self.assertRaises(ValueError):private_edition(self.root,'offer',self.rec,b'different')

    def test_fractional_fantasy_tie_and_missing_grades(self):
        for value, side in [('13.51','More'),('13.50','tie'),('13.49','Less')]:
            self.assertEqual(exact_statistical_result(self.rec, dict(self.rec,state='known',actual=value)),side)
        self.assertEqual(exact_statistical_result(self.rec,dict(self.rec,state='DNP')), 'DNP')
        with self.assertRaises(ValueError):exact_statistical_result(self.rec, dict(self.rec,event='different',state='known',actual='13.50'))
        law=exact_line_law([('13.5','1/4'),('13.51','1/4'),('0','1/2')],self.rec['line'])
        self.assertEqual(tuple(map(str,law.values())),('1/4','1/2','1/4'))
        with self.assertRaises(ValueError):exact_line_law([('1','1/4')],'1')

    def test_first_coverage_time_survives_repeat(self):
        first = {"origin": "abc", "inspected_at": "2026-12-01T12:00:00Z", "board_terms": {"House": 4}}
        publish_coverage(self.root, first)
        second = dict(first, inspected_at="2026-12-02T12:00:00Z")
        self.assertEqual(publish_coverage(self.root, second), first)
        self.assertEqual(len(list(self.root.rglob("*.json"))), 1)
