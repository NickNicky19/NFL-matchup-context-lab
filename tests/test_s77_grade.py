import base64
import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from lab import s77_grade as grade
from lab.selection_policy import digest,encoded


def scope():
    game="2026_13_BUF_NE";time="2026-12-06T21:25:00Z"
    players=[dict(game=game,event="42",kickoff=time,gsis="p1",player="s1",team="BUF",opponent="NE",role="RB",
                  category="rush_rec_yd",line=5.5,offer_id="original1",sides={"mixed-all":"over","player-all":"under"}),
             dict(game=game,event="42",kickoff=time,gsis="p2",player="s2",team="NE",opponent="BUF",role="QB",
                  category="pass_td",line=.5,offer_id="original2",sides={"mixed-all":"under","player-all":"abstain"})]
    sch={game:dict(game_id=game,game_type="REG",season=2026,week=13,home_team="NE",away_team="BUF",espn="42",gameday="2026-12-06",gametime="16:25")}
    events={game:{k:v for k,v in sch[game].items() if k in ("game_id","espn","week","home_team","away_team","gameday")}}
    periods={"Q1":{},"Q2":{},"Q3":{},"Q4":{},"FULL":{}}
    teams=[dict(event=game,week=13,team=t,opponent=o,periods=periods,qualified={"rush_yd":True,"rec_yd":True,"pass_td":True}) for t,o in (("BUF","NE"),("NE","BUF"))]
    persons=[dict(event=game,week=13,gsis_id="p1",team="BUF",opponent="NE",position="RB",appearance="Positive offensive participation",
                  periods={"FULL":{"rec_yd":0,"rush_yd":6}})]
    return players,sch,dict(events=events,period_team_games=teams,period_player_games=persons)


def packet():
    return dict(models=["mixed-all","player-all"],commitment_salt="f"*64,
                lists=[["mixed-all","mixed",6,[0,1]],["player-all","under",1,[0]]])


