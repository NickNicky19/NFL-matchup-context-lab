import json
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path

from lab.statistical_shadow import (FREEZE, MODELS, REG_SHA, ROOT, STUDY, commitment, project)
from lab.release import validate_pack


class StatisticalShadowTests(unittest.TestCase):
    def setUp(self):
        self.registration = {'committed_at':'2026-12-02T23:01:00Z'}
        self.games = [{'game_id':'g', 'kickoff':'2026-12-04T01:15:00Z'}]
        self.rows = [dict(game='g',player='p',position='QB',category='passing_yards',threshold=224.5,
                          over={MODELS[0]:.31,MODELS[1]:.54,MODELS[2]:.5}),
                     dict(game='g',player='q',position='QB',category='passing_yards',threshold=224.5,over={})]

    def freeze(self, rows, issued='2026-12-03T01:01:00Z'):
        return commitment(rows,self.games,issued,self.registration)

    def test_held_support_and_all_three_arms(self):
        seal=self.freeze(self.rows)
        self.assertEqual((seal['attempted'],seal['supported'],seal['summaries'][0]['support_abstentions']),(2,1,1))
        self.assertEqual(seal['models'],list(MODELS))

    def test_changed_player_or_original_probability_changes_commitment(self):
        before=self.freeze(self.rows)
        for k,v in [('player','different'),('over',{MODELS[0]:.32,MODELS[1]:.54,MODELS[2]:.5})]:
            changed=deepcopy(self.rows)
            changed[0][k]=v
            self.assertNotEqual(before['exact_private_case_sha256'],self.freeze(changed)['exact_private_case_sha256'])

    def test_late_or_backdated_issue_rejected(self):
        for when in ['2026-12-02T23:00:00Z','2026-12-04T01:15:00Z','2026-12-04T03:00:00Z']:
            with self.assertRaises(ValueError):self.freeze(self.rows,when)

    def test_aggregate_export_has_no_private_players_or_case_probabilities(self):
        seal=self.freeze(self.rows)
        with TemporaryDirectory() as temp:
            dest=Path(temp);project(seal,dest);project(seal,dest)
            manifest=validate_pack(dest/'index.json')
            record,=json.loads((dest/'capacity.json').read_bytes())
            self.assertFalse({'over','player','book','price','line'} & record.keys())
            self.assertEqual(manifest['revision'],seal['exact_private_case_sha256'])

    def test_actual_w13_source_and_aggregate_commitments(self):
        s=json.loads((ROOT/FREEZE).read_bytes())
        self.assertEqual((s['schema'],s['registration_sha256'],s['games'],len(s['summaries'])),(STUDY,REG_SHA,14,10))
        public=validate_pack(ROOT/'site/data/statistical_shadow/index.json')
        self.assertEqual(public['revision'],s['exact_private_case_sha256'])
        self.assertEqual((s['attempted'],s['supported']),(995,851))
        for field in ('attempted','supported'):
            self.assertEqual(s[field],sum(r['issued' if field=='supported' else field] for r in s['summaries']))
