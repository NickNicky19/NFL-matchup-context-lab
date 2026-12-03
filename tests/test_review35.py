import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab.evaluate import (ActionLaw, BINARY_DECISIVE, C_CLASSES, HALF_SUM_ACTION, TERNARY_ACTION,
                          UNCONDITIONAL, UnconditionalLaw, c_action_law, probability_scores)
from lab.review35 import inputs
from lab.review35_probability import compare_bins, bins, index
from lab.release import ROOT,validate_pack


class ProbabilityInteroperability(unittest.TestCase):
    def test_native_labels_map_to_asymmetric_lab_vector(self):
        self.assertEqual(C_CLASSES,('UNDER','PUSH','OVER'))
        self.assertEqual(c_action_law([.15,.25,.60]).vector,(.60,.15,.25))
        for wrong in ([.2,.8],[.1,.2,.3,.4],[.2,.3,.8]):
            with self.assertRaises(ValueError):c_action_law(wrong)
        self.assertIsNone(c_action_law(None))

    def test_matched_no_push_on_all_three_scales(self):
        r=[('original','OVER',c_action_law([.25,0,.75]))]
        for convention,expected in [(BINARY_DECISIVE,.0625),(HALF_SUM_ACTION,.0625),(TERNARY_ACTION,.125)]:
            self.assertAlmostEqual(probability_scores(r,convention=convention)['brier'],expected)

    def test_push_capable_population_and_real_void(self):
        law=c_action_law([.15,.25,.60])
        cases=[('first','OVER',law),('second','PUSH',law),('third','DNP',law),('fourth','UNKNOWN',None)]
        decisive=probability_scores(cases,convention=BINARY_DECISIVE)
        half=probability_scores(cases,convention=HALF_SUM_ACTION)
        full=probability_scores(cases,convention=TERNARY_ACTION)
        self.assertEqual((decisive['graded'],half['graded'],full['graded']), (1,2,2))
        self.assertAlmostEqual(decisive['brier'],.04)
        self.assertAlmostEqual(full['brier'],(.245+.945)/2)
        self.assertAlmostEqual(half['brier'],full['brier']/2)
        self.assertNotAlmostEqual(decisive['brier'],half['brier'])
        self.assertEqual(decisive['technically_unavailable'],1)
        self.assertIsNone(decisive['intentional_selector_abstentions'])
        unconditional=UnconditionalLaw.from_action(law,.8,nonaction_disposition='ALL_NONACTION_VOID',contract='verified test venue')
        scored=probability_scores([('a','DNP',unconditional),('b','VOID',unconditional)],convention=UNCONDITIONAL)
        self.assertEqual(scored['graded'],1)
        self.assertAlmostEqual(scored['brier'],.48**2+.12**2+.2**2+.8**2)
        with self.assertRaises(ValueError):probability_scores([('b','VOID',law)],convention=UNCONDITIONAL)

    def test_reliability_distinguishes_missing_dnp_ties_and_known(self):
        rows=[dict(probs={'m':[.5,0,.5]},g='g',verdict='DNP',y=None),
              dict(probs={'m':[.5,0,.5]},g='g2',verdict='OVER',y=1),
              dict(probs={},g='g',verdict='UNKNOWN',y=None)]
        out=bins(rows,'m','over')
        self.assertEqual((out[5]['total'],out[5]['decided'],out[5]['void'],out[5]['observed']),(2,1,1,1))
        corrupt=[dict(v) for v in out];corrupt[5]['games']=1
        with self.assertRaises(ValueError):compare_bins(out,corrupt)

    def test_duplicate_and_conflict_fail(self):
        for v in ('a','b'):
            with self.assertRaisesRegex(ValueError,'Duplicate' if v=='a' else 'Conflicting'):
                index([{'id':1,'value':'a'},{'id':1,'value':v}],lambda r:r['id'])

    def test_changed_file_rejected(self):
        with TemporaryDirectory() as d:
            f=Path(d)/'record';f.write_bytes(b'new')
            with self.assertRaisesRegex(ValueError,'changed'):
                inputs(Path(d),{'record':{'bytes':3,'sha256':hashlib.sha256(b'old').hexdigest()}})


class ReviewedEvidence(unittest.TestCase):
    def test_release_counts_and_venue_origins(self):
        pack=ROOT/'site/data/review35'; m=validate_pack(pack/'index.json')
        ds={r['id']:r['row_count'] for r in m['datasets']}
        for table in m['datasets']:
            for column in table['columns']:
                if column['key']=='eligible':
                    self.assertEqual(column['label'],'Eligible opportunities')
        self.assertEqual((ds['reviewed_h1_panels'],ds['reviewed_h1_reliability'],ds['reviewed_selected_reliability']),(505,5050,120))
        records=json.loads((pack/'website_context_origins.json').read_bytes())
        self.assertEqual([v['windows'] for v in records],[8,14,10])
        self.assertEqual(len(set(v['sha256'] for v in records)),3)
        events=json.loads((pack/'website_capture_venues.json').read_bytes())
        self.assertEqual({r['venue'] for r in events if r['status']=='UNSUPPORTED'},
                         {'Acrisure Stadium','Huntington Bank Field','Caesars Superdome','Lumen Field'})
        self.assertTrue(all(r['field_exposure']=='UNKNOWN' for r in events))
        dome=next(r for r in events if r['venue']=='Caesars Superdome')
        self.assertGreater(dome['secondary_distance_km'],70)
        c=json.loads((ROOT/'reports/reviewed-deliveries-35.json').read_bytes())['session_c']
        self.assertEqual((c['dnp_category_views'],c['dnp_unique_player_games'],c['verified_bookmaker_void_count']),(2,1,None))

    def test_published_native_b_horizon_and_technical_abstentions(self):
        p=ROOT/'site/data/review35'
        h2=json.loads((p/'reviewed_h2_scales.json').read_bytes())
        for row in h2:
            if row['model'].startswith('B::'):
                self.assertEqual((row['horizon'],row['h1_nominal_overlap_all_weeks'],row['h1_qualified']),('Native kickoff-left-limit',69,0))
        rec=json.loads((p/'reviewed_h1_panels-rec.json').read_bytes())
        neutral=next(r for r in rec if r['source_method']=='neutral' and r['week']=='all')
        self.assertEqual(neutral['selected'],0)
        self.assertEqual(neutral['available'],neutral['intentional_ties'])
        self.assertIsNone(neutral['venue_void'])
