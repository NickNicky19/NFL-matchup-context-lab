"""Archived weather observations, model origins and physical site qualification."""
from collections import defaultdict
import csv
from math import isfinite
from datetime import timedelta
import json
from urllib.parse import parse_qs, urlparse

from .environment_weather import clock, km_between, norm
from .environment_io import sha
from .external_store import source_file


def site_alias(candidates, stadium_id, title, kickoff):
    """A shared franchise, city or stadium brand does not identify a physical site."""
    when = clock(kickoff)
    active = {r['stadium_id'] for r in candidates if norm(r['name']) == norm(title)
              and (not r.get('from_utc') or clock(r['from_utc']) <= when)
              and (not r.get('until_utc') or when < clock(r['until_utc']))}
    return active == {stadium_id}


def confirmed_roof(receipt, event, stadium_id, cutoff, kickoff):
    if not receipt or (receipt.get('event'), receipt.get('stadium_id')) != (event, stadium_id):
        return None
    if any(not receipt.get(k) for k in ('observed_at', 'first_known_at', 'valid_from', 'valid_until', 'source')):
        return None
    at = clock(kickoff)
    if not (clock(receipt['observed_at']) <= clock(receipt['first_known_at']) <= clock(cutoff)
            and clock(receipt['valid_from']) <= at < clock(receipt['valid_until'])):
        return None
    return receipt.get('actual_state') if receipt.get('actual_state') in {'open', 'closed'} else None


def venue_rows(history, packet):
    rows = []
    seen = set()
    aliases=[]
    for stadium,name,first,last in history.execute('''SELECT stadium_id,venue,MIN(kickoff),MAX(kickoff)
              FROM games WHERE stadium_id IS NOT NULL AND venue IS NOT NULL AND kickoff IS NOT NULL
              GROUP BY stadium_id,venue'''):
        aliases.append(dict(stadium_id=stadium,name=name,from_utc=first,
                            until_utc=(clock(last)+timedelta(microseconds=1)).isoformat()))
    for rec in packet['events']:
        f = rec['fields']
        event = str(rec['event'])
        if event in seen:
            raise ValueError('Duplicate event in venue packet')
        seen.add(event)
        games = history.execute('SELECT * FROM games WHERE espn=? AND season=? AND week=?',
                                (event, f['season'], f['week'])).fetchall()
        if len(games) != 1 or f['stadium_id'] != games[0]['stadium_id'] or clock(f['kickoff_utc']) != clock(games[0]['kickoff']):
            raise ValueError('Historical venue packet does not bind to the event')
        if not site_alias(aliases,f['stadium_id'],f['venue_name'],f['kickoff_utc']):
            raise ValueError('Dated venue name and physical stadium ID disagree')
        secondary = rec.get('secondary_distance_km')
        decision = 'Unavailable comparison' if secondary is None else 'Excluded geographic conflict' if secondary > 1 else 'Within 1 km'
        rows.append(dict(season=f['season'],week=f['week'],event=event,venue=f['venue_name'],team=f['home_team'],
                         opponent=f['away_team'],stadium_id=f['stadium_id'],kickoff=f['kickoff_utc'],
                         primary=rec['coordinate_method'],secondary=rec.get('secondary_coordinate_basis'),
                         displacement_km=secondary,secondary_status=decision,schedule_roof=games[0]['schedule_roof'],
                         roof_state=confirmed_roof(rec['weather'].get('roof_evidence'),event,f['stadium_id'],rec['cutoff'],f['kickoff_utc']),
                         field_exposure=rec['weather']['field_exposure'],status='Area forecast only'))
    return rows


def hourly_forecast(payload, spec, game):
    query = parse_qs(urlparse(spec['url']).query)
    if not (abs(float(query['latitude'][0]) - 40.8135) < 1e-5 and abs(float(query['longitude'][0]) + 74.0744) < 1e-5
            and game['stadium_id'] == 'NYC01' and payload['utc_offset_seconds'] == 0):
        raise ValueError('Weather grid request and venue identity disagree')
    valid = clock(game['kickoff']).replace(minute=0, second=0, microsecond=0)
    time_key = valid.strftime('%Y-%m-%dT%H:%M')
    hours = payload['hourly']
    indices = [i for i,v in enumerate(hours['time']) if v == time_key]
    if len(indices) != 1:
        raise ValueError('Missing or repeated model valid hour')
    model = query['models'][0]
    run = query.get('run', [None])[0]
    init = clock(run+'Z').isoformat() if run else None
    if init and clock(init) > valid:
        raise ValueError('Model initialization is later than the target hour')
    measure = 'temperature_2m' if run else 'temperature_2m_previous_day1'
    if payload['hourly_units'][measure] != '°C':
        raise ValueError('Unexpected temperature units')
    wind = None
    wind_key = 'wind_speed_10m_previous_day1'
    if wind_key in hours:
        if payload['hourly_units'][wind_key] != 'km/h':
            raise ValueError('Unexpected wind units')
        wind = hours[wind_key][indices[0]]
    return dict(source='Open-Meteo · '+model,season=game['season'],week=game['week'],event=game['espn'],
                venue=game['venue'],team=game['home'],opponent=game['away'],kickoff=game['kickoff'],
                observed_at=None,valid_at=valid.isoformat(),model_init=init,first_public_at=None,
                temperature_c=hours[measure][indices[0]],grid_wind_kmh=wind,lead='Specific model initialization' if run else 'Previous day 1',
                distance_km=round(km_between(40.8135,-74.0744,payload['latitude'],payload['longitude']),3),
                collected=spec['observed_at'],status='Retrospective model grid',source_url=spec['url'])


