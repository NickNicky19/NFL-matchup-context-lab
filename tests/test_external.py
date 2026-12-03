import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lab.external import ROOT, partition
from lab.external_diagnostics import environment_pairs
from lab.external_store import exact_mapping, bind_player, number, records, source_file
from lab.venue_evidence import confirmed_roof, hourly_forecast, measurement, qc_flag, site_alias
from lab.release import validate_pack


class SourceContractTests(unittest.TestCase):
    def test_exact_ids_and_roster_for_late_crosswalk(self):
        self.assertEqual(bind_player({'G1'},{'G1'},{'G1'})[1],'Team-week PFR/GSIS')
        self.assertEqual(bind_player(set(),{'G1'},{'G1'})[1],'Later ID crosswalk plus team-week GSIS')
        for week,later,roster in [({'G1'},{'G2'},{'G1','G2'}),(set(),{'G1'},{'G2'}),(set(),set(),{'G1'})]:
            self.assertIsNone(bind_player(week,later,roster)[0])
        self.assertIsNone(exact_mapping({(2026,1,'LA'):{'one','two'}},(2026,1,'LA')))
        self.assertIsNone(exact_mapping({},(2026,1,'LA')))

    def test_zero_missing_and_immutable_file_header(self):
        self.assertEqual(number('0'),0)
        self.assertIsNone(number('NA'))
        self.assertIsNone(number(''))
        with self.assertRaises(ValueError):number('NaN')
        with tempfile.TemporaryDirectory() as t:
            d=Path(t);p=d/'source.csv';raw=b'p,x\nA,0\n';p.write_bytes(raw)
            spec=dict(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),fields=['p','x'])
            self.assertEqual(source_file(d,p.name,spec,False),p)
            with records(p,spec) as stream:self.assertEqual(next(stream),{'p':'A','x':'0'})
            with self.assertRaises(ValueError):
                with records(p,dict(spec,fields=['q','x'])):pass
            p.write_bytes(b'p,x\nA,1\n')
            with self.assertRaises(ValueError):source_file(d,p.name,spec,False)

    def test_alias_and_relocation_are_dated_to_site(self):
        t='2026-12-06T18:00:00Z'
        aliases=[dict(name='Downtown Field',stadium_id='old',until_utc='2020-09-01T00:00:00Z'),
                 dict(name='Downtown Field',stadium_id='new',from_utc='2020-09-01T00:00:00Z')]
        self.assertTrue(site_alias(aliases,'new','Downtown Field',t))
        self.assertFalse(site_alias(aliases,'old','Downtown Field',t))
        self.assertTrue(site_alias(aliases+[aliases[1]],'new','Downtown FIELD',t))
        self.assertFalse(site_alias(aliases+[dict(name='Downtown Field',stadium_id='third')],'new','Downtown Field',t))
        self.assertFalse(site_alias(aliases,'new','Downtown Field','2018-12-01T00:00:00Z'))

    def test_roof_actual_bound_to_game_source_clock_and_window(self):
        t='2026-12-06T17:00:00Z'; kick='2026-12-06T18:00:00Z'
        r=dict(event='E',stadium_id='V',observed_at='2026-12-06T16:50:00Z',first_known_at=t,
               valid_from='2026-12-06T17:30:00Z',valid_until='2026-12-06T22:00:00Z',source='authorized operator',actual_state='open')
        self.assertEqual(confirmed_roof(r,'E','V',t,kick),'open')
        for bad in [None,dict(r,first_known_at=kick),dict(r,actual_state='retractable'),dict(r,valid_until=kick),
                    dict(r,stadium_id='new'),dict(r,event='other'),dict(r,first_known_at=None)]:
            self.assertIsNone(confirmed_roof(bad,'E','V',t,kick))

    def test_model_clock_is_separate_from_public_clock(self):
        game=dict(venue='MetLife Stadium',stadium_id='NYC01',season=2026,week=11,espn='e',home='NYG',away='JAX',kickoff='2026-11-22T21:25Z')
        root='https://single-runs-api.open-meteo.com/v1/forecast?latitude=40.8135&longitude=-74.0744&models=ecmwf_ifs&run='
        spec=dict(url=root+'2026-11-21T00%3A00',observed_at='2026-12-03T00:00Z')
        payload={'latitude':40.8,'longitude':-74.0,'utc_offset_seconds':0,'hourly':{'time':['2026-11-22T21:00'],'temperature_2m':[0]},'hourly_units':{'temperature_2m':'°C'}}
        r=hourly_forecast(payload,spec,game)
        self.assertEqual(r['temperature_c'],0)
        self.assertIsNone(r['first_public_at']);self.assertIsNone(r['observed_at'])
        self.assertNotEqual(r['model_init'],r['collected'])
        with self.assertRaises(ValueError):hourly_forecast(payload,dict(spec,url=root+'2026-11-22T22%3A00'),game)
        with self.assertRaises(ValueError):hourly_forecast(payload,spec,dict(game,stadium_id='moved'))
        with self.assertRaises(ValueError):hourly_forecast(dict(payload,hourly={'time':['2026-11-22T21:00']*2}),spec,game)

    def test_qc_unknowns_duplicates_and_disagreement(self):
        a={'temperature':'0','temperature_Quality_Code':''};b=dict(a,temperature_Quality_Code='1');c=dict(a,temperature='1',temperature_Quality_Code='5')
        self.assertIsNone(measurement([a],'temperature',True));self.assertEqual(measurement([a],'temperature',False),0)
        self.assertEqual(qc_flag([a],'temperature'),'Unreported')
        self.assertEqual(measurement([b,b],'temperature',True),0)
        self.assertIsNone(measurement([b,c],'temperature',True))

    def test_release_vintages_and_field_definitions(self):
        source=json.loads((ROOT/'registry/external-inputs.json').read_text())['files']
        for s in source.values():
            self.assertEqual(len(s['sha256']),64);self.assertTrue(s['fields']);self.assertTrue(s['observed_at']);self.assertTrue(s['source_updated_at'])
        self.assertIn('ngs_passing.csv.gz',source)
        self.assertNotIn('pbp_participation_2026.csv',source)
        self.assertIn('date_pulled',source['ftn_charting_2026.csv']['fields'])
        self.assertIn('dt',source['depth_charts_2026.csv.gz']['fields'])
        self.assertNotIn('dt',source['depth_charts_2024.csv.gz']['fields'])
        self.assertNotIn('date_modified',source['injuries_2026.csv.gz']['fields'])

    def test_public_partition_hashes_and_observed_checkpoint(self):
        path=ROOT/'site/data/external/index.json'; m=validate_pack(path)
        def rows(k):
            t=next(v for v in m['datasets'] if v['id']==k)
            return [r for p in t['partitions'] for r in json.loads((path.parent/p['path']).read_bytes())]
        geo=rows('external_venue_audit');bad=[r for r in geo if r['secondary_status']=='Excluded geographic conflict']
        self.assertEqual([(r['venue'],r['displacement_km']) for r in bad],[('Caesars Superdome',70.312)])
        self.assertTrue(all(r['roof_state'] is None and r['field_exposure']=='UNKNOWN_FIELD_EXPOSURE' for r in geo))
        archived=rows('external_weather_archive');airport=[r for r in archived if r['source'].startswith('NOAA')]
        self.assertEqual(len(airport),11);self.assertTrue(all(r['reported_station_c'] is not None and r['temperature_c'] is None for r in airport))
        self.assertTrue(all(r['first_public_at'] is None for r in archived))
        injuries={r['season']:r for r in rows('external_injury_clocks')}
        self.assertEqual(injuries[2025]['source_dated']+injuries[2026]['source_dated'],0)
        self.assertGreater(injuries[2024]['source_dated'],0)
        self.assertEqual(injuries[2024]['verified_first_known'],0)
        self.assertTrue(all(r['wind_games']>=2 and r['calm_games']>=2 for r in rows('external_weather')))
        self.assertEqual(len(rows('external_weather_summary')),3)
        self.assertEqual(sum(r['status'].startswith('No 2026') for r in rows('external_coverage')),1)


if __name__=='__main__':unittest.main()
