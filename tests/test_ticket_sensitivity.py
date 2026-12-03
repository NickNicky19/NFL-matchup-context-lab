import json
import unittest
from pathlib import Path

from lab.ticket_sensitivity import NEUTRAL, dependence, log_score, score_group, statistical_grade, ticket_forecast


class TicketBenchmarks(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(id=i, week=10, p=str(20+i), g=str(50+i//2), verdict='UNDER', probs={'1_cal': [.8,0,.2]})
                     for i in range(6)]
        self.sel = dict(week=10, method='website', side='under', ids=list(range(6)))

    def test_shared_and_distinct_game_limits(self):
        free = dependence({str(i): [.8] for i in range(6)})
        self.assertAlmostEqual(free['independent_product'], .262144)
        self.assertAlmostEqual(free['across_games_lower'], .262144)
        self.assertEqual(free['across_games_lower'], free['across_games_upper'])
        single = dependence({'one': [.8]*6})
        self.assertEqual(single['across_games_lower'], single['arbitrary_lower'])
        self.assertEqual(single['across_games_upper'], .8)
        pair = dependence({'one': [.8,.8], 'two': [.8]*4})
        self.assertAlmostEqual(pair['across_games_lower'], .6*.2)
        self.assertAlmostEqual(pair['across_games_upper'], .64)

    def test_score_requires_six_decisions_even_with_known_failure(self):
        f = ticket_forecast(self.rows,self.sel)
        self.assertEqual(f['same_game_pairs'],3)
        self.assertEqual(f['distinct_player_pairs'],15)
        self.rows[0]['verdict'] = 'OVER'
        self.rows[1]['verdict'] = 'DNP'
        row = dict(f, **statistical_grade(self.rows,self.sel))
        result = score_group([row], {10:{'50','51','52'}})
        self.assertEqual(row['statistical_state'],'HAS_LOSS')
        self.assertEqual(result['known_failure_with_incomplete_legs'],1)
        self.assertEqual(result['matched_games'],0)
        self.assertIsNone(result['binary_brier'])
        self.assertIsNone(row['qualified_joint_probability'])
        self.assertEqual(row['venue_settlement'],'Unverified')

    def test_unavailable_abstention_unfilled_and_duplicate(self):
        self.rows[0]['probs'] = {}
        row = ticket_forecast(self.rows,self.sel)
        self.assertEqual(row['available_leg_forecasts'],5)
        self.assertIsNone(row['independent_product'])
        self.sel['ids'] = [1,2,3]
        short = ticket_forecast(self.rows,self.sel)
        self.assertEqual(short['unfilled'],3)
        self.assertIsNone(short['uniform_product'])
        self.sel['ids'] = [0,1,2,3,4,4]
        with self.assertRaises(ValueError):ticket_forecast(self.rows,self.sel)

    def test_score_and_impossible_statistical_outcome(self):
        row = dict(ticket_forecast(self.rows,self.sel), **statistical_grade(self.rows,self.sel))
        score = score_group([row],{10:{'50','51','52'}})
        self.assertAlmostEqual(score['binary_brier'],(1-.8**6)**2)
        self.assertAlmostEqual(score['neutral_brier'],(1-NEUTRAL)**2)
        self.assertIsNone(score['leave_one_week_out_min'])
        self.assertEqual(log_score(0,1), float('inf'))
        self.assertEqual(log_score(1,0), float('inf'))
        self.rows[0]['probs'] = {'1_cal':[.6,.1,.3]}
        with self.assertRaisesRegex(ValueError,'zero-push'):ticket_forecast(self.rows,self.sel)

    def test_released_exposed_week_fixtures(self):
        path = Path(__file__).resolve().parents[1]/'site/data/ticket_sensitivity'
        data=json.loads((path/'first_six_benchmark_scores.json').read_bytes())
        rows={(r['model'],r['side']):r for r in data}
        self.assertEqual(len(rows),14)
        for (model,side), row in rows.items():
            self.assertEqual((row['weeks'],row['forecasts_available'],row['qualified_settlement_tickets']), (4,4,0))
            if side=='under':
                self.assertEqual(row['matched_tickets'],4)
        web, full = rows['website','under'], rows['1','under']
        self.assertEqual((web['matched_all_hits'],full['matched_all_hits']), (1,0))
        self.assertAlmostEqual(full['mean_product'],.354527,places=5)
        self.assertAlmostEqual(full['neutral_brier'],1/4096)


if __name__=='__main__':
    unittest.main()
