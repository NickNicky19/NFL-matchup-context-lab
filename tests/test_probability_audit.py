import hashlib
import json
import math
from pathlib import Path
import unittest

from lab.evaluate import ActionLaw, BINARY_DECISIVE, TERNARY_ACTION, UNCONDITIONAL, UnconditionalLaw, probability_scores
from lab.probability_audit_scores import score_panel
from lab.probability_audit_selectors import bind_outcomes

ROOT = Path(__file__).resolve().parents[1] / 'site/data/probability_audit'


class ProbabilityScale(unittest.TestCase):
    def test_binary_and_ternary_named_scale(self):
        cases = [('1', 'OVER', ActionLaw(.5, .5, 0))]
        self.assertEqual(probability_scores(cases, convention=BINARY_DECISIVE)['brier'], .25)
        self.assertEqual(probability_scores(cases)['brier'], .5)
        self.assertEqual(probability_scores(cases)['convention'], TERNARY_ACTION)

    def test_condition_on_decisive_vs_push(self):
        cases = [('a', 'OVER', ActionLaw(.3, .3, .4)), ('b', 'PUSH', ActionLaw(.3, .3, .4))]
        binary = probability_scores(cases, convention=BINARY_DECISIVE)
        self.assertEqual(binary['brier'], .25)
        self.assertEqual(binary['forecast_available'], 2)
        self.assertEqual(binary['graded'], 1)
        ternary = probability_scores(cases)
        self.assertEqual(ternary['graded'], 2)
        self.assertAlmostEqual(ternary['brier'], ((.7**2 + .3**2 + .4**2) + (.3**2 + .3**2 + .6**2))/2)

    def test_zero_realized_mass(self):
        bad = ActionLaw(0, 1, 0)
        for convention in (BINARY_DECISIVE, TERNARY_ACTION):
            report = probability_scores([('a', 'OVER', bad)], convention=convention)
            self.assertTrue(math.isinf(report['log_loss']))
            self.assertEqual(report['log_loss_state'], 'infinite')
            self.assertEqual(report['zero_actual_mass'], 1)
        good = probability_scores([('b', 'UNDER', bad)])
        self.assertEqual(good['brier'], 0.)
        self.assertEqual(good['log_loss'], 0.)

    def test_explicit_unconditional_only(self):
        law = ActionLaw(.5, .4, .1)
        with self.assertRaises(ValueError):
            probability_scores([('a','VOID',law)], convention=UNCONDITIONAL)
        with self.assertRaises(ValueError):
            UnconditionalLaw.from_action(law, .8, nonaction_disposition='UNKNOWN', contract='local test')
        qualified = UnconditionalLaw.from_action(law, .8, nonaction_disposition='ALL_NONACTION_VOID', contract='local test')
        result = probability_scores([('a','DNP',qualified),('b','VOID',qualified)], convention=UNCONDITIONAL)
        self.assertAlmostEqual(result['brier'], .4**2 + .32**2 + .08**2 + .8**2)
        self.assertEqual(result['graded'], 1)
        self.assertEqual(result['forecast_available'], 2)
        self.assertAlmostEqual(result['log_loss'], -math.log(.2))
        with self.assertRaises(ValueError):
            probability_scores([('a','OVER',qualified)], convention=TERNARY_ACTION)

    def test_forecast_and_outcome_coverage_differ(self):
        neutral = ActionLaw(.5, .5, 0)
        rows = [('a','OVER',None),('b','UNKNOWN',neutral),('c','UNDER',neutral),('d','DNP',neutral)]
        score = probability_scores(rows)
        self.assertEqual((score['eligible'], score['forecast_available'], score['scoreable_outcomes'], score['graded']),
                         (4, 3, 2, 1))
        self.assertEqual(score['forecasted_unknown_outcome'], 1)
        self.assertEqual(score['scoreable_without_forecast'], 1)

    def test_only_push_has_no_binary_forecast(self):
        report = probability_scores([('a','OVER',ActionLaw(0, 0, 1))], convention=BINARY_DECISIVE)
        self.assertEqual(report['graded'], 0)
        self.assertEqual(report['dispositions']['NO_DECISIVE_MASS'], 1)
        self.assertIsNone(report['log_loss'])


class FrozenAudit(unittest.TestCase):
    def test_point_probability_and_direction_have_separate_denominators(self):
        # C stores its law as Under, Push, Over. A known outcome can later
        # arrive for a case lacking a point, a probability, or both.
        rows = []
        for identity, point, law in (
            ('point_only', 0, None),
            ('probability_only', None, [.25, 0, .75]),
            ('intentional_tie', 5, [.5, 0, .5]),
            ('outcome_only', None, None),
        ):
            rows.append({'id': identity, 'g': 'game', 'actual': 2, 'verdict': 'OVER', 'y': 1,
                         'points': {'1': point}, 'probs': {'1_cal': law}})
        report = score_panel(rows, '1_cal')
        self.assertEqual((report['eligible'], report['known'], report['available'], report['unavailable']),
                         (4, 4, 2, 2))
        self.assertEqual((report['scored'], report['ties_abstained'], report['over_wins']), (2, 1, 1))
        self.assertAlmostEqual(report['brier_binary'], (.0625 + .25) / 2)
        self.assertEqual(report['point_mae'], 2.5)

    def test_ordinal_and_zero_settlement(self):
        case = {'id': 2, 'line': .5}
        zero = {'id': 2, 'actual': 0, 'participation': 'played', 'state': 'known', 'over_result': 0}
        bind_outcomes([case], [zero])
        self.assertEqual(case['verdict'], 'UNDER')
        with self.assertRaisesRegex(ValueError, 'ordinal'):
            bind_outcomes([case], [dict(zero, id=3)])
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            bind_outcomes([case], [dict(zero, participation='dnp')])
        bind_outcomes([case], [dict(zero, actual=None, state='void', participation='dnp', over_result=None)])
        self.assertEqual(case['verdict'], 'DNP')

    def test_published_hashes_and_cases(self):
        m = json.loads((ROOT/'manifest.json').read_bytes())
        for d in m['datasets']:
            for part in d['partitions']:
                raw = (ROOT / part['path']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), part['sha256'])
                self.assertEqual(len(json.loads(raw)), part['rows'])
        self.assertEqual(m['summary']['statistical_outcomes'], {'OVER': 1024,'UNDER': 936,'DNP': 2,'UNKNOWN': 341})
        caps = [r for r in json.loads((ROOT/'selection_capacity.json').read_bytes())
                if r['week']=='all' and r['side']=='under' and r['k']==12]
        by_method = {r['model']:(r['wins'], r['losses'], r['unknown']) for r in caps}
        self.assertEqual([by_method[m] for m in ['website','0','0.5','1']], [(36,9,3),(30,18,0),(33,14,1),(30,17,1)])
        self.assertEqual(m['summary']['reproduced_memberships'], 672)

    def test_h2_scale_disclosure_and_blocked_horizon(self):
        rows = json.loads((ROOT/'native_horizons.json').read_bytes())
        two = [r for r in rows if r['model'].startswith('B::') and r['week']=='all']
        self.assertEqual(len(two), 2)
        for r in two:
            self.assertEqual(r['h1_qualified'], 0)
            self.assertEqual(r['h1_nominal_overlap_all_weeks'], 69)
            self.assertAlmostEqual(r['brier_ternary_sum'], 2 * r['source_half_sum'])
