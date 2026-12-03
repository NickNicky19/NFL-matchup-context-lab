import unittest
from lab.workload_study_snaps import forecasts, qualified_snaps, SnapScores


class SnapTests(unittest.TestCase):
    def test_reject_nonpositive_or_conflicting_measurement(self):
        self.assertEqual(qualified_snaps(0,0,74),0)
        self.assertEqual(qualified_snaps(5,.1,50),5)
        for args in ((-1,None,None),(7,None,6),(5,1.1,None),(None,0,None),(True,None,None),(4.1,.8,5)):
            self.assertIsNone(qualified_snaps(*args))

    def test_masking_does_not_impute_missing_targets_or_reduce_actual(self):
        records=[{"snap":20,"targets":2},{"snap":10,"targets":0},{"snap":5,"targets":1}]
        control,model=forecasts(records,"WR")["targets"]
        self.assertEqual(control,1)
        self.assertAlmostEqual(model,1)
        self.assertNotIn("receptions",forecasts(records,"WR"))
        records[-1]["targets"]=6
        self.assertNotIn("targets",forecasts(records,"WR"))

    def test_new_and_ambiguous_membership(self):
        s=SnapScores()
        schedules={1:[dict(game_id="x",home="A",away="B")],2:[dict(game_id="y",home="A",away="B")]}
        row=dict(gsis_id="p",position="WR",snap=25,targets=1,receptions=0)
        current={1:{("x","p","A"):row,("x","p","B"):row},2:{}}
        s.season(2023,schedules,current)
        self.assertEqual(s.ambiguous_memberships,1)
        self.assertFalse(s.summary)
