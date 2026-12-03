"""Rebuild the external-source inventory, private research database and public summaries."""
from collections import defaultdict
from contextlib import closing
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .environment_io import encoded, sealed, sha
from .external_store import build, verify_file
from .external_diagnostics import chart_coverage, depth_rows, environment_pairs, source_coverage, workload_rows
from .release import validate_pack
from .venue_evidence import archive_rows, venue_rows

ROOT = Path(__file__).resolve().parents[1]
NFL = 'https://github.com/nflverse/nflverse-data'
NOAA = 'https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly'
FAA = 'https://www.faa.gov/uas/getting_started/where_can_i_fly/airspace_restrictions/sports_stadiums'
DEFINITIONS = {
    'external_sources':('External source registry','Source versions, historical and current coverage, shared upstream providers, permissions and expected delivery. A verified release only authenticates the captured vintage.',NFL,'source status identity fields coverage cadence source_updated collected availability shared_origin ecosystem_use incremental_value limitations rights version source_url'),
    'external_coverage':('Observed releases and coverage','Counts use exact pinned bytes. Inventory-only rows are inspected inputs and independently imported in the baseline where indicated. Current season is censored at W13. Outside-scope includes postseason, later weeks or aggregate week zero.',NFL,'source asset season first_week last_week source_rows retained unresolved outside_scope inventory_only release_updated collected status'),
    'external_workload':('Player workload and tracking coverage','Exact event, player and team bindings by source. Positions come from same-team weekly rosters. Later ID bridges require the same GSIS on the weekly roster. Sources include NFL NGS, PFR via nflverse and ffverse ffopportunity (CC BY-SA 4.0).',NFL,'kind team position season games players records late_id_bridge status'),
    'external_depth':('Depth chart coverage','The 2024 weekly format and 2025+ timestamped team formats are counted separately. Counts refer to provider slots and source-loaded observations. Source clocks and historical public availability have separate meanings.',NFL+'/releases/tag/depth_charts','team season source_slots identified_players unidentified_slots timestamped_snapshots first_timestamp last_timestamp weeks_labeled status'),
    'external_charting':('Play charting and participation','Distinct play coverage of formations, route fields, motion and pressures. FTN Data via nflverse. Derived counts available under CC BY-SA 4.0. A recorded route type does not identify every receiver’s route on a play.',NFL+'/releases/tag/ftn_charting','season week kind source_plays games known_box known_rushers known_motion known_route known_coverage source status'),
    'external_weather':('Player efficiency in wind','Paired player-seasons, with at least two games in both wind ranges. Rates pool yards per observed positive opportunity. High wind is ≥15 mph. Calm is 0–7 mph. Sample depends on played games and schedule-reported wind.',NFL,'player position category season denominator wind_games calm_games wind_opportunities calm_opportunities high_wind_rate calm_rate difference status'),
    'external_weather_summary':('Within-player wind comparisons','Mean paired player-season rate differences and percentile intervals from 10,000 whole-season resamples. Nine seasons are available. No pregame coefficient has been qualified.',NFL,'category position denominator player_seasons players season_blocks difference lower_95 upper_95 status'),
    'external_weather_archive':('Weather archives at MetLife','NOAA GHCNh reported values retain their element QC code. Qualified temperature and wind require all QC checks passed. Deltas compare same-station GHCNh minus Iowa Mesonet ASOS (°F). Model grid values credit Open-Meteo, NOAA/NCEP or ECMWF under CC BY 4.0. Each row keeps distinct observation, model initialization, valid and retrieval times.',NOAA,'source season week team opponent event venue kickoff observed_at model_init valid_at first_public_at collected lead distance_km temperature_c wind_ms grid_wind_kmh temperature_delta_f reported_station_c reported_station_wind_ms reported_delta_f temperature_qc wind_qc station_rows status source_url'),
    'external_venue_audit':('Venue identity and field exposure','Game-specific identity is required. The FAA facility center is primary. A second coordinate over 1 km away is excluded. An observed schedule roof code, nearby station or stadium design cannot authenticate actual field exposure.',FAA,'venue team opponent season week event stadium_id kickoff primary secondary displacement_km secondary_status schedule_roof roof_state field_exposure status'),
    'external_injury_clocks':('Injury report timestamp coverage','Each retained row is counted at its own vintage. Legacy source-updated clocks and original availability are separate. Newer weekly releases removed the earlier source timestamp field.',NFL+'/releases/tag/injuries','season reports linked source_dated verified_first_known first_update last_update status'),
}


def file_sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def open_readonly(path):
    conn=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    conn.row_factory=sqlite3.Row
    return conn


def make_database(cache, dest, files, fetch):
    dest.parent.mkdir(parents=True,exist_ok=True)
    builder=sha(Path(__file__).with_name('external_store.py').read_bytes())
    generation=sha(encoded(files)+builder.encode())
    if not dest.exists():
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as handle:
            temp=Path(handle.name)
        try:
            with closing(sqlite3.connect(temp)) as db:
                build(db,cache,files,fetch)
                db.execute('CREATE TABLE generation(id TEXT PRIMARY KEY)')
                db.execute('INSERT INTO generation VALUES(?)',(generation,))
                db.commit()
                if db.execute('PRAGMA integrity_check').fetchone()!=('ok',):
                    raise ValueError('Invalid private database build')
            try:os.link(temp,dest)
            except FileExistsError:pass
        finally:temp.unlink(missing_ok=True)
    with closing(open_readonly(dest)) as db:
        if db.execute('SELECT id FROM generation').fetchone()[0]!=generation:
            raise ValueError('Private destination belongs to another source/build generation')
        if dict(db.execute('SELECT name,digest FROM source'))!={n:s['sha256'] for n,s in files.items()}:
            raise ValueError('Missing or different locked source in database')
    return generation


