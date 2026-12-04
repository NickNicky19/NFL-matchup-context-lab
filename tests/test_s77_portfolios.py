import gzip
import json
import random
import tempfile
import unittest
from collections import Counter
from decimal import Decimal
from pathlib import Path

from lab import s77_portfolios as s


def offer(n, *, person=None, game=None, category=None, line=1.5, book='book', athletes=None):
    athletes = athletes or (str(n if person is None else person),)
    return s.Offer(n, f'{n:012}', 7,'original_preslate','pinned', str(n%12 if game is None else game),
                   athletes, category or str(n%10), 'full', Decimal(str(line)), book)


def which(rows):
    return [s.Leg(o,'over',100-o.i) for o in rows]


class PortfolioTests(unittest.TestCase):
    def test_orders_tie_by_source_identity_and_permutation(self):
        rng = random.Random(11)
        cases = [s.Leg(offer(i),'under',.7) for i in range(40)]
        expected = s.ordered(cases)
        rng.shuffle(cases)
        self.assertEqual(expected,s.ordered(cases))
        with self.assertRaisesRegex(ValueError,'duplicate'):
            s.ordered(cases+[cases[0]])

    def test_real_38_slots_and_stable_unique_tickets(self):
        pool = which([offer(i) for i in range(250)])
        sizes = s.protocol()['schedules']['3x6+10x2']
        unrestricted = s.build_tickets(pool,sizes,'U')
        self.assertEqual(len(unrestricted),13)
        self.assertEqual(sum(map(len,unrestricted)),38)
        self.assertEqual([0,1,2,3,4,5],unrestricted[0])
        self.assertEqual([0,1,2,3,4,6],unrestricted[1])
        self.assertEqual(len({tuple(sorted(t)) for t in unrestricted}),13)
        restricted = s.build_tickets(pool,sizes,'P3S2G1G4C6')
        people,games,cats,follow = Counter(),Counter(),Counter(),Counter()
        for j,ticket in enumerate(restricted):
            individuals = [pool[i].offer for i in ticket]
            self.assertEqual(len(set(o.game for o in individuals)),len(ticket))
            for o in individuals:
                people.update(o.athletes)
                games[o.game] += 1
                cats[o.category] += 1
                if j>=3:
                    follow.update(o.athletes)
        self.assertEqual(sum(map(len,restricted)),38)
        self.assertGreaterEqual(len(people),13)
        self.assertLessEqual(max(people.values()),3)
        self.assertLessEqual(max(follow.values()),2)
        self.assertLessEqual(max(games.values()),4)
        self.assertLessEqual(max(cats.values()),6)

    def test_operational_roundoff_tie_preserves_source_abstention(self):
        o=offer(3)
        row={'arm_id':'window-c04-defense','direction':'abstain','rank_score':None,
             'p_over':0.5000000000000001,'p_under':0.4999999999999999,'p_push':0.0}
        self.assertIsNone(s.make_pred(o,row))
        with self.assertRaisesRegex(ValueError,'tolerance'):
            s.make_pred(o,{**row,'direction':'over','rank_score':row['p_over']})
        with self.assertRaisesRegex(ValueError,'score changed'):
            s.make_pred(o,{**row,'p_over':.7,'p_under':.3,'rank_score':.6,'direction':'over'})

    def test_athlete_components_opposite_sides_and_duplicate_books(self):
        a=offer(1,athletes=('A','B'),game='g',category='c')
        b=offer(2,athletes=('A','B'),game='g',category='c',line=3.5,book='other')
        alternate=offer(3,athletes=('A','B'),game='g',category='c',book='other')
        shared=offer(4,athletes=('B','C'),game='g',category='d')
        other=offer(5,athletes=('D',),game='k')
        pool=[s.Leg(a,'over',1),s.Leg(b,'under',.9),s.Leg(alternate,'over',.8),
              s.Leg(shared,'over',.7),s.Leg(other,'over',.6)]
        chosen=s.build_tickets(pool,[2,2],'U')
        self.assertEqual(chosen,[[1,5],[1]])
        self.assertEqual(s.build_tickets([pool[0],pool[1]],[1,1],'U'),[[1],[]])

    def test_reuse_caps_reserve_partial_slots(self):
        pool=which([offer(i,game='one') for i in range(20)])
        self.assertEqual(s.build_tickets(pool,[2]*6,'G1'),[[0]]*6)
        limited=s.build_tickets(pool,[2]*6,'P3S2G1G4')
        self.assertEqual(limited,[[0],[0],[0],[1],[],[]])

    def test_guaranteed_loss_distinct_from_unknown_or_partial(self):
        self.assertEqual(s.ticket_grade(['losses','unknown'],2)['guaranteed_loss'],1)
        self.assertEqual(s.ticket_grade(['losses','dnp'],2)['loss_with_other_unresolved'],1)
        self.assertEqual(s.ticket_grade(['losses'],2)['unfilled_entries'],1)
        self.assertEqual(s.ticket_grade(['losses'],2)['guaranteed_loss'],0)
        self.assertEqual(s.ticket_grade(['wins','push'],2)['unresolved'],1)
        self.assertEqual(s.ticket_grade(['wins','wins'],2)['all_hit'],1)
        self.assertEqual(s.leg_grade(('dnp',None),offer(1),'over'),'dnp')
        self.assertEqual(s.leg_grade(('number',Decimal('1.5')),offer(1),'under'),'push')

    def test_original_slot_six_does_not_gain_alternative_after_hole(self):
        ids=[1,2,3,4,5,7,8]
        counts=s.panel_counts(ids,dict.fromkeys(ids,'wins'),6,len(ids),dict(zip(ids,ids)))
        self.assertEqual((counts['selected'],counts['unfilled'],counts['wins']),(5,1,5))
        self.assertEqual(s.panel_counts(ids,dict.fromkeys(ids,'losses'),6,len(ids))['selected'],6)
        with self.assertRaisesRegex(ValueError,'duplicate original'):
            s.ordered([s.Leg(offer(1),'under',1,1),s.Leg(offer(2),'under',1,1)], True)

    def test_common_pregrade_intersection_preserves_each_direction(self):
        pool=which([offer(i) for i in range(4)])
        choices={'saved-website':{0:pool[0],1:pool[1]},'saved-raw':{1:s.Leg(pool[1].offer,'under',2),2:pool[2]}}
        masks={(m,k):ids for m,k,ids in s.panels_for(choices,s.protocol())}
        self.assertEqual(masks['saved-website','own'],{0,1})
        self.assertEqual(masks['saved-raw','common'],{1})
        self.assertEqual(masks['saved-website','paired:saved-raw'],{1})
        self.assertEqual(choices['saved-raw'][1].side,'under')

    def test_actual_slate_deadline_and_capture(self):
        original=dict(offer_id='i',source_revision='abc',week=5,edition='original_preslate',game='g',player='p',
                      category='rec',period='full',line=2.5,book='b',cutoff='2026-10-03T22:00:00Z',
                      issued_at='2026-10-03T20:00:00Z',source_commit_at='2026-10-03T20:01:00Z',
                      kickoff='2026-10-04T01:00:00Z')
        self.assertIsNone(s.parse_offer(1,original)[1])
        self.assertTrue(s.parse_offer(1,{**original,'issued_at':original['kickoff']})[1])
        self.assertTrue(s.parse_offer(1,{**original,'source_commit_at':original['kickoff']})[1])
        self.assertTrue(s.parse_offer(1,{**original,'source_commit_at':None})[1])
        self.assertTrue(s.parse_offer(1,{**original,'slate_clock_qualified':False})[1])
        with self.assertRaisesRegex(ValueError,'observed'):
            s.parse_offer(1,{**original,'actual':2})

    def test_trade_gate_uses_known_same_team_role_category_count(self):
        o=offer(3)
        row=dict(case_id=o.cid,prior_appearances=9,same_team_group_known=0,gate_4=False,gate_5=False,
                 game=o.game,book=o.book,line=float(o.line))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'index.ndjson.gz'
            with s.Rows(p) as f:
                f.write(row)
            self.assertEqual(s.read_gate_index(p,{o.cid:o}),{3:0})
            with s.Rows(p) as f:
                f.write({**row,'gate_5':True})
            with self.assertRaisesRegex(ValueError,'inconsistent'):
                s.read_gate_index(p,{o.cid:o})

    def test_no_venue_void_from_dnp_or_unknown(self):
        o=offer(6)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'labels.ndjson.gz'
            for state,expected in [('statistical DNP','dnp'),('unresolved','unknown')]:
                with gzip.open(p,'wt') as f:
                    f.write(json.dumps(dict(offer_id=o.cid,state=state,actual=None,venue_disposition=None))+'\n')
                self.assertEqual(s.read_labels(p,{o.i:o})[o.i],(expected,None))

    def test_stress_uses_actual_ticket_memberships(self):
        rows=which([offer(0,game='A'),offer(1,game='A'),offer(2,game='B')])
        c=s.concentration([[0,1],[0,2],[1,2]],dict(enumerate(rows)),
                          [{'all_hit':1},{'all_hit':1},{'guaranteed_loss':1}])
        self.assertEqual(c['most_all_hit_lost_one_player'],2)
        self.assertEqual(c['fewest_all_hit_surviving_one_game'],0)
        self.assertAlmostEqual(c['mean_pair_jaccard'],1/3)
        self.assertEqual(s.paired_differences((0,0,0))['ci95'],[0,0])

    def test_reporting_table_is_invertible(self):
        table=s.CompactTable(['window','method'],['wins','unknown'])
        table.add(['W05-12','a'],{'wins':2,'unknown':1})
        table.add(['W06-12','a'],{'wins':2,'unknown':1})
        result=list(s.iter_aggregate(table.export()))
        self.assertEqual(result[-1],dict(window='W06-12',method='a',wins=2,unknown=1))
        self.assertEqual(len(table.values),1)

    def test_revised_grade_and_missing_source_cannot_reorder_tickets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            original=root/'input.ndjson.gz'
            labels=root/'labels.ndjson.gz'
            private=root/'owner'
            with s.Rows(original) as stream:
                for n in range(8):
                    stream.write(dict(offer_id=str(n),source_revision='one',edition='original_preslate',week=5,
                                      game='game'+str(n),player='player'+str(n),category='rec',period='full',
                                      issued_at='2026-10-03T18:00Z',source_commit_at='2026-10-03T18:01Z',
                                      cutoff='2026-10-03T22:00Z',kickoff='2026-10-04T01:00Z',
                                      book='b',line=2.5,full=4,scaled_gap=1.25))
            freeze=s.freeze(original,None,private)
            before=s.sha(private/'tickets.ndjson.gz')
            for value in (1,4):
                with s.Rows(labels) as stream:
                    for n in range(7):
                        stream.write(dict(offer_id=str(n),actual=value,state='qualified appearance'))
                result=s.grade(labels,private,root/str(value))
                totals=json.loads((root/str(value)/'ranked-results.json').read_bytes())
                panel=next(r for r in s.iter_aggregate(totals) if r['window']=='W05-12' and r['category']=='all'
                           and r['capacity']=='ordinary' and r['side']=='over')
                self.assertEqual((panel['wins'],panel['losses'],panel['unknown']),((0,7,1) if value==1 else (7,0,1)))
                self.assertGreater(result['portfolio_panels'],0)
                self.assertEqual(s.sha(private/'tickets.ndjson.gz'),before)
            self.assertEqual(before,freeze['files']['tickets.ndjson.gz'])
            with (private/'tickets.ndjson.gz').open('ab') as stream:
                stream.write(b'changed')
            with self.assertRaisesRegex(ValueError,'altered'):
                s.grade(labels,private,root/'tamper')
