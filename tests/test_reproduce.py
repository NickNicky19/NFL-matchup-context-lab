from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from lab.reproduce import PRIMARY, rank
from lab.reproduce_evaluation import alpha_point, cluster_mae_interval, metrics, settlement
from lab.reproduce_inputs import LOCK, Inputs, validated
from lab.reproduce_rates import (Comparable, Observation, Prior, RateDiagnostic, current_factors,
                                 native_value, observations, omit_one_game_range, verified_int_overlay)

ROOT = Path(__file__).resolve().parents[1]


def game(game_id, kickoff="2026-10-01T00:30:00Z"):
    return {"id": game_id, "home": "NYG", "away": "PHI", "completed": True,
            "state": "post", "kickoff": kickoff, "home_score": 7, "away_score": 0}


def player(pid, event, stats=None):
    return {"id": pid, "pos": "QB", "team": "NYG", "opp": "PHI", "name":"Test QB",
            "game_id": event, "st": stats or {}, "props": [{"key": "pass_yd", "mf": 1.0, "adj": 2.0}]}


def board(week, game_rows, players):
    return dict(week=week, season=2026, games=game_rows, players=players, generated_at="2026-10-02T00:00:00Z")


class StrengthTests(unittest.TestCase):
    def test_half_rounds_factor_before_final_point(self):
        self.assertEqual(alpha_point("pass_yd", 254.55, 1.063, .5), 262.44)
        self.assertEqual(alpha_point("pass_yd", 254.55, 1.063, 1), 270.59)
        self.assertEqual(alpha_point("pass_yd", 254.55, 1.063, 0), 254.55)

    def test_category_and_nominal_contract(self):
        for c in ("anytime_td", "fpts", "unrecognized"):
            with self.subTest(category=c), self.assertRaises(ValueError):
                alpha_point(c, 2.1, 1, .5)
        for invalid in (True, 0.4):
            with self.assertRaises(ValueError):
                alpha_point("rec_yd", 12.3, 1.0, invalid)
        for factor in (.749, 1.251, 1.00001):
            with self.assertRaises(ValueError):
                alpha_point("rec_yd", 12.3, factor, 1)
        self.assertIsNone(alpha_point("rec", -1, 1, 1))
        self.assertIsNone(alpha_point("rush_yd", None, 1, 0))
        self.assertEqual(alpha_point("rush_yd", -1, 1, 1), -1)

    def test_ties_and_interception_pressure(self):
        rows = [dict(model=PRIMARY, week=4, position="QB", category=c, factor=f)
                for c in ("pass_yd", "pass_int") for f in (0.8, 0.8, None, 1.15)]
        rank(rows)
        self.assertEqual([r["rank"] for r in rows], [1,1,None,3,2,2,None,1])