class OfficialGrader(unittest.TestCase):
    def test_public_witness_and_original_retention(self):
        issue=grade.binding()
        self.assertEqual(issue["case_count"],486);self.assertEqual(len(issue["lists"]),90)
        self.assertEqual(len(issue["coverage"]),15);self.assertLess(grade.instant(issue["issued_at"]),grade.instant(issue["cohort_first_kickoff"]))
        corrupt=base64.b64encode(gzip.compress(b'{}')).decode()
        with self.assertRaisesRegex(ValueError,"capsule"):grade.unpack(corrupt)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);(path/grade.REPORT).mkdir(parents=True)
            for n in ["forward-issue.json","forward-witness.json","forward-registration.json"]:
                (path/grade.REPORT/n).write_bytes((grade.ROOT/grade.REPORT/n).read_bytes())
            w=path/grade.REPORT/"forward-witness.json";x=json.loads(w.read_bytes());x["observed_utc"]="2030-01-01T00:00:00Z";w.write_bytes(encoded(x))
            with self.assertRaisesRegex(ValueError,"commitment"):grade.binding(path)

    def test_qualified_exact_components_unknown_appearance_and_genuine_zero(self):
        c,s,d=scope();y,finals,_=grade.outcome_units(d,s,c,"2026-12-07T02:00Z")
        self.assertEqual(y,[("over",6),("unresolved",None)])
        d["period_player_games"][0]['periods']['FULL']['rush_yd']=0
        z,_,_=grade.outcome_units(d,s,c,"2026-12-07T02:00Z")
        self.assertEqual(z[0],("under",0))
        d["period_player_games"][0]['periods']['FULL']['rec_yd']=None
        z,_,_=grade.outcome_units(d,s,c,"2026-12-07T02:00Z")
        self.assertEqual(z[0],("unresolved",None))
        d["period_player_games"][0]['periods']['FULL']['rec_yd']=1;d["period_team_games"][0]["qualified"]["rush_yd"]=False
        self.assertEqual(grade.outcome_units(d,s,c,"2026-12-07T02:00Z")[0][0],("unresolved",None))

    def test_missing_dnp_is_not_bookmaker_void_and_conflicting_dnp_rejected(self):
        c,s,d=scope()
        class Book:
            def lookup(self,season,week,event,person,cat,kickoff):
                return dict(state="DNP",actual=None,appearance="DNP",final=True,kickoff=kickoff,source_revision="original",
                            source_sha256="0"*64) if person=="s2" else None
        u,_,_=grade.outcome_units(d,s,c,"2026-12-07T02:00Z",native_book=Book())
        self.assertEqual(u,[("over",6),("dnp",None)])
        d["period_player_games"].append(dict(d["period_player_games"][0],gsis_id="p2",team="NE",opponent="BUF",position="QB"))
        with self.assertRaisesRegex(ValueError,"nonappearance"):grade.outcome_units(d,s,c,"2026-12-07T02:00Z",native_book=Book())

    def test_schedule_role_and_duplicate_credits(self):
        c,s,d=scope();game=c[0]["game"];at="2026-12-07T02:00Z"
        for k,v in [("gametime","19:00"),("away_team","MIA"),("espn","1")]:
            bad={game:s[game]|{k:v}}
            units,finals,held=grade.outcome_units(d,bad,c,at)
            self.assertIn(game,held);self.assertFalse(finals);self.assertTrue(all(z[0]=="unresolved" for z in units))
        self.assertFalse(grade.outcome_units(d,s,c,"2026-12-06T21:25Z")[1])
        bad=copy.deepcopy(d);bad['period_player_games'][0]['position']='WR'
        self.assertEqual(grade.outcome_units(bad,s,c,at)[0][0],("unresolved",None))
        for field in ("period_player_games","period_team_games"):
            bad=copy.deepcopy(d);bad[field].append(bad[field][0])
            with self.assertRaisesRegex(ValueError,"Duplicate|Conflicting"):grade.outcome_units(bad,s,c,at)
        bad=copy.deepcopy(d);bad["unfinished_targets"]=[["unqualified"]]
        with self.assertRaisesRegex(ValueError,"unreconciled"):grade.outcome_units(bad,s,c,at)

    def test_frozen_capacity_abstentions_public_privacy_and_paired_directions(self):
        c,s,d=scope();p=packet();u,f,h=grade.outcome_units(d,s,c,"2026-12-07T02:00Z")
        g=grade.score(c,p,u,f,h,revision="a",clock="2026-12-07T02:00Z",sources={})
        self.assertEqual((g['known'],g['venue_settlements_verified']),(1,0))
        self.assertEqual(g["primary_paired"][0]["mixed_only"],1)
        self.assertIsNone(g["primary_paired"][0]["paired_game_interval95"])
        self.assertEqual((g["ordered_lists"][0]["selected"],g["ordered_lists"][0]["unfilled"],g["ordered_lists"][0]["ticket"]),(2,4,"unfilled"))
        for forbidden in ["original1","original2","p1","p2","5.5","payout","source_multiplier"]:
            self.assertNotIn(forbidden,json.dumps(g))
        self.assertEqual(g["ordered_lists"][0]["ordered_membership_sha256"],digest(["original1","original2"]))

    def test_content_addressed_append_retries_corrections_corruption_and_missingness(self):
        c,s,d=scope();p=packet();clock="2026-12-07T02:00Z";u,f,h=grade.outcome_units(d,s,c,clock)
        def build(uni,rev="a",at=clock):
            return grade.score(c,p,uni,f,h,revision=rev,clock=at,sources={})
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);one=grade.persist(path,build(u))
            self.assertEqual(grade.persist(path,build(u)),one)
            with self.assertRaisesRegex(ValueError,"discard"):grade.persist(path,build([("unresolved",None),("unresolved",None)],"b"))
            with self.assertRaisesRegex(ValueError,"changed"):grade.persist(path,build([("under",0),u[1]]))
            with self.assertRaisesRegex(ValueError,"regressed"):grade.persist(path,build(u,"b","2026-12-07T01:59Z"))
            two=grade.persist(path,build([("under",0),u[1]],"b","2026-12-08T02:00Z"))
            self.assertNotEqual(one["outcome_commitment"],two["outcome_commitment"])
            self.assertEqual(two["previous_grade_sha256"],grade.hashed(encoded(one)))
            old=path/(grade.hashed(encoded(one))+".json");old.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError,"altered"):grade.reopen(path)

    def test_interrupted_pointer_install_can_resume_only_identical_source(self):
        c,s,d=scope();p=packet();clock="2026-12-07T02:00Z";u,f,h=grade.outcome_units(d,s,c,clock)
        def build(rev):return grade.score(c,p,u,f,h,revision=rev,clock=clock,sources={})
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);one=grade.persist(path,build("a"));(path/"current.json").unlink()
            with self.assertRaisesRegex(ValueError,"unfinished"):grade.persist(path,build("b"))
            self.assertEqual(grade.persist(path,build("a")),one)
            self.assertTrue((path/"current.json").is_file())
