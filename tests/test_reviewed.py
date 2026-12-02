"""Field semantics and integrity of the checked-in public W13 partitions."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest

from lab.reviewed import classic, game_sensitivity, text_of_instant


class ReviewedEvidence(unittest.TestCase):
    public = Path(__file__).resolve().parents[1]/'site/data/reviewed'

    def test_frozen_graph_and_partitions(self):
        receipt = json.loads((self.public/'manifest.json').read_bytes())
        sets = {s['id']: s for s in receipt['datasets']}
        self.assertEqual(receipt['nws_bodies_checked'], 24)
        data = {}
        for key, section in sets.items():
            rows = []
            for part in section['partitions']:
                raw = (self.public/part['path']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(),part['sha256'])
                group = json.loads(raw)
                self.assertEqual(len(group),part['rows'])
                rows.extend(group)
            self.assertEqual(len(rows),section['rows'])
            data[key] = rows
        def key(row):
            return row['event'], row['player_id'], row['category'], row['trace_id']
        support = data['factor_support']
        counts = Counter(key(row) for row in data['comparables'])
        self.assertEqual(len({key(row) for row in support}),len(support))
        self.assertEqual({key(row):row['peer_entries'] for row in support if row['peer_entries']},counts)
        self.assertTrue(all(row['prior_week'] < row['week'] for row in data['comparables']))
        self.assertTrue(all(row['status']=='Event ID unavailable' for row in data['comparables']
                            if row['prior_event'] is None))
        weather = data['weather_review']
        known = {r['event'] for r in weather if r['status']=='QUALIFIED_CONTEXT_ONLY'}
        self.assertEqual(len(known), 8)
        self.assertTrue(all(r['roof']=='UNKNOWN' and r['exposure']=='UNKNOWN' for r in weather))
        self.assertEqual({r['event'] for r in data['weather_hourly']},known)
        for r in data['weather_hourly']:
            self.assertLessEqual(r['source_update'],r['capture_time'])
            self.assertLess(r['capture_time'], r['starts'])
        self.assertTrue(set(r['event'] for r in data['weather_grid']) <= known)

    def test_sensitivity_removes_all_players_from_same_week(self):
        def obs(week, actual):
            return dict(season=2026,week=week,actual=actual,other_average=1)
        same = [obs(1,0),obs(1,0)]
        self.assertEqual(game_sensitivity(same), (None,None))
        self.assertEqual(game_sensitivity(same+[obs(2,2)]), (.8,1.111))
        self.assertEqual(classic([obs(1,30)]),1.25)
        self.assertEqual(classic([]),1)
        self.assertEqual(classic(same*5),.75)

    def test_times_require_explicit_zone(self):
        self.assertEqual(text_of_instant('2026-12-06T13:00:00-05:00'),'2026-12-06T18:00:00+00:00')
        with self.assertRaisesRegex(ValueError,'offset'):
            text_of_instant('2026-12-06T13:00:00')
