import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lab import sources
from lab.selection_freeze import (REG_PATH, REG_SHA, REGISTERED_COMMIT, freeze, guarded_private, identity, realize)
from lab.selection_git import check_ledger, verified_history, witness
from lab.selection_grades import disposition, grade_packet, statistical, summarize_ticket, venue_result
from lab.selection_policy import MODEL, build_packet, digest, encoded, ranked
from lab.selections import update

ROOT=Path(__file__).resolve().parents[1]
REV='a'*40
SHA='b'*64
BEFORE='2026-12-03T03:00:00Z'
START='2026-12-04T01:15:00Z'
AFTER='2026-12-04T04:45:00Z'


def fixture():
    reg=json.loads((ROOT/REG_PATH).read_bytes())
    def player(pid,name):
        return dict(id=pid,name=name,game_id='101',team='ATL',opp='NYJ',pos='WR',injury=None,
                    games_this_season=3,snap_share=.6,proj_ppr=10,
                    props=[dict(key='rec',adj=8,proj=8,forecast_base=8,forecast_base_source='provider_projection',
                                mf=1,line=6.5,line_from='dk',lean='over',sleeper={'line':6,'over':1.75,'under':1.82})])
    board={'season':2026,'week':13,'generated_at':'2026-12-02T15:00:00Z','history_admission':{'forecast_cutoff_utc':'2026-12-02T14:59:00Z'},
           'execution_model':{'model':MODEL,'engine_sha256':{'pull/build.py':reg['build_sha256'],'pull/scoring.py':reg['scoring_sha256']}},
           'categories':{'rec':{'lean':.3}},'games':[{'id':'101','kickoff':START,'state':'pre','completed':False}],
           'players':[player('11','Example A'),player('12','Example B')]}
    board['picks']={'over':[dict(game_id='101',player_id=p['id'],key='rec',line_from='dk',line=6.5,score=1.25,
                                 reference_model=MODEL,adj=8,direction='over') for p in board['players']],'under':[]}
    origin={'season':2026,'week':13,'issued_at':board['generated_at'],'revision':REV,'board_blob':sources.git_blob(encoded(board)),
            'source_url':'https://example.org/board','first_captured_at':'2026-12-02T22:00:00Z'}
    return reg,board,origin


def setup_root(base):
    root=base/'repo'
    cache=base/'cache'
    private=base/'private'
    reg,board,origin=fixture()
    path=root/REG_PATH
    path.parent.mkdir(parents=True)
    path.write_bytes((ROOT/REG_PATH).read_bytes())
    sources.immutable_write(cache/REV/sources.BOARD_PATH,encoded(board))
    sources.immutable_write(cache/REV/'commit.json',encoded({'revision':REV,'committed_at':'2026-12-02T15:01:00Z'}))
    return root,cache,private,origin


class TestSelectionPolicy(unittest.TestCase):
    def test_original_order_qualified_exact_books_and_abstentions(self):
        reg,b,o=fixture()
        packet=build_packet(b,REV,reg)
        self.assertEqual(len(packet['cases']),4)
        self.assertEqual(sum(c['primary'] for c in packet['cases']),2)
        self.assertEqual(set(c['source_over_price'] for c in packet['cases']),{1.75,None})
        original=next(r for r in packet['lists'] if (r['arm'],r['side'],r['selector'])==('original','over','top12'))
        prefix=next(r for r in packet['lists'] if (r['arm'],r['side'],r['selector'])==('original','over','first6'))
        self.assertEqual(original['members'],prefix['members'])
        self.assertEqual([x['score'] for x in original['members']],[1.25,1.25])
        self.assertEqual([x['id'] for x in original['members']],[c['id'] for c in packet['cases'] if c['primary']])
        self.assertTrue(all(c['top_gates']['primary_external']==c['primary'] for c in packet['cases']))
        self.assertEqual(sum(r['unfilled'] for r in identity(packet) if r['arm']=='probability'),36)
        b['picks']['over'].reverse()
        with self.assertRaisesRegex(ValueError,'order or score'):
            build_packet(b,REV,reg)

    def test_duplicate_events_rows_unsupported_engine_and_modified_lean(self):
        reg,b,_=fixture()
        for mutate in [lambda b:b['games'].append(copy.deepcopy(b['games'][0])),
                       lambda b:b['players'].append(copy.deepcopy(b['players'][0])),
                       lambda b:b['execution_model'].update(model='unknown'),
                       lambda b:b['players'][0]['props'][0].update(lean=None)]:
            modified=copy.deepcopy(b)
            mutate(modified)
            with self.assertRaises(ValueError):
                build_packet(modified,REV,reg)

    def test_snap_and_unavailability_blocks_top_independently_from_ordinary(self):
        reg,b,_=fixture()
        b['players'][0]['snap_share']=None
        b['players'][1]['injury']='Out'
        b['picks']['over']=[]
        packet=build_packet(b,REV,reg)
        self.assertEqual(ranked(packet['cases'],'full'),{'over':[],'under':[]})
        self.assertTrue(all(c['arms']['full']['margin']=='over' for c in packet['cases']))