def measurement(rows, field, require_qc):
    raw = [float(r[field]) for r in rows if r[field] and (not require_qc or r[field+'_Quality_Code'] in {'1','5'})]
    if not all(isfinite(v) for v in raw):
        raise ValueError('Non-finite weather measurement')
    values = set(raw)
    return next(iter(values)) if len(values)==1 else None


def qc_flag(rows, field):
    codes=sorted({r[field+'_Quality_Code'] or 'Unreported' for r in rows if r[field]})
    return ', '.join(codes) if codes else None


def archive_rows(history, cache, lock, repo, fetch):
    files=lock['files']
    paths={name:source_file(cache,name,spec,fetch) for name,spec in files.items()}
    data_dir=repo/'site/data/environment'
    ix=json.loads((data_dir/'index.json').read_bytes())
    part=next(r for t in ix['datasets'] if t['id']=='station_observations' for r in t['partitions']
              if r['sha256']==lock['station_observations_sha256'])
    body=(data_dir/part['path']).read_bytes()
    if sha(body)!=lock['station_observations_sha256']:
        raise ValueError('Station archive source hash mismatch')
    observed=json.loads(body)
    need={clock(r['observed_at']).strftime('%Y-%m-%dT%H:%M:%S') for r in observed}
    name='ghcnh-teb-2026.doc'
    by_time=defaultdict(list)
    n=0
    first=last=None
    with paths[name].open() as f:
        for row in csv.DictReader(f,delimiter='|'):
            if row['STATION']!='USW00094741':
                raise ValueError('Wrong GHCNh station')
            stamp=row['DATE']
            n+=1
            first=stamp if first is None or stamp<first else first
            last=stamp if last is None or stamp>last else last
            if stamp in need:
                by_time[stamp].append(row)
    result=[]
    for r in observed:
        if r['station']!='KTEB' or r['venue']!='MetLife Stadium':
            raise ValueError('Incompatible station source')
        stamp=clock(r['observed_at']).strftime('%Y-%m-%dT%H:%M:%S')
        items=by_time[stamp]
        temp=measurement(items,'temperature',True)
        wind=measurement(items,'wind_speed',True)
        reported=measurement(items,'temperature',False)
        reported_wind=measurement(items,'wind_speed',False)
        reported_diff=round((reported*9/5+32)-r['temperature_f'],3) if reported is not None and r['temperature_f'] is not None else None
        diff=round((temp*9/5+32)-r['temperature_f'],3) if temp is not None and r['temperature_f'] is not None else None
        result.append(dict(source='NOAA GHCNh · Teterboro',season=r['season'],week=r['week'],event=r['event'],venue=r['venue'],
                      team=r['team'],opponent=r['opponent'],kickoff=r['kickoff'],observed_at=r['observed_at'],valid_at=r['observed_at'],
                      distance_km=r['distance_km'],temperature_c=temp,wind_ms=wind,temperature_delta_f=diff,
                      reported_station_c=reported,reported_station_wind_ms=reported_wind,reported_delta_f=reported_diff,temperature_qc=qc_flag(items,'temperature'),wind_qc=qc_flag(items,'wind_speed'),station_rows=len(items),collected=files[name]['observed_at'],first_public_at=None,
                      source_url=files[name]['url'],status='Retrospective station match' if temp is not None else 'No qualified temperature'))
    for name in ('meteo-previous-query.doc','meteo-single-ecmwf_ifs.doc','meteo-single-ncep_hrrr_conus.doc'):
        week=1 if 'previous' in name else 11
        games=history.execute("SELECT * FROM games WHERE stadium_id='NYC01' AND season=2026 AND week=?",(week,)).fetchall()
        if len(games)!=1:
            raise ValueError('Ambiguous MetLife event')
        result.append(hourly_forecast(json.loads(paths[name].read_bytes()),files[name],games[0]))
    isd={k:len(json.loads(paths[k].read_bytes())) for k in ['isd-first-query.doc','isd-historical-query.doc']}
    return result,dict(ghcnh_station='USW00094741',ghcnh_rows=n,first_observation=first,last_observation=last,
                       matched_temperatures=sum(r.get('temperature_delta_f') is not None for r in result),
                       same_clock_reported_temperatures=sum(r.get('reported_delta_f') is not None for r in result),
                       first_public_clock_known=0,isd_probe_rows=isd)
