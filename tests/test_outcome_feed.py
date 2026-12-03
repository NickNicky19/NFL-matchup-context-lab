import copy
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import outcome_feed as feed, sources
from lab.evaluate import instant
from lab.forward import grade_verified
from lab.freshness import freshness

KICK='2026-12-04T01:15:00+00:00'
OBS='2026-12-05T03:00:00+00:00'
REV='c'*40
HEAD='d'*40


def raw_week(stats,*,state='post',kickoff=KICK,week=13,missing=False):
    game=dict(id='200',kickoff=kickoff,state=state,completed=state=='post',home='LA',away='SF',detail='Final' if state=='post' else state)
    row=dict(id='10',name='Fixture',pos='WR',team='LAR',opp='SF',game_id='200',home=True,st=stats)
    return feed.encode(dict(season=2026,week=week,games=[game],players=[] if missing else [row]))


def record(raw,rev=REV,previous=None,at=OBS,week=13):
    return dict(schema='lab-week-outcome-v1',season=2026,week=week,source_repository=sources.REPO,
                path=feed.weekly_path(2026,week),observed_head=HEAD,root_tree='e'*40,first_observed_at=at,
                previous=previous,state='FILE_PRESENT' if raw else 'FILE_ABSENT',
                source_committed_at='2026-12-05T01:00:00Z' if raw else None,
                file_revision=rev if raw else None,git_blob=sources.git_blob(raw) if raw else None,
                sha256=feed.digest(raw) if raw else None,bytes=len(raw) if raw else None)


def book_for(*raws):
    return feed.OutcomeBook({(2026,13):[feed.parse_week(record(raw,rev),raw) for rev,raw in
              zip(('a'*40,'b'*40,'c'*40,'d'*40),raws)]})


def lookup(book,cat='rec',week=13):
    return book.lookup(2026,week,'200','10',cat,KICK)