class TestSelectionSeal(unittest.TestCase):
    def test_verified_immutable_retry_and_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,cache,private,origin=setup_root(Path(tmp))
            folder=root/'releases/selections/2026/w13'
            s,p=freeze(root,cache,private,origin,folder,clock=lambda:BEFORE)
            self.assertEqual(s['state'],'FROZEN_PREGAME')
            self.assertEqual(s['persisted_at'],BEFORE)
            copy_dir=Path(tmp)/'rehydrated'
            reopened=realize(root,cache,copy_dir,s)
            self.assertEqual(digest(reopened),digest(p))
            retry,p2=freeze(root,cache,private,{**origin,'revision':'c'*40},folder,clock=lambda:AFTER)
            self.assertEqual((s,p),(retry,p2))
            tampered={**s,'persisted_at':START}
            with self.assertRaisesRegex(ValueError,'deadline'):
                realize(root,cache,private,tampered)
            with self.assertRaisesRegex(ValueError,'outside'):
                guarded_private(root,root/'private')
            missed,_=freeze(root,cache,private,origin,root/'missed',clock=lambda:START)
            self.assertEqual(missed['state'],'MISSED_SLATE_DEADLINE')
            self.assertFalse(missed['memberships'])

    def test_private_reconstruction_checks_exact_source_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,cache,private,origin=setup_root(Path(tmp))
            s,_=freeze(root,cache,private,origin,root/'first',clock=lambda:BEFORE)
            (cache/REV/sources.BOARD_PATH).write_text('{}')
            with self.assertRaisesRegex(ValueError,'Git object'):
                realize(root,cache,private,s)

    def test_staged_update_leaves_canonical_ledger_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            root,cache,private,origin=setup_root(base)
            stage=base/'stage'
            gate={'state':'PENDING_FIRST_GIT','first_git_at':None}
            with patch('lab.selections.check_ledger',return_value={}),patch('lab.selections.witness',return_value=gate), \
                 patch('lab.selections.freeze',side_effect=lambda r,c,p,o,d:freeze(r,c,p,o,d,clock=lambda:BEFORE)):
                result=update(root,cache,REV,origin,private_root=private,output=stage/'site',ledger_stage=stage/'ledger')
            self.assertFalse((root/'releases').exists())
            self.assertTrue((stage/'ledger/selections/2026/w13/freeze.json').is_file())
            self.assertEqual([d['row_count'] for d in result['datasets']],[34,8,1])
            row=json.loads((stage/'site'/result['datasets'][1]['partitions'][0]['path']).read_bytes())[0]
            self.assertNotIn('line',row)
            self.assertNotIn('book',row)
            self.assertNotIn('score',row)
            self.assertEqual(row['player'],'Example A')


class TestSelectionGrade(unittest.TestCase):
    def test_authenticated_zero_dnp_unknown_push_void_and_shortened_appearances(self):
        case={'kickoff':START,'category':'rec','event':'1','player_id':'2','book':'dk','line':4,'period':'full_game'}
        obs={'state':'KNOWN','appearance':'PLAYED','final':True,'kickoff':START,'actual':0,'source_revision':REV,'source_sha256':SHA}
        self.assertEqual(statistical(case,obs,BEFORE),(None,'NOT_FINAL'))
        self.assertEqual(statistical(case,obs,AFTER),(0,'KNOWN'))
        self.assertEqual(disposition('under',0,4,'KNOWN'),'WIN')
        self.assertEqual(disposition('over',4,4,'KNOWN'),'PUSH')
        self.assertEqual(disposition('under',None,4,'UNRESOLVED'),'UNKNOWN')
        dnp={**obs,'state':'DNP','appearance':'DNP','actual':None}
        self.assertEqual(statistical(case,dnp,AFTER),(None,'DNP'))
        self.assertEqual(disposition('under',None,4,'DNP'),'DNP')
        for state in ('GAME_CANCELLED','GAME_INTERRUPTED','SOURCE_IDENTITY_CONFLICT'):
            self.assertEqual(statistical(case,{**obs,'state':state},AFTER),(None,state))
        for change in ({'source_sha256':None},{'kickoff':BEFORE},{'actual':.3},{'final':False},{'appearance':'UNKNOWN'}):
            with self.assertRaises(ValueError):
                statistical(case,{**obs,**change},AFTER)
        self.assertEqual(venue_result(case,'over',None),'UNKNOWN')
        proof={**case,'outcome':'VOID','contract_revision':'settlement-v1','source_revision':REV,'source_sha256':SHA}
        self.assertEqual(venue_result(case,'over',proof),'VOID')
        with self.assertRaisesRegex(ValueError,'different terms'):
            venue_result(case,'over',{**proof,'line':5})

    def test_all_hit_requires_entire_frozen_ticket_and_matching_kickoff(self):
        self.assertEqual(summarize_ticket([('1','WIN')],6),'UNFILLED')
        self.assertEqual(summarize_ticket([(str(i),'WIN') for i in range(6,12)],6),'ALL_HIT')
        self.assertEqual(summarize_ticket([(str(i),'WIN') for i in range(5)]+[('5','VOID')],6),'PUSH_OR_VOID_CONTRACT_REQUIRED')
        with self.assertRaises(ValueError):
            summarize_ticket([('1','WIN')]*6,6)
        with tempfile.TemporaryDirectory() as tmp:
            root,cache,private,origin=setup_root(Path(tmp))
            s,p=freeze(root,cache,private,origin,root/'first',clock=lambda:BEFORE)
            class Book:
                def lookup(self,season,week,event,pid,category,kickoff):
                    return dict(state='KNOWN',appearance='PLAYED',final=True,kickoff=kickoff,actual=6,
                                source_revision=REV,source_sha256=SHA)
            rows,derived,sources_found,members=grade_packet(p,s,Book(),AFTER)
            primary=next(r for r in rows if (r['arm'],r['selector'],r['side'])==('original','top12','over'))
            self.assertEqual(primary['stat_losses'],2)
            self.assertEqual(primary['venue_unknown'],2)
            self.assertEqual(primary['stat_ticket'],'UNFILLED')
            self.assertEqual(len(derived),4)
            self.assertEqual(sources_found,[{'revision':REV,'sha256':SHA}])
            self.assertEqual(members['original/over'][0],{'statistical':'LOSS','venue':'UNKNOWN'})