class RateReproductionTests(unittest.TestCase):
    def test_denominator_thresholds_differ(self):
        p = Prior(2, 6, 29)
        self.assertIsNone(p.rate("pass_yd"))
        self.assertIsNotNone(p.rate("pass_yd", True))
        self.assertIsNotNone(Prior(2, 0.1, 30).rate("pass_yd"))
        self.assertIsNone(Prior(2, 0, 30).rate("pass_int"))

    def test_missing_components_preserve_unknown_and_known_zero(self):
        self.assertIsNone(native_value({"rush_yd": 0}, "rush_rec_yd"))
        self.assertEqual(native_value({"rush_yd": -1,"rec_yd":1}, "rush_rec_yd"), 0)
        self.assertIsNone(native_value({"pass_int": False}, "pass_int"))
        self.assertEqual(native_value({"pass_int": 0}, "pass_int"), 0)

    def test_v0_coverage_gate_only_applies_to_v0(self):
        def seed(state):
            state.peers["PHI","QB","pass_yd"] = [
                Comparable(week,str(week),"11",5.0, 10.0 if week <= 3 else None, 3)
                for week in range(1, 6)]
        v0, oar = RateDiagnostic(PRIMARY), RateDiagnostic()
        for s in (v0,oar):
            seed(s)
        self.assertIsNone(v0.estimate("PHI","QB","pass_yd").factor)
        self.assertIsNotNone(oar.estimate("PHI","QB","pass_yd").factor)

    def test_distinct_games_and_clipping(self):
        s = RateDiagnostic()
        s.peers["PHI","QB","pass_yd"] = [Comparable(2, "X", str(i), 5, 200, 3) for i in range(4)]
        self.assertIsNone(s.estimate("PHI","QB","pass_yd").factor)
        s.peers["PHI","QB","pass_yd"] += [Comparable(week, str(week),"x",5,200,3) for week in range(3,6)]
        self.assertEqual(s.estimate("PHI","QB","pass_yd").factor, 1.25)
        self.assertEqual(omit_one_game_range(s,"PHI","QB","pass_yd",5), (1.25,1.25))

    def test_weeks_frozen_before_learning_full_shortened_result(self):
        s = RateDiagnostic()
        shortened = lambda w: Observation(w,str(w),"11","QB","NYG","PHI",{"off_snp":6,"pass_att":5,"pass_yd":20})
        for week in (1,2,3):
            s.learn_week(week, [shortened(week)])
        self.assertEqual(s.priors["11","QB","pass_yd"].total, 60)
        self.assertEqual(s.priors["11","QB","pass_yd"].workload, 15)
        with self.assertRaises(ValueError):
            s.player(shortened(3), "pass_yd")
        with self.assertRaises(ValueError):
            s.learn_week(5, [shortened(5)])

    def test_identity_collision_and_contradiction(self):
        p=player("1","X")
        with self.assertRaises(ValueError):
            observations(board(1,[game("X")],[p,p]),2026,1)
        with self.assertRaises(ValueError):
            observations(board(1,[game("X")],[dict(p,opp="NYG")]),2026,1)
        with self.assertRaises(ValueError):
            observations(board(1,[game("X")],[p]),2025,1)

    def test_int_overlay_requires_same_season_identity_and_cutoff(self):
        original = Observation(1,"X","11","QB","NYG","PHI",{"off_snp": 6, "pass_yd":20})
        admitted = dict(identity=[2026,1,"X","11","pass_int"],state="SUPPLEMENTAL_KNOWN",
                        source=dict(value=0,team="NYG",opponent="PHI",available_at="2026-10-01T10:00:00Z"))
        manifest = dict(cutoff="2026-10-01T12:00:00Z",admission=dict(records=[admitted]))
        repair,count=verified_int_overlay(manifest,{1:[original]},2026)
        self.assertEqual(count,1)
        self.assertEqual(repair[1][0].stats["pass_int"],0)
        self.assertNotIn("pass_int",original.stats)
        admitted["source"]["available_at"]="2026-10-02T10:00:00Z"
        self.assertEqual(verified_int_overlay(manifest,{1:[original]},2026)[1],0)

    def test_live_regeneration_preserves_missing_and_rejects_bad_weeks(self):
        first = board(1,[game("prior")],[player("1","prior",dict(off_snp=16, pass_att=6, pass_yd=33))])
        future = dict(game("next","2026-10-03T00:00:00Z"),state="pre",completed=False)
        b = board(2,[future],[player("1","next")])
        r = current_factors(b,{1:first})
        self.assertEqual(len(r["rows"]),2)
        self.assertTrue(all(row["factor"] is None for row in r["rows"]))
        with self.assertRaises(ValueError):
            current_factors(b,{})
        b["games"][0]["kickoff"]="2026-10-01T10:00:00Z"
        self.assertEqual(current_factors(b,{1:first})["current_targets"],0)
        b["history_admission"]={"feature_input":{"bytes":2,"sha256":"wrong"}}
        with self.assertRaises(ValueError):
            current_factors(b,{1:first},b"{}")

    def test_legacy_postgames_without_completed_flag(self):
        g = game("prior")
        del g["completed"]
        first=board(1,[g],[player("1","prior")])
        target=board(2,[dict(game("next","2026-10-06T00:00:00Z"),completed=False,state="pre")],[player("1","next")])
        self.assertEqual(current_factors(target,{1:first})["current_targets"],1)
        first["games"][0]["away_score"]=None
        with self.assertRaises(ValueError):
            current_factors(target,{1:first})


class ReplayEvaluationTests(unittest.TestCase):
    def test_cluster_draws_and_missingness(self):
        rows=[dict(event=g, actual=y, grade=grade, none=3.0, pilot=2.0)
              for g,y,grade in [("a",0,"native"),("a",0,"native"),("b",0,"native"),("c",None,"unknown"),("d",None,"dnp")]]
        m=metrics(rows,"none")
        self.assertEqual((m["known"],m["games"],m["dnp"],m["missing_actual"]),(3,2,1,1))
        ci=cluster_mae_interval(rows,"pilot","none",draws=20)
        self.assertEqual((ci["low"],ci["high"]),(-1.0,-1.0))

    def test_settlement_unknown_dnp_push(self):
        self.assertEqual(settlement("under",0,0,"native"),"push")
        self.assertEqual(settlement("under",0,0.5,"native"),"hit")
        self.assertEqual(settlement("under",None,0.5,"unknown"),"unresolved")
        self.assertEqual(settlement("over",None,0.5,"dnp"),"dnp")

    def test_public_partition_hashes_and_known_study_anchors(self):
        data=ROOT/"site/data/studies"
        manifest=json.loads((data/"index.json").read_bytes())
        for ds in manifest["datasets"]:
            self.assertEqual(sum(p["rows"] for p in ds["partitions"]), ds["row_count"])
            for p in ds["partitions"]:
                self.assertEqual(hashlib.sha256((data/p["path"]).read_bytes()).hexdigest(),p["sha256"])
        tickets=[r for f in (data/"top_picks").glob("*.json") for r in json.loads(f.read_bytes()) if r["side"]=="under"]
        for strength, wins, losses in (("0",31,14),("0.5",34,11),("1",36,9)):
            selected=[r for r in tickets if r["strength"]==strength]
            self.assertEqual([sum(r[k] for r in selected) for k in ("hit","miss","unresolved","all_six_hit")],[wins,losses,3,1])

    def test_input_hashes_are_bound(self):
        r=json.loads(LOCK.read_bytes())["inputs"][0]
        with self.assertRaises(ValueError):
            validated(b"{}",r)
