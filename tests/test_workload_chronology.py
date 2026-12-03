from dataclasses import replace
import unittest
from lab.chronology import VersionedFact, as_of, calibration_history, HISTORICAL_KINDS, PREGAME_KINDS
from lab.workload_study import (MEAN, RECENT, VOLUME, SeasonState, base_estimators, grade_label, shrink, value)
from lab.workload_study_scores import Pair


def instant(hour):
    return f"2025-11-27T{hour:02}:00:00+00:00"


def past_fact(**patch):
    f=VersionedFact(key=("player","last yards"),value=25,revision="a",kind="historical_actual",
                    season=2025,week=11,source_event_id="prior",observed_at=instant(4),updated_at=instant(5),
                    available_at=instant(6),collected_at=instant(7),persisted_at=instant(8),final_at=instant(4))
    return replace(f,**patch)


def cutoff(**patch):
    return dict(target_season=2025,target_week=12,target_event="target",cutoff=instant(10),issue=instant(11),
                kickoff=instant(15),origin="frozen_week") | patch


class CutoffTests(unittest.TestCase):
    def test_post_cutoff_revision_does_not_replace_eligible_original(self):
        original=past_fact()
        corrected=replace(original,value=0,revision="b",updated_at=instant(11),available_at=instant(11),
                          collected_at=instant(11),persisted_at=instant(11))
        for order in ([original,corrected],[corrected,original]):
            self.assertEqual(as_of(order,**cutoff()),{original.key:25})

    def test_every_historical_kind_enforces_week_and_finality(self):
        for k in HISTORICAL_KINDS:
            fact=past_fact(kind=k,week=12)
            with self.subTest(kind=k):
                self.assertFalse(as_of([fact],**cutoff()))
                self.assertEqual(as_of([fact],**cutoff(origin="registered_within_week"))[fact.key],25)
                self.assertFalse(as_of([replace(fact,source_event_id="target")],**cutoff(origin="registered_within_week")))
                self.assertFalse(as_of([replace(fact,week=11,final_at=instant(9))],**cutoff()))

    def test_pregame_kind_binds_event_and_each_clock(self):
        for k in PREGAME_KINDS:
            fact=past_fact(kind=k,week=12,source_event_id="target",final_at=None)
            self.assertEqual(as_of([fact],**cutoff())[fact.key],25)
            self.assertFalse(as_of([replace(fact,source_event_id="other")],**cutoff()))
            for clock in ("observed_at","updated_at","available_at","collected_at","persisted_at"):
                self.assertFalse(as_of([replace(fact,**{clock:None})],**cutoff()),(k,clock))
            self.assertFalse(as_of([replace(fact,persisted_at=instant(11))],**cutoff()))
            self.assertFalse(as_of([fact],**cutoff(issue=instant(15))))

    def test_asof_conflicts(self):
        a=past_fact()
        with self.assertRaises(ValueError):
            as_of([a,replace(a,value=0)],**cutoff())
        b=replace(a,revision="b",value=0,updated_at=instant(6),available_at=instant(7))
        self.assertEqual(as_of([b,a],**cutoff()),{a.key:0})

    def test_calibration_requires_nonoverlapping_settled_available_older_labels(self):
        record=dict(identity=("g","p"),issued=instant(3),kickoff=instant(5),settled=instant(7),
                    available=instant(8),persisted=instant(9),status="settled",forecast_frozen=True,source_revision="rev",
                    origin_cutoff=instant(2),last_input_available=instant(1),forecast_persisted=instant(4),forecast_sha256="a"*64)
        args=dict(selection_end=instant(2),calibration_end=instant(10),target_cutoff=instant(11))
        self.assertEqual(calibration_history([record],**args),[record["identity"]])
        for changed in (dict(issued=instant(1)),dict(persisted=instant(10)),dict(status="unknown"),
                        dict(settled=None),dict(forecast_frozen=False),dict(source_revision=None),
                        dict(last_input_available=instant(3)),dict(forecast_persisted=instant(5)),dict(forecast_sha256="")):
            self.assertFalse(calibration_history([record|changed],**args))
        with self.assertRaises(ValueError):
            calibration_history([record,record],**args)
        with self.assertRaises(ValueError):
            calibration_history([],**(args|dict(calibration_end=instant(2))))


class WorkloadTests(unittest.TestCase):
    def test_known_components_negative_yards_and_positive_workload(self):
        self.assertIsNone(value({"targets":0,"receptions":0},"catch_rate"))
        self.assertEqual(value({"targets":5,"receptions":0},"catch_rate"),0)
        self.assertIsNone(value({"targets":3,"receptions":4},"catch_rate"))
        self.assertEqual(value({"carries":1,"rushing_yards":-2},"rush_efficiency"),-2)
        self.assertIsNone(value({"carries":False},"carries"))

    def test_no_appearance_imputation_or_shortening_adjustment(self):
        p=dict(event="g",player="p",team="T",role="QB",category="passing_yards")
        key=("g","p","T")
        self.assertIsNone(grade_label(p,{})[0])
        self.assertEqual(grade_label(p,{key:{"position":"QB","attempts":5,"passing_yards":20}}),(20,"known"))
        self.assertIsNone(grade_label(p,{key:{"position":"QB","attempts":0,"passing_yards":0}})[0])
        self.assertEqual(grade_label(p,{key:{"position":"QB","attempts":5,"passing_yards":0}}),(0,"known"))

    def test_shrinkage_and_minimums(self):
        self.assertIsNone(shrink(2,2))
        self.assertEqual(shrink(4,3),1.25)
        self.assertEqual(shrink(0,80),.75)
        self.assertEqual(base_estimators([{"attempts":2},{"attempts":1}],"QB","attempts"),{})

    def test_earlier_appearances_define_the_roster(self):
        s=SeasonState(2025,{("QB","attempts"):29.5})
        def g(w):
            return dict(season=2025,week=w,game_id=str(w),home="A",away="B",
                        kickoff=f"2025-09-{w*2:02}T20:00:00Z")
        def r(w):
            return dict(team="A",opponent="B",gsis_id="10",game_id=str(w),position="QB",
                        attempts=20+w,completions=17,passing_yards=200)
        self.assertEqual(s.forecast_week(1,[g(1)]),[])
        for w in (1,2,3):
            s.learn(w,[g(w)],[r(w)])
        predictions=s.forecast_week(4,[g(4)])
        p=next(r for r in predictions if r["category"]=="attempts")
        self.assertEqual((p["points"][MEAN],p["points"][RECENT]),(22,22))
        self.assertLess(p["probabilities"]["threshold-player-empirical-v1"],.5)
        with self.assertRaises(ValueError):
            s.forecast_week(5,[g(5)])
        with self.assertRaises(ValueError):
            s.learn(4,[g(4)],[r(4),r(4)])
        with self.assertRaises(ValueError):
            s.forecast_week(4,[g(4)|{"kickoff":g(3)["kickoff"]}])

    def test_pairing_abstention_and_cluster(self):
        p=dict(event="g",week=7,season=2024,player="p")
        pair=Pair()
        for actual,base,cand in [(0,1,2),(2,1,None),(None,1,2)]:
            pair.add(p,actual,base,cand,"point",True)
        result=pair.summary("point")
        self.assertEqual((result["attempted"],result["known_labels"],result["joint_points"],
                          result["matched"],result["paired_delta"],result["known_zero"]),(3,2,2,1,1,1))
        self.assertIsNone(result["game_ci_low"])