class OutcomesTest(unittest.TestCase):
    def test_partial_regression_retains_verified_zero_and_source(self):
        older=raw_week({'gp':1,'rec':0,'rec_yd':4,'rush_yd':0})
        changed=raw_week({'gp':1,'rec_yd':7})
        book=book_for(older,changed)
        zero=lookup(book)
        self.assertEqual((zero['actual'],zero['source_revision'],zero['retained']),(0,'a'*40,True))
        self.assertEqual(lookup(book,'rec_yd')['actual'],7)
        # A sum needs both components in the same qualified revision.
        self.assertEqual(lookup(book,'rush_rec_yd')['actual'],4)
        self.assertIsNone(lookup(book,'pass_int')['actual'])
        self.assertEqual(lookup(book_for(older,raw_week({},missing=True)))['actual'],0)
        self.assertTrue(lookup(book_for(older,None))['retained'])
        self.assertEqual(lookup(book,week=14)['state'],'UNRESOLVED')

    def test_correction_updates_known_and_preserves_revision_cases(self):
        first=raw_week({'gp':1,'rec':2})
        later=raw_week({'off_snp':7,'rec':0})
        a,b=book_for(first),book_for(first,later)
        self.assertEqual(lookup(a)['actual'],2)
        self.assertEqual((lookup(b)['actual'],lookup(b)['source_revision'],lookup(b)['retained']),(0,'b'*40,False))
        origin=dict(season=2026,week=13,model='fixed',revision='f'*40,issued_at='2026-12-02T12:00Z',
                    first_captured_at='2026-12-02T13:00Z',points=[['200','10','rec',1.5,KICK,'OBSERVED_PREGAME']])
        frozen=copy.deepcopy(origin)
        with TemporaryDirectory() as path:
            p=Path(path)
            grades=[grade_verified([origin],v) for v in (a,b)]
            receipts=[feed.grade_snapshot(origin,book,grade,private_cache=p) for book,grade in zip((a,b),grades)]
            self.assertNotEqual(receipts[0][0],receipts[1][0])
            for rel,body in receipts:
                d=json.loads(body)
                self.assertEqual(d['case_count'],1)
                self.assertEqual(feed.digest((p/'point-grades'/(d['private_cases_sha256']+'.json')).read_bytes()),d['private_cases_sha256'])
            self.assertEqual([g[0]['mae'] for g in grades],[.5,1.5])
        self.assertEqual(origin,frozen)

    def test_postponement_kickoff_and_cancel_do_not_inherit_a_final(self):
        old=raw_week({'gp':1,'rec':3})
        for raw,expected in [(raw_week({},state='cancelled'),'GAME_CANCELLED'),(raw_week({},state='suspended'),'GAME_INTERRUPTED'),
                         (raw_week({},state='in'),'NOT_FINAL'),(raw_week({},kickoff='2026-12-04T02:00Z'),'KICKOFF_CONFLICT')]:
            case=lookup(book_for(old,raw))
            self.assertEqual((case['state'],case['actual']), (expected,None))

    def test_native_zero_is_distinct_from_action_dnp_and_missing(self):
        for stats in ({'rec':0},{'gp':0,'rec':0},{'off_snp':0},{}):
            case=lookup(book_for(raw_week(stats)))
            self.assertEqual((case['actual'],case['appearance'],case['state']),(None,'UNKNOWN','UNRESOLVED'))
        self.assertEqual(lookup(book_for(raw_week({'gp':1,'rec':0})))['actual'],0)
        self.assertIsNone(lookup(book_for(raw_week({'gp':1})))['actual'])

    def test_missing_final_then_delayed_file_and_identity_conflict(self):
        self.assertEqual(lookup(book_for(None,raw_week({'gp':1,'rec':1})))['actual'],1)
        conflict=raw_week({'_presence':{'original_row':{'player_id':'12','stats':{'gp':1,'rec':3}}}})
        self.assertEqual(lookup(book_for(raw_week({'gp':1,'rec':1}),conflict))['state'],'SOURCE_IDENTITY_CONFLICT')
        future=raw_week({},kickoff='2026-12-06T01:00Z')
        with self.assertRaisesRegex(ValueError,'before kickoff'):feed.parse_week(record(future),future)
        with self.assertRaisesRegex(ValueError,'season/week'):feed.parse_week(record(raw_week({},week=12)),raw_week({},week=12))

    def test_separate_file_revision_when_the_forecast_does_not_change(self):
        with TemporaryDirectory() as path:
            cache=Path(path)/'cache'; release=Path(path)/'release'
            first=raw_week({'gp':1,'rec':0}); second=raw_week({'gp':1,'rec':1})
            forecast='f'*40
            revisions=[]
            for i,(raw,revision) in enumerate([(first,'a'*40),(second,'b'*40),(second,'b'*40)]):
                observed=(instant(OBS)+timedelta(minutes=i)).isoformat()
                entries={'2026_w13.json':dict(sha=sources.git_blob(raw),size=len(raw),type='blob')}
                def metadata(url):
                    self.assertIn('path=output%2Fdata%2Fweeks',url)
                    return [dict(sha=revision,commit={'committer':{'date':'2026-12-05T02:00Z'}})]
                with patch.object(feed,'pinned_week_index',return_value=('e'*40,entries,OBS)):
                    book,changes=feed.collect(release,cache,HEAD,[(2026,13)],now=observed,get=metadata,read=lambda _:raw)
                for rel,data in changes.items():sources.immutable_write(release/rel,data)
                revisions.append((forecast,lookup(book)['source_revision'],lookup(book)['actual'],len(changes)))
            self.assertEqual(revisions,[(forecast,'a'*40,0,1),(forecast,'b'*40,1,1),(forecast,'b'*40,1,0)])
            directory=release/'outcomes/2026/w13'
            current=feed.history(directory)
            (release/feed.receipt_path(current[0])).unlink()
            with self.assertRaisesRegex(ValueError,'predecessor'):feed.history(directory)

    def test_content_digests_duplicates_and_basis(self):
        b=json.loads(raw_week({'gp':1}))
        b['players']*=2
        raw=feed.encode(b)
        with self.assertRaisesRegex(ValueError,'Duplicate'):feed.parse_week(record(raw),raw)
        with self.assertRaisesRegex(ValueError,'disagree'):feed.parse_week(record(raw),raw+b' ')
        early='2026-12-03T18:00Z'
        self.assertEqual(freshness(None,early,hours=6)[1],'Original clock unavailable')
        self.assertEqual(freshness(OBS,early,hours=6)[1],'Clock follows check')
        self.assertEqual(freshness(early,OBS,hours=6)[1],'Review source age')
        self.assertEqual(freshness(early,OBS,hours=6,kickoff=KICK)[1],'Game has started')

    def test_authenticated_dnp_counts_once_in_statistical_coverage(self):
        origin=dict(season=2026,week=13,model='fixture',revision='a'*40,issued_at='2026-12-02T12:00Z',
                    first_captured_at='2026-12-02T13:00Z',points=[['200','10','rec',1,KICK,'OBSERVED_PREGAME']])
        book=book_for(raw_week({'gp':1}))
        with patch.object(book,'lookup',return_value=dict(state='DNP',appearance='DNP',actual=None,final=True)):
            row,=grade_verified([origin],book)
            self.assertEqual((row['statistical_dnp'],row['known'],row['unknown'],row['positive_appearance']),(1,0,1,0))

    def test_independent_head_tree_bytes_required(self):
        tree='a'*40
        def get(url):
            if '/git/commits/' in url:return {'sha':HEAD,'tree':{'sha':tree},'committer':{'date':OBS}}
            return {'sha':tree,'truncated':False,'tree':[]}
        with TemporaryDirectory() as d,self.assertRaisesRegex(ValueError,'tree identity'):
            feed.pinned_week_index(HEAD,Path(d),get)
