import unittest
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import tempfile
from unittest.mock import Mock, patch

from lab import outcome_feed as feed, sources, verify_audit1 as audit, verify_refresh as refresh
from lab.pages import REPO
from lab.verify_refresh import require_run


class CompletedRefreshTests(unittest.TestCase):
    def test_bind_trigger_repository_workflow_and_completion(self):
        run = {'repository': {'full_name': REPO}, 'head_branch': 'main', 'path': '.github/workflows/research.yml',
               'status': 'completed', 'conclusion': 'success', 'event': 'workflow_dispatch'}
        require_run(run)
        require_run(run | {'event': 'schedule'})
        for change in ({'repository': {'full_name': 'other/project'}}, {'head_branch': 'preview'},
                       {'path': '.github/workflows/verify-refresh.yml'}, {'event': 'push'},
                       {'status': 'in_progress'}, {'conclusion': 'cancelled'}):
            with self.assertRaises(ValueError):
                require_run(run | change)


class WeeklyEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.head = 'a'*40
        self.revision = 'b'*40
        self.clock = '2026-12-03T01:00:00+00:00'
        self.observed = '2026-12-03T02:00:00+00:00'
        self.stored = '2026-12-03T02:00:01+00:00'
        self.raw = feed.encode({'season':2026,'week':13,'games':[],'players':[]})
        self.blob = sources.git_blob(self.raw)
        self.source = Mock()
        self.source.commit.side_effect = lambda r: {
            'sha':r,'tree':{'sha':'c'*40},'committer':{'date':self.clock}}
        self.source.metadata.return_value = [{'sha':self.revision,'commit':{'committer':{'date':self.clock}}}]
        self.source.file_at.return_value = {'sha':self.blob,'size':len(self.raw)}
        self.source.raw.return_value = self.raw
        self.record = dict(schema='lab-week-outcome-v1', source_repository=sources.REPO, season=2026,week=13,
            path='output/data/weeks/2026_w13.json',state='FILE_PRESENT',previous=None,root_tree='c'*40,
            observed_head=self.head,first_observed_at=self.observed,git_blob=self.blob,sha256=sha256(self.raw).hexdigest(),
            bytes=len(self.raw),file_revision=self.revision,source_committed_at=self.clock)

    def test_file_revision_bytes_file_clock_and_history_observation_are_independent(self):
        week = audit.verified_week(self.record,self.source,self.stored)
        self.assertEqual(week.receipt['file_revision'],self.revision)
        self.assertEqual(self.source.file_at.call_count,2)
        for edits in ({'file_revision':'d'*40},{'source_committed_at':self.stored},{'first_observed_at':'2027-01-01T00:00:00Z'},
                      {'sha256':'e'*64},{'git_blob':'e'*40},{'root_tree':self.blob},{'state':'FILE_ABSENT'}):
            with self.subTest(changed=list(edits)), self.assertRaises(ValueError):
                audit.verified_week(self.record|edits,self.source,self.stored)
        self.source.raw.return_value = self.raw+b' '
        with self.assertRaises(ValueError):
            audit.verified_week(self.record,self.source,self.stored)

    def test_complete_directory_proves_absence_and_rejects_synthetic_clocks(self):
        self.source.file_at.return_value = self.source.raw.return_value = None
        missing = self.record | {key:None for key in ('git_blob','sha256','bytes','file_revision','source_committed_at')}
        missing['state'] = 'FILE_ABSENT'
        self.assertFalse(audit.verified_week(missing,self.source,self.stored).players)
        with self.assertRaises(ValueError):
            audit.verified_week(missing|{'source_committed_at':self.clock},self.source,self.stored)
        with self.assertRaises(ValueError):
            audit.verified_week(self.record,self.source,self.stored)

    def test_upstream_directories_need_real_git_tree_objects(self):
        authority = audit.Authorities(Path('/unused'),False)
        item = {'path':'2026_w13.json','mode':'100644','type':'blob','sha':self.blob,'size':len(self.raw)}
        tree = audit.origins.tree_object([(item['path'],item)])
        with patch.object(authority,'metadata',return_value={'truncated':False,'sha':tree,'tree':[item]}):
            self.assertEqual(authority.tree(tree)[item['path']]['sha'],self.blob)
        changed = audit.Authorities(Path('/unused'),False)
        with patch.object(changed,'metadata',return_value={'truncated':False,'sha':tree,'tree':[item|{'sha':'f'*40}]}):
            with self.assertRaises(ValueError):
                changed.tree(tree)

    def test_initial_grade_waits_for_its_own_git_commit(self):
        orig = {'points':[['e','p','rec',4,'future','OBSERVED_PREGAME'],['e','q','rec',3,'past','LATE']]}
        pending = audit.replay_scope(orig,'a','a')
        self.assertEqual([p[-1] for p in pending['points']],['UNVERIFIED_PREGAME_PERSISTENCE','LATE'])
        self.assertEqual(audit.replay_scope(orig,'a','b')['points'][0][-1],'OBSERVED_PREGAME')
        self.assertEqual(orig['points'][0][-1],'OBSERVED_PREGAME')


    def test_game_metrics_keep_genuine_zero_and_unknown_separate(self):
        keys = ['p','q','r']
        cases = [['event',p,'rec',point,'kick','OBSERVED_PREGAME',obs] for p,point,obs in zip(keys,[0,5,9],[
            {'state':'KNOWN','actual':0,'appearance':'PLAYED','final':True},
            {'state':'KNOWN','actual':3,'appearance':'PLAYED','final':True},
            {'state':'UNRESOLVED','actual':None}])]
        row = {'category':'rec','eligible':3,'known':2,'unknown':1,'mae':1,'rmse':2**.5,'signed_bias':1}
        audit.check_point_metrics(cases,[row])
        with self.assertRaises(ValueError):
            audit.check_point_metrics(cases,[row|{'known':3,'unknown':0}])
        with self.assertRaises(ValueError):
            audit.check_point_metrics(cases,[row|{'signed_bias':-1}])

    def test_hosted_availability_reopens_exact_repository_and_push_clock(self):
        rev = 'a'*40
        ref = {'kind':'GitHub push event observed on main','run_id':1,'evidence_url':'https://github.com/repo/actions/runs/1',
               'available_at':self.observed}
        official = {'head_sha':rev,'head_branch':'main','event':'push','repository':{'full_name':refresh.REPO},
                    'html_url':ref['evidence_url'],'created_at':self.observed}
        self.source.metadata.return_value = official
        audit.hosted_witness(Path('/unused'),ref,rev,self.source)
        for changed in ({'head_sha':'b'*40},{'created_at':self.clock},{'event':'schedule'}):
            self.source.metadata.return_value = official|changed
            with self.assertRaises(ValueError):
                audit.hosted_witness(Path('/unused'),ref,rev,self.source)