def partition(root, id_, data):
    title,description,source,fields=DEFINITIONS[id_]
    keys=fields.split()
    groups=defaultdict(list)
    for row in data:
        groups[row.get('season')].append({k:row.get(k) for k in keys})
    if not data:
        raise ValueError('Unexpected empty public dataset: '+id_)
    parts=[]
    for year,group in sorted(groups.items(),key=lambda x:x[0] or 0):
        for start in range(0,len(group),600):
            page=group[start:start+600]
            raw=encoded(page)
            h=sha(raw)
            path=f'{id_}/{year or "inventory"}-{h[:14]}.json'
            sealed(root/path,raw)
            parts.append(dict(path=path,bytes=len(raw),sha256=h,season=year,week=None,rows=len(page)))
    return dict(id=id_,title=title,description=description,source_url=source,status='Research',
                columns=[dict(key=k,label=k.replace('_',' ').capitalize()) for k in keys],row_count=len(data),partitions=parts)


def injury_clocks(history):
    sql='''SELECT season, COUNT(*) reports, COUNT(event_id) linked, COUNT(source_updated_at) source_dated,
               COUNT(pregame_availability) verified_first_known, MIN(source_updated_at) first_update,
               MAX(source_updated_at) last_update FROM injury_report GROUP BY season ORDER BY season'''
    return [dict(row,status='Historical release') for row in history.execute(sql)]


def fact_summary(db):
    sql='''SELECT e.season,f.kind,COUNT(*) records,COUNT(DISTINCT f.gsis) players, COUNT(DISTINCT f.event) games,
            SUM(f.binding='Later ID crosswalk plus team-week GSIS') bridged
            FROM player_fact f JOIN event e ON f.event=e.id GROUP BY e.season,f.kind ORDER BY e.season,f.kind'''
    facts=[dict(r) for r in db.execute(sql)]
    duplicates={}
    for table,identity in [('plays','event,play_id'),('chart','event,play_id,kind'),('player_fact','event,gsis,kind,team')]:
        duplicates[table]=db.execute(f'SELECT COUNT(*) FROM (SELECT 1 FROM {table} GROUP BY {identity} HAVING count(*)>1)').fetchone()[0]
    if any(duplicates.values()):raise ValueError('Unreconciled duplicate identities in a derived research domain')
    return facts,duplicates


def run(cache, history_path, database, out, receipt, fetch=False):
    cache.mkdir(parents=True,exist_ok=True)
    locks={k:json.loads((ROOT/'registry'/('external-'+k+'.json')).read_bytes()) for k in ('sources','inputs','weather','study')}
    files=locks['inputs']['files']
    for name,spec in files.items():
        if (cache/name).exists():verify_file(cache/name,spec)
    if file_sha(history_path)!=locks['weather']['history_sha256']:
        raise ValueError('Baseline history database does not match the experiment lock')
    wx=locks['weather']['weather_packet_sha256']
    body=(ROOT/'evidence-public/weather'/(wx+'.json')).read_bytes()
    if sha(body)!=wx:raise ValueError('Historic weather packet hash failed')
    generation=make_database(cache,database,files,fetch)
    with closing(open_readonly(database)) as db, closing(open_readonly(history_path)) as history:
        pairs,sums=environment_pairs(history)
        archives,weather_counts=archive_rows(history,cache,locks['weather'],ROOT,fetch)
        counts,dups=fact_summary(db)
        volumes={t:db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in
                 ['source','event','provider_identity','roster','depth','player_native','player_fact','plays','chart','rejected']}
        reasons=dict(db.execute('SELECT reason,COUNT(*) FROM rejected GROUP BY reason'))
        data={'external_sources':locks['sources']['sources'],'external_coverage':source_coverage(db,files),
              'external_workload':workload_rows(db),'external_depth':depth_rows(db),'external_charting':chart_coverage(db),
              'external_weather':pairs,'external_weather_summary':sums,'external_weather_archive':archives,
              'external_venue_audit':venue_rows(history,json.loads(body)), 'external_injury_clocks':injury_clocks(history)}
    source_as_of=max(x['observed_at'] for x in [*files.values(),*locks['weather']['files'].values()])
    result=dict(version=locks['study']['version'],status='RESEARCH',as_of=source_as_of,
                database_generation=generation,history_sha256=locks['weather']['history_sha256'],
                source_locks={k:sha(encoded(v)) for k,v in locks.items()},volumes=volumes,unresolved=reasons,
                duplicate_identities=dups,workload=counts,wind_comparisons=sums,archive_checks=weather_counts,
                public_row_counts={k:len(v) for k,v in data.items()})
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)
        manifest=dict(schema_version=1,as_of=source_as_of,season=2026,week=13,revision=locks['study']['version'],
                      datasets=[partition(stage,k,data[k]) for k in DEFINITIONS])
        sealed(stage/'index.json',encoded(manifest))
        validate_pack(stage/'index.json')
        if out.exists():
            old=validate_pack(out/'index.json')
            if old!=manifest:raise ValueError('Existing public release differs. Build to a new destination for explicit release promotion.')
        else:
            os.rename(stage,out)
    receipt.parent.mkdir(parents=True,exist_ok=True)
    result['public_index_sha256']=file_sha(out/'index.json')
    sealed(receipt,encoded(result))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('cache','history-db','database','out','receipt'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--fetch',action='store_true',help='Retrieve missing bodies and verify every retained byte.')
    a=parser.parse_args()
    result=run(a.cache,a.history_db,a.database,a.out,a.receipt,a.fetch)
    print(json.dumps({k:result[k] for k in ['as_of','public_row_counts','public_index_sha256']},indent=2))


if __name__=='__main__':
    main()
