import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.release import encoded, frozen_origin, lab_execution, put, refresh, rejection, single_writer, validate_pack
from lab.publication import inspect, inspect_selection


class ReleaseTests(unittest.TestCase):
    def test_corruption_aborts_and_failure_keeps_last_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'.git').mkdir()
            data=root/'site/data'
            pack=data/'research'
            pack.mkdir(parents=True)
            raw=encoded([{'row':1}])
            p=pack/'rows.json'
            p.write_bytes(raw)
            manifest={'datasets':[{'id':'data','row_count':1,'partitions':[{'path':'rows.json','rows':1,
                      'sha256':hashlib.sha256(raw).hexdigest()}]}]}
            put(pack/'manifest.json',manifest)
            put(data/'status.json',{'issued_at':'2026-12-01T11:00Z','state':'Current'})
            with patch('lab.release.producer', side_effect=ValueError('network offline')):
                self.assertFalse(refresh(root,root/'cache'))
            self.assertEqual(json.loads((data/'status.json').read_bytes())['state'],'Degraded')
            self.assertEqual(p.read_bytes(),raw)
            p.write_bytes(b'[]')
            with self.assertRaises(ValueError):validate_pack(pack/'manifest.json')

    def test_frozen_before_kickoff_and_reissue(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            src={'source_commit_at':'2026-12-02T12:02Z'}
            m={'as_of':'2026-12-02T12:00Z','board_blob':'a','revision':'b','season':2026,'week':13,
               'source_url':'example','summary':{'numerical_forecasts':1}}
            board={'games':[{'id':'1','kickoff':'2026-12-03T15:00Z'}],'execution_model':{'model':'example'},
                   'players':[{'id':'x','game_id':'1','props':[{'key':'rec','adj':2}]}]}
            frozen=frozen_origin(path,m,board,src,'2026-12-02T13:00Z')
            self.assertEqual(frozen['points'][0][-1],'OBSERVED_PREGAME')
            put(path/'origin.json',frozen)
            self.assertEqual(frozen_origin(path,m,board,src,'2026-12-04T13:00Z'),frozen)
            with self.assertRaises(ValueError):frozen_origin(path,m|{'board_blob':'changed'},board,src,'2026-12-04T13:00Z')
            with self.assertRaises(ValueError):rejection({'issued_at':'2026-12-03T12:00Z'},m)

    def test_lab_refresh_event_is_distinct_from_producer_and_local_replay(self):
        public = {'GITHUB_REPOSITORY': 'NickNicky19/NFL-matchup-context-lab', 'GITHUB_RUN_ID': '123',
                  'GITHUB_EVENT_NAME': 'schedule'}
        self.assertEqual(lab_execution(public)['lab_run_url'],
                         'https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/123')
        self.assertEqual(lab_execution(public)['lab_trigger'], 'schedule')
        self.assertEqual(lab_execution(public | {'LAB_SCHEDULE_EXPRESSION': '37 6,8 * * *'})['lab_schedule'], '37 6,8 * * *')
        self.assertIsNone(lab_execution(public | {'LAB_SCHEDULE_EXPRESSION': 'bad value'})['lab_schedule'])
        self.assertEqual(lab_execution(public | {'GITHUB_EVENT_NAME': 'workflow_dispatch'})['lab_trigger'],
                         'workflow_dispatch')
        for env in ({}, public | {'GITHUB_REPOSITORY': 'other/owner'}, public | {'GITHUB_RUN_ID': '1/2'},
                    public | {'GITHUB_EVENT_NAME': 'pull_request'}):
            self.assertIsNone(lab_execution(env)['lab_run_url'])

    def test_lock_rejects_concurrent_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'lock'
            with single_writer(path):
                with self.assertRaises(RuntimeError):
                    with single_writer(path):self.fail('both writers admitted')
            with single_writer(path):pass

    def test_public_membership_excludes_exact_private_terms(self):
        allowed=[{'event':'1','player_id':'2','side':'over','rank':1}]
        inspect_selection(allowed)
        with self.assertRaisesRegex(ValueError,'Private offer'):
            inspect_selection(allowed+[{'members':[{'book':'fixture','line':5.5}]}])

    def test_publication_rejects_disguised_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'read.json'
            path.write_bytes(b'PK\x03\x04...')
            with self.assertRaises(ValueError):inspect(path,True)