class GitAndPagesEvidenceTests(unittest.TestCase):
    @contextmanager
    def repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.PIPE).decode().strip()
            git('init','--quiet')
            git('config','user.name','github-actions[bot]')
            git('config','user.email','bot@example.invalid')
            yield root,git

    def test_first_git_history_detects_mutation_even_after_restoration(self):
        with self.repository() as (root,git):
            p = root/'releases/2026/w13'/('a'*40)/'origin.json'
            p.parent.mkdir(parents=True)
            p.write_text('{}')
            git('add','releases')
            git('commit','--quiet','-m','original')
            self.assertEqual(list(audit.first_changes(root)),[p.relative_to(root).as_posix()])
            p.write_text('[]')
            with self.assertRaises(ValueError):
                audit.first_changes(root)
            git('commit','--quiet','-am','amended')
            p.write_text('{}')
            git('commit','--quiet','-am','restored')
            with self.assertRaises(ValueError):
                audit.first_changes(root)

    def test_run_bound_commit_rejects_code_edits_in_persistence_commit(self):
        with self.repository() as (root,git):
            path = root/'site/data/status.json'
            path.parent.mkdir(parents=True)
            path.write_text('{}')
            workflow = root/'.github/workflows/research.yml'
            workflow.parent.mkdir(parents=True)
            workflow.write_text('name: refresh\n')
            git('add','.')
            git('commit','--quiet','-m','trigger')
            first = git('rev-parse','HEAD')
            run = {'head_sha':first,'run_started_at':'2000-01-01T00:00:00Z','updated_at':'2100-01-01T00:00:00Z',
                   'event':'workflow_dispatch','html_url':'example'}
            status = {'state':'Current','checked_at':'2026-01-01T00:00:00Z'}
            path.write_text(json.dumps(status))
            git('commit','--quiet','-am','captured')
            self.assertEqual(refresh.git_binding(root,git('rev-parse','HEAD'),run,status),first)
            reported = status | {'lab_checkout_sha':'f'*40,'lab_run_attempt':2}
            path.write_text(json.dumps(reported))
            git('commit','--quiet','-am','incorrect checkout')
            with self.assertRaises(ValueError):
                refresh.git_binding(root,git('rev-parse','HEAD'),run|{'run_attempt':2},reported)
            workflow.write_text('name: different\n')
            path.write_text(json.dumps(status|{'checked_at':'2026-01-02T00:00:00Z'}))
            git('commit','--quiet','-am','mixed code and source')
            with self.assertRaises(ValueError):
                refresh.git_binding(root,git('rev-parse','HEAD'),run,json.loads(path.read_text()))

    def test_live_http_receipt_requires_exact_bytes(self):
        rev='f'*40
        data={'data/status.json':sha256(b'current').hexdigest()}
        native={'url':'https://example.invalid/native','commit':rev,'status':'built'}
        with patch.object(refresh,'get',return_value=native):
            live=refresh.live_evidence(rev,native,data,fetch=lambda _:b'current',require_live=True)
            self.assertEqual(live['verified_live_paths'],data)
            with self.assertRaises(ValueError):
                refresh.live_evidence(rev,native,data,fetch=lambda _:b'stale')
        successor='e'*40
        with patch.object(refresh,'get',side_effect=lambda u: {'commit':successor,'status':'built'} if 'latest' in u
                          else {'status':'ahead','merge_base_commit':{'sha':rev}}):
            evidence=refresh.live_evidence(rev,native,data,fetch=lambda _:self.fail('historical build cannot be fetched at live address'))
            self.assertEqual(evidence['state'],'SUPERSEDED')
            self.assertEqual(evidence['verified_live_paths'],{})
            with self.assertRaises(ValueError):
                refresh.live_evidence(rev,native,data,require_live=True)
