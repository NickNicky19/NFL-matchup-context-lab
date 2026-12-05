import unittest
from copy import deepcopy
from lab.s81_context_clocks import compare

def snapshot(revision, when, kickoff, designation, rec):
    return dict(source=dict(revision=revision,git_committed=when),players=[
        dict(identity=['event','player','O','D','WR'],kickoff=kickoff,designation=designation,
             points=dict(rec=rec,rec_yd=None))])

class PersonnelClockTests(unittest.TestCase):
    def setUp(self):
        self.a = snapshot('a','2026-12-01T00:00:00Z','2026-12-04T00:00:00Z',None,0)
        self.b = snapshot('b','2026-12-02T00:00:00Z','2026-12-04T00:00:00Z','Out',None)

    def test_zero_becomes_missing(self):
        row=compare(self.a,self.b)
        self.assertEqual(row['unflagged_to_flagged'],1)
        self.assertEqual(row['receiving_positions_by_own_or_teammate_change']['own_designation_changed']['rec']['newly_missing'],1)

    def test_right_at_kickoff_excluded(self):
        for source in (self.a,self.b):
            source['players'][0]['kickoff']=self.b['source']['git_committed']
        self.assertEqual(compare(self.a,self.b)['common'],0)

    def test_changed_role_cannot_join(self):
        self.b['players'][0]['identity'][-1]='RB'
        r=compare(self.a,self.b)
        self.assertEqual((r['common'],r['earlier_only'],r['later_only']), (0,1,1))

    def test_repeated_row_and_reversed_revisions_rejected(self):
        with self.assertRaises(ValueError): compare(self.b,self.a)
        self.a['players'].append(deepcopy(self.a['players'][0]))
        with self.assertRaises(ValueError): compare(self.a,self.b)
