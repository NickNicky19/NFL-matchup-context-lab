import unittest
from lab import point_witness as gate
from lab.origin_audit import HELD,OBSERVED


class TestPointWitness(unittest.TestCase):
    def setUp(self):
        self.r={'revision':'a'*40,'canonical_origin_sha256':'e'*64,'first_captured_at':'2026-12-02T12:05Z',
                'first_lab_persistence':dict(commit='b'*40,git_committed_at='2026-12-02T12:06Z')}
        self.w=dict(schema='lab-point-github-witness-v1',lab_commit='b'*40,
                    kind='GitHub push event observed on main',available_at='2026-12-03T12:02Z',
                    evidence_url='https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/123',
                    **{k:self.r[k] for k in ('revision','canonical_origin_sha256','first_captured_at')})
        self.origin={'points':[['a','1','rec',2,'2026-12-03T12:01Z',OBSERVED],
                               ['b','1','rec',3,'2026-12-04T12:01Z',OBSERVED]]}

    def test_only_independently_witnessed_pre_kickoff_points_enter_grading(self):
        before,_=gate.apply(self.origin,self.r,None)
        after,evidence=gate.apply(self.origin,self.r,self.w)
        self.assertEqual([r[-1] for r in before['points']],[HELD,HELD])
        self.assertEqual([r[-1] for r in after['points']],[HELD,OBSERVED])
        self.assertEqual(evidence['grading_scopes'],{HELD:1,OBSERVED:1})
        self.assertEqual(self.origin['points'][0][-1],OBSERVED)

    def test_backdate_wrong_branch_source_and_wrong_origin_reject(self):
        for patch in [{'available_at':'2026-12-02T12:00Z'}, {'lab_commit':'c'*40},
                      {'canonical_origin_sha256':'f'*64},{'evidence_url':'https://example.org/1'},
                      {'kind':'Unauthenticated assertion'}]:
            with self.assertRaises(ValueError):
                gate.verify_proof(self.w|patch,self.r)