class TestSelectionFirstGit(unittest.TestCase):
    def test_grade_observation_clock_is_immutable_in_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def git(*args):
                return subprocess.check_output(['git','-c','user.name=Selection Test','-c','user.email=test@example.invalid',
                                                '-C',str(root),*args],stderr=subprocess.DEVNULL)
            git('init','-q')
            (root/'registration.json').write_bytes(b'{}')
            grade=root/'releases/selections/2026/w13/grades/abc.json'
            grade.parent.mkdir(parents=True)
            grade.write_text('{"evaluated_at":"first"}')
            git('add','.')
            git('commit','-qm','First registration and grade')
            first=git('rev-parse','HEAD').decode().strip()
            with patch.multiple('lab.selection_git',REG_PATH='registration.json',REG_SHA=hashlib.sha256(b'{}').hexdigest(),REGISTERED_COMMIT=first):
                self.assertEqual(check_ledger(root)['commit'],first)
                grade.write_text('{"evaluated_at":"later"}')
                with self.assertRaisesRegex(ValueError,'Working copy'):
                    check_ledger(root)
                git('add','.')
                git('commit','-qm','Alter grade clock')
                with self.assertRaisesRegex(ValueError,'removed or changed'):
                    check_ledger(root)

    def test_modified_removed_and_restored_git_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def git(*args):
                return subprocess.check_output(['git','-c','user.name=Selection Test','-c','user.email=test@example.invalid',
                                                '-C',str(root),*args],stderr=subprocess.DEVNULL)
            git('init','-q')
            file=root/'freeze.json'
            file.write_text('one')
            git('add','freeze.json'); git('commit','-qm','first')
            first=verified_history(root,'freeze.json')
            self.assertEqual(first['commit'],git('rev-parse','HEAD').decode().strip())
            file.write_text('different')
            with self.assertRaisesRegex(ValueError,'Working copy'):
                verified_history(root,'freeze.json')
            git('restore','freeze.json'); git('rm','-q','freeze.json'); git('commit','-qm','remove')
            file.write_text('one'); git('add','freeze.json');git('commit','-qm','restore')
            with self.assertRaisesRegex(ValueError,'Removed'):
                verified_history(root,'freeze.json')

    def test_git_after_deadline_cannot_qualify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,cache,private,origin=setup_root(Path(tmp))
            folder=root/'releases/selections/2026/w13'
            s,_=freeze(root,cache,private,origin,folder,clock=lambda:BEFORE)
            raw=root/'releases/2026/w13'/REV/'origin.json'
            raw.parent.mkdir(parents=True)
            raw.write_bytes(encoded(origin))
            board={'commit':'b'*40,'blob':'c'*40,'committed_at':'2026-12-02T22:05:00Z'}
            first={'commit':'d'*40,'blob':'e'*40,'committed_at':START}
            reg={'commit':REGISTERED_COMMIT,'committed_at':'2026-12-03T00:03:17Z'}
            seen={'kind':'GitHub readback','available_at':START,'evidence_url':'https://example.org/evidence'}
            with patch('lab.selection_git.verified_history',side_effect=[first,board]),patch('lab.selection_git.observe_remote',return_value=seen):
                gate=witness(root,folder,folder,s,reg,clock=lambda:AFTER)
            self.assertEqual(gate['state'],'LATE_GIT_EVIDENCE')
