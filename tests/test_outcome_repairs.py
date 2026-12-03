"""Regression checks for the cross-revision grading and identity contract."""
from collections import Counter
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest

from lab.outcome_repairs import espn_witness, source_components
from lab.outcome_repairs_checks import alternative_appearance,targeted_nonappearance
from lab.outcome_repairs_impact import score, side, state
from lab.outcome_repairs_inputs import gsis_binding, credits_for_position, FIELDS
from lab.reproduce_rates import Observation


class OutcomeRepairsTests(unittest.TestCase):
    def test_credited_lateral_yards_without_false_extra_reception(self):
        credits=credits_for_position([(21,7),(23,4),(22,2),(115,0),(19,0)])
        self.assertEqual((credits['rec'],credits['rec_yd'],credits['rec_td']),(2,13,1))
        self.assertEqual((credits['pass_att'],credits['pass_int'],credits['pass_cmp']),(1,1,0))

    def test_positive_snaps_and_explicit_component_required(self):
        box={col:'' for col in FIELDS.values()}
        box.update(receiving_yards='0',receptions='0')
        self.assertEqual(source_components(box,None,2),{})
        self.assertEqual(source_components(box,Counter(),None),{})
        self.assertEqual(source_components(box,Counter(),0),{})
        self.assertEqual(source_components(box,Counter(),2),{'rec':0,'rec_yd':0})
        self.assertNotIn('rec_yd',source_components(box,Counter(rec_yd=-1),2))

    def test_negative_yards_survive_consensus(self):
        box={col:'' for col in FIELDS.values()}
        box.update(receiving_yards='-2')
        self.assertEqual(source_components(box,Counter(rec_yd=-2),1),{'rec_yd':-2})

    def test_disputed_direct_player_ids_block_admission(self):
        gsis,method=gsis_binding('1',{}, {'1':[{'gsis_id':'A'}]}, {'1':[{'gsis_id':'B'}]}, {}, {}, {})
        self.assertIsNone(gsis)
        gsis,method=gsis_binding('1',{}, {'1':[{'gsis_id':'A'}]}, {}, {}, {'1':'77'}, {'77':{'B'}})
        self.assertIsNone(gsis)

    def test_cross_namespace_id_and_dob(self):
        live={'1':{'rotowire_id':123,'birth_date':'2000-01-01'}}
        roster={'123':[{'gsis_id':'A','birth_date':'2000-01-01'}]}
        gsis,_=gsis_binding('1',live,{}, {},roster,{}, {})
        self.assertEqual(gsis,'A')
        live['1']['birth_date']='2001-01-01'
        self.assertIsNone(gsis_binding('1',live,{}, {},roster,{}, {})[0])

    def test_forecast_ties_are_abstentions_and_grade_ties_are_pushes(self):
        self.assertEqual(side(1,1),'abstain')
        self.assertEqual(state('over',1,1),'push')
        self.assertEqual(state('under',None,1),'unresolved')
        self.assertEqual(score([{'actual':0,'point':0},{'actual':None,'point':23}],'point')['known'],1)

    def test_reject_game_or_athlete_substitution(self):
        data={'header':{'id':'22','season':{'year':2026,'type':2},'competitions':[{
            'status':{'type':{'state':'post'}},'competitors':[{'team':{'abbreviation':'BAL'}},{'team':{'abbreviation':'PIT'}}]}]},
            'boxscore':{'players':[{'team':{'abbreviation':'BAL'},'statistics':[{'name':'receiving','keys':['receptions'],
                'athletes':[{'athlete':{'id':'9'},'stats':['8']}]}]}]}}
        obs=SimpleNamespace(team='BAL',opponent='PIT')
        ev=SimpleNamespace(by_gsis={'G':[{'espn_id':'10'}]})
        self.assertEqual(espn_witness(data,'22','G',obs,ev),{})
        with self.assertRaises(ValueError):
            espn_witness(data,'23','G',obs,ev)

    def test_nonoffensive_appearance_requires_explicit_component_and_snaps(self):
        observation=Observation(9,'12','p','WR','BUF','SEA',{})
        key=(9,'12','p','rec')
        snap={'offense_snaps':'0','defense_snaps':'0','st_snaps':'8'}
        box={'receptions':'0'}
        ev=SimpleNamespace(binding=lambda p: ('g','Season roster/Sleeper'),event=lambda o: {'game_id':'game'},
                           box={('game','g','BUF','SEA'):box},by_gsis={'g':[{'pfr_id':'pfr'}]},
                           snaps={('game','pfr','BUF','SEA'):[snap]},specs={})
        rows={key:{'actual':None,'grade':'unknown'}}
        def check():
            return alternative_appearance(rows,{9:[observation]},ev,{('game','g','BUF'):Counter()}, {})
        self.assertEqual((check()[key]['value'],check()[key]['action']),(0,'unknown'))
        snap['st_snaps']='0'
        self.assertEqual(check(),{})
        snap['st_snaps']='8';box['receptions']=''
        self.assertEqual(check(),{})
        box['receptions']='0';rows[key]['grade']='dnp'
        self.assertEqual(check(),{})

    def test_documented_dnp_rejects_wrong_game_and_any_positive_snap(self):
        event='22';ident='33'
        case=(9,event,ident,'BUF','SEA','team.html','person did not play','person was inactive','Inactive')
        header={'id':event,'competitions':[{'status':{'type':{'state':'post'}},
                  'competitors':[{'team':{'abbreviation':t}} for t in ('BUF','SEA')]}]}
        with TemporaryDirectory() as d, patch('lab.outcome_repairs_checks.DNP_CASES',(case,)):
            folder=Path(d)
            (folder/'team.html').write_text('Person did not play')
            game={'header':header,'article':{'story':'Person was inactive','lastModified':'2026-11-12'}}
            path=folder/'espn-box-22.json'
            path.write_text(json.dumps(game))
            ev=SimpleNamespace(cache=folder,binding=lambda p:('g','Season roster/Sleeper'),event=lambda o:{'game_id':'game'},
               by_gsis={'g':[{'pfr_id':'pfr','espn_id':'7'}]},snaps={},specs={
                   'team.html':{'collected_at':'2026-12-03','sha256':'abc','source_article_published':'2026-11-12'},
                   path.name:{'collected_at':'2026-12-03'}})
            self.assertEqual(targeted_nonappearance(ev)[9,event,ident]['venue_settlement'],'unknown')
            ev.snaps[('game','pfr','BUF','SEA')]=[{'offense_snaps':0,'defense_snaps':0,'st_snaps':1}]
            with self.assertRaises(ValueError):
                targeted_nonappearance(ev)
            ev.snaps.clear();header['id']='99';path.write_text(json.dumps(game))
            with self.assertRaises(ValueError):
                targeted_nonappearance(ev)


if __name__=='__main__':
    unittest.main()
