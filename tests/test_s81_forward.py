import unittest
from unittest.mock import patch

from lab import s81_forward as f


class ForwardEvidence(unittest.TestCase):
    def test_zero_fill_and_unavailable_slates_are_distinct(self):
        pre=dict(requested_season=2026,requested_week=14,observed_season=2026,
                 observed_week=13,board_revision='a'*40,board_sha256='b'*64,
                 qualified=False,observed_at='2026-12-05T06:03:00Z')
        lookup=dict(url="https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/commits?path=output%2Fdata%2Fweek.json&sha=main&per_page=1",
                    http_status=200,read_completed='2026-12-05T06:01:00Z')
        board=dict(url=f"https://raw.githubusercontent.com/NickNicky19/nicks-expert-nfl-picks/{'a'*40}/output/data/week.json",
                   http_status=200,read_started='2026-12-05T06:02:00Z',read_completed=pre['observed_at'],response_sha256='b'*64)
        self.assertFalse(f.preflight_record(pre,[lookup,board])['qualified'])
        for field,value in [('qualified',True),('board_sha256','c'*64),('observed_week',14),('observed_at','2026-12-04T17:00:00Z')]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                f.preflight_record(dict(pre,**{field:value}),[lookup,board])
        with self.assertRaisesRegex(ValueError,'advance the registered'):
            f.preflight_record(dict(pre,observed_week=14,qualified=True),[lookup,board])
        with self.assertRaises(ValueError):
            f.preflight_record(pre,[lookup,dict(board,url=board['url'].replace('/output/', '/wrong/'))])

    def test_source_availability_precedes_side_and_deduplication(self):
        template=dict(athlete='p',game='g',category='rec',native=True,primary=True,gated=True,timely=True,literal=True,website_side='under')
        rows=[dict(template,case='1'),dict(template,case='2'),dict(template,case='3',athlete='x',timely=False),
              dict(template,case='4',athlete='y',website_side=None),dict(template,case='5',athlete='z',primary=False,gated=False)]
        total=f.summarize_coverage(rows)[0]
        self.assertEqual((total['witnessed_terms'],total['common_before_side'],total['common_athletes'],total['eligible_website_under'],total['website_abstain']),(5,3,2,2,1))
        self.assertEqual(total['first_six_capacity_ceiling'],dict(over=0,under=1))
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            f.summarize_coverage(rows+rows[:1])

    def test_unexpected_witness_or_unwitnessed_issue_blocks_empty_report(self):
        for name in ("issue","witness"):
            with self.subTest(name=name),patch('lab.s81_forward.subprocess.check_output', return_value=f'releases/section79/forward/2026/w14/{name}.json\n'):
                with self.assertRaisesRegex(ValueError,'exists'):
                    f.witnessed_files('a'*40)

    def test_registered_priors_remain_immutable(self):
        for path,(_,expected) in f.REGISTRATIONS.items():
            self.assertEqual(f.hashed((f.ROOT/path).read_bytes()),expected)
        with self.assertRaisesRegex(ValueError,'Missing original'):
            f.check_registrations([])
