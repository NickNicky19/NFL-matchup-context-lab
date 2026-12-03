import csv
import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest

from lab import external_monitor as monitor
from lab.environment_io import encoded, sha
from lab.release import put, validate_pack

ROSTER = ['season', 'team', 'gsis_id', 'week', 'game_type']
SNAPS = ['season', 'team', 'pfr_player_id', 'week', 'game_type', 'offense_snaps', 'game_id']
PARTICIPATION = ['play_id', 'nflverse_game_id']


def csv_body(fields, rows, compressed):
    file = io.StringIO(newline='')
    writer = csv.writer(file)
    writer.writerow(fields)
    writer.writerows(rows)
    data = file.getvalue().encode()
    return gzip.compress(data, mtime=0) if compressed else data


def asset(family, name, identity, raw=b'data'):
    return {'id':identity, 'name':name, 'state':'uploaded', 'size':len(raw),
            'updated_at':'2026-12-01T00:00:00Z', 'digest':'sha256:' + sha(raw),
            'browser_download_url':monitor.WEB + '/download/' + family + '/' + name}


class CatalogTests(unittest.TestCase):
    def test_paginated_absence_requires_terminal_page_and_valid_origins(self):
        tag = 'pbp_participation'
        page1 = [asset(tag, f'meta{i}', i + 1) for i in range(99)]
        page1.append(asset(tag, 'pbp_participation_2025.csv', 102))
        page2 = [asset(tag, 'pbp_participation_2026.parquet', 103)]
        payloads = [(encoded(page1), '<page2>; rel="next"'), (encoded(page2), '')]
        found = monitor.inventory(tag, 2026, lambda *args: payloads.pop(0))
        self.assertEqual([x['count'] for x in found['pages']], [100, 1])
        self.assertEqual(monitor.process(None,tag,2026,found,None,None,None,None,None),
                         ('Published in other formats',None))
        payloads = [(encoded(page1), ''), (b'[]', '')]
        absent = monitor.inventory(tag, 2026, lambda *args: payloads.pop(0))
        self.assertEqual(absent['matching_assets'], [])
        self.assertEqual(len(absent['pages']), 2)
        old = {'sha256': 'previous'}
        self.assertEqual(monitor.process(None,tag,2026,absent,old,None,None,None,None),
                         ('Absent from release',old))
        with self.assertRaisesRegex(ValueError, 'disappeared'):
            monitor.process(None,'weekly_rosters',2026,absent,old,None,None,None,None)
        payloads = [(encoded(page1), ''), (encoded([page1[0]]), '')]
        with self.assertRaisesRegex(ValueError, 'changed across pages'):
            monitor.inventory(tag, 2026, lambda *args: payloads.pop(0))
        foreign = dict(page2[0],browser_download_url='https://example.com/file.csv')
        with self.assertRaisesRegex(ValueError, 'unexpected origin'):
            monitor.inventory(tag, 2026, lambda *args: (encoded([foreign]),''))
        with self.assertRaisesRegex(ValueError, 'Empty source'):
            monitor.inventory(tag, 2026, lambda *args: (b'[]',''))

    def test_unrecognized_current_year_asset_cannot_certify_absence(self):
        family = 'pbp_participation'
        listings = [asset(family,'pbp_participation_2025.csv',19),asset(family,'new_part_2026.csv',20)]
        found = monitor.inventory(family, 2026, lambda *args:(encoded(listings),''))
        self.assertEqual(monitor.process(None,family,2026,found,None,None,None,None,None)[0],
                         'Unrecognized season filename')


class RollingIntakeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)/'checkout'
        self.root.mkdir()
        self.cache = Path(directory.name)/'private'
        (self.root/'.git').mkdir()
        put(self.root/'site/data/research/manifest.json',{'season':2026})
        self.files, self.flat, self.calls = {}, {}, []
        self.clock_value = '2026-12-03T02:00:00+00:00'
        schema = {}
        for i,(family,(_,prefix,_)) in enumerate(monitor.FAMILIES.items(),1):
            if family == 'pbp_participation':
                fields = PARTICIPATION
                name = prefix + '_2025.csv'
                rows = [[1,'2025_01_AA_BB']]
            elif family == 'snap_counts':
                fields = SNAPS
                name = prefix + '_2026.csv.gz'
                rows = [[2026,'AA','p1',1,'REG',0,'2026_01_AA_BB'],
                        [2026,'BB','p2',1,'REG',23,'2026_01_AA_BB'],
                        [2026,'BB','p3',1,'REG','','2026_01_AA_BB']]
            else:
                fields = ROSTER
                name = prefix + '_2026.csv.gz'
                rows = [[2026,'AA','g1',1,'REG'], [2026,'BB','',1,'REG'],[2026,'AA','g1',1,'REG']]
            data = csv_body(fields, rows, name.endswith('.gz'))
            self.files[name] = data
            self.flat[family] = [asset(family, name, i, data)]
            schema[name] = {'family':family, 'fields':fields}
        put(self.root/'registry/external-inputs.json', {'files':schema})

    def fetch(self, url, limit):
        self.calls.append(url)
        if url.startswith(monitor.API):
            family, = (k for k,(release,_,_) in monitor.FAMILIES.items() if f'/{release}/' in url)
            return encoded(self.flat[family]), ''
        return self.files[url.rsplit('/',1)[-1]], ''

    def run_intake(self, **kwargs):
        return monitor.refresh(self.root, self.cache, self.fetch, lambda:self.clock_value, **kwargs)

    def test_idempotence_chicago_rollover_and_reuse_verified_bytes(self):
        self.assertTrue(self.run_intake())
        path, initial = monitor.latest(self.root,2026)
        self.assertEqual(initial['operating_date'],'2026-12-02')
        self.assertEqual(len(self.calls),7)
        snaps = initial['families']['snap_counts']['qualified']['summary']
        self.assertEqual([snaps[k] for k in ('positive_offense_snaps','zero_offense_snaps','unknown_offense_snaps')],[1,1,1])
        roster = initial['families']['rosters']['qualified']['summary']
        self.assertEqual([roster[k] for k in ('identities','missing_identity_rows','duplicate_identity_rows')],[1,1,1])
        self.assertTrue(self.run_intake())
        self.assertEqual(len(self.calls),7)
        self.assertEqual(monitor.latest(self.root,2026)[0],path)
        catalog = self.root/'public-release-metadata.json'
        listings = [{'id':monitor.FAMILIES[k][0], 'tag_name':k, 'assets':data} for k,data in self.flat.items()]
        put(catalog,listings)
        independent=monitor.verify_catalog(path,catalog)
        self.assertEqual(independent['families']['pbp_participation']['season_assets'],0)
        listings[0]['assets'] = [dict(listings[0]['assets'][0], id=999)]
        put(catalog,listings)
        with self.assertRaisesRegex(ValueError,'differs'):
            monitor.verify_catalog(path,catalog)
        self.clock_value = '2026-12-03T06:10:00+00:00'
        self.assertTrue(self.run_intake())
        self.assertEqual(len(self.calls),11)
        _, next_day = monitor.latest(self.root,2026)
        self.assertEqual(next_day['families']['snap_counts']['status'],'Verified unchanged')
        self.assertEqual(next_day['families']['pbp_participation']['status'],'Absent from release')
        manifest = validate_pack(self.root/'site/data/external_live/index.json')
        self.assertEqual(manifest['datasets'][0]['row_count'],4)
        self.assertEqual(path.read_bytes(),encoded(initial))

    def test_hash_mismatch_retains_good_and_only_failed_family_retries(self):
        self.assertTrue(self.run_intake())
        _, initial = monitor.latest(self.root,2026)
        self.clock_value = '2026-12-04T14:00:00+00:00'
        family = 'snap_counts'
        old = self.flat[family][0]
        self.flat[family][0] = dict(old,digest='sha256:'+'0'*64)
        self.assertFalse(self.run_intake())
        _, failed = monitor.latest(self.root,2026)
        self.assertEqual(failed['families'][family]['qualified'],initial['families'][family]['qualified'])
        self.assertIn('digest',failed['families'][family]['detail'])
        self.assertEqual(len(self.calls),12)
        self.assertFalse(self.run_intake())
        self.assertEqual(len(self.calls),12)
        self.flat[family][0] = old
        self.clock_value = '2026-12-04T14:05:00+00:00'
        self.assertTrue(self.run_intake(retry_degraded=True))
        self.assertEqual(len(self.calls),13)
        self.assertEqual(monitor.latest(self.root,2026)[1]['families'][family]['attempts_today'],2)
        self.assertTrue(self.run_intake(retry_degraded=True))
        self.assertEqual(len(self.calls),13)

    def test_new_participation_binds_game_then_preserves_observed_withdrawal(self):
        tag='pbp_participation'
        before=self.flat[tag][0]
        name = 'pbp_participation_2026.csv'
        raw=csv_body(PARTICIPATION,[[101,'2026_01_JAX_TEN'],[102,'2026_01_JAX_TEN'],[201,'2026_19_JAX_TEN']],False)
        self.flat[tag].append(asset(tag,name,33,raw))
        self.files[name]=raw
        self.assertTrue(self.run_intake())
        _, first=monitor.latest(self.root,2026)
        summary=first['families'][tag]['qualified']['summary']
        self.assertEqual((summary['regular_rows'],summary['outside_regular_season'],summary['games']),(2,1,1))
        self.clock_value = '2026-12-04T14:00:00+00:00'
        self.flat[tag]=[before]
        self.assertTrue(self.run_intake())
        _, current=monitor.latest(self.root,2026)
        self.assertEqual(current['families'][tag]['status'],'Absent from release')
        self.assertEqual(current['families'][tag]['qualified'],first['families'][tag]['qualified'])

    def test_reject_wrong_season_schema_and_invalid_count(self):
        with self.assertRaisesRegex(ValueError,'outside the public checkout'):
            monitor.refresh(self.root,self.root/'site/private-cache',self.fetch,lambda:self.clock_value)
        rows=[([2025,'AA','p1',1,'REG',3,'2026_01_AA_BB'],'Mixed-season'),
              ([2026,'AA','p1',3,'REG',3,'2026_01_AA_BB'],'disagree'),
              ([2026,'AA','p1',1,'REG',-2,'2026_01_AA_BB'],'Invalid offensive')]
        for row,detail in rows:
            with self.subTest(row=row):
                p=self.root/'snaps.csv.gz'
                data=csv_body(SNAPS,[row],True)
                p.write_bytes(data)
                meta=asset('snap_counts',p.name,2,data)
                with self.assertRaisesRegex(ValueError,detail):
                    monitor.summarize(p,meta,'snap_counts',2026,SNAPS)
                with self.assertRaisesRegex(ValueError,'header'):
                    monitor.summarize(p,meta,'snap_counts',2026,['changed'])
