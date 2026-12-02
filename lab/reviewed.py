"""Build immutable W13 comparable-player and NWS research extracts from two Git commits."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

WEBSITE = 'https://github.com/NickNicky19/nicks-expert-nfl-picks'
BOARD = '6894e30222fd6523c31a4bcc726deadd91375fb3'
SUCCESSOR = 'bef89b8c8ebab5c6d059b23de681014af7921160'
BOARD_SHA = '37e907a800133ccdb52f3a0794023746aea91eb28bef9dfda257e63f3301c133'
CAPTURE = 'reports/context-opportunity-shadow-v1/w13-capture'
CLASSIC = 'sleeper-matchup-classic-verified-history-v3'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def checked_repo_file(repo, ref, path, sha):
    raw = subprocess.check_output(['git', '-C', str(repo), 'show', f'{ref}:{path}'])
    if digest(raw) != sha:
        raise ValueError('Pinned source hash mismatch: ' + path)
    return raw


def text_of_instant(stamp):
    value = datetime.fromisoformat(stamp)
    if value.tzinfo is None:
        raise ValueError('Expected offset-aware time')
    return value.astimezone(timezone.utc).isoformat()


def classic(included):
    actual = expected = 0.0
    for row in included:
        actual += row['actual']
        expected += row['other_average']
    if not included or expected <= 0:
        return 1.0
    n = len(included)
    return round(min(1.25, max(.75, 1 + (actual / expected - 1) * n / (n + 8))), 3)


def game_sensitivity(members):
    """Descriptive leave-one-opponent-week-out influence, with frozen peer expectations."""
    weeks = sorted({(r['season'], r['week']) for r in members})
    if len(weeks) < 2:
        return None, None
    trials = [classic([r for r in members if (r['season'], r['week']) != key]) for key in weeks]
    return min(trials), max(trials)


def read_peers(board, bundle):
    if board['history_admission']['forecast_cutoff_utc'] != bundle['cutoff']:
        raise ValueError('Board and trace cutoff disagree')
    names = {str(p['id']): p['name'] for p in board['players']}
    if len(names) != len(board['players']):
        raise ValueError('Duplicate player on checkpoint board')
    traces = {}
    for trace_hash, trace in zip(bundle['record_sha256'], bundle['records'], strict=True):
        if trace_hash in traces or digest(encode(trace)) != trace_hash or classic(trace['included']) != trace['factor']:
            raise ValueError('Invalid factor trace')
        traces[trace_hash] = trace
    support, peer_evidence = [], []
    bound = set()
    for target in board['players']:
        for prop in target['props']:
            if prop.get('mf') is None:
                continue
            key = prop['factor_binding_sha256']
            binding = bundle['target_bindings'][key]
            trace_hash = binding['factor_trace_sha256']
            trace = traces[trace_hash]
            if key in bound or digest(encode(binding)) != key:
                raise ValueError('Invalid target binding')
            bound.add(key)
            if (binding['player_id'], binding['category'], binding['position'], binding['opponent'], binding['season']) != (
                    str(target['id']), prop['key'], target['pos'], target['opp'], board['season']):
                raise ValueError('Target identity disagrees with board')
            if any(trace[k] != binding[k] for k in ('category', 'position', 'opponent', 'target_average')):
                raise ValueError('Target metadata disagrees with trace')
            if (prop['mf'], prop['mf_n']) != (trace['factor'], len(trace['included'])):
                raise ValueError('Target factor disagrees with trace')
            common = dict(season=board['season'], week=board['week'], event=str(target['game_id']),
                          player=target['name'], player_id=str(target['id']), team=target['team'],
                          opponent=target['opp'], position=target['pos'], category=prop['key'], model=CLASSIC)
            members = trace['included']
            low, high = game_sensitivity(members)
            support.append(dict(common, status='Published' if members else 'Neutral without support',
                factor=trace['factor'], target_average=binding['target_average'],
                known=len(binding['known_history']), unknown=binding['unknown_components'],
                peer_entries=len(members), opponent_weeks=trace['distinct_game_count'],
                missing_events=sum(r.get('event_id') is None for r in members),
                actual_total=trace['actual_total'], expected_total=trace['expected_total'],
                sensitivity_low=low, sensitivity_high=high, trace_id=trace_hash, binding_id=key))
            for peer in members:
                pid, index = peer['observation_ref']
                record = bundle['observations'][pid][index]
                if not (record['player_id'] == pid == peer['player_id']
                        and record['opponent'] == target['opp'] and record['position'] == target['pos']
                        and all(record[k] == peer[k] for k in ('event_id', 'week', 'season'))
                        and peer['season'] == board['season'] and peer['week'] < board['week']):
                    raise ValueError('Peer observation does not match the saved cohort')
                peer_evidence.append(dict(common, peer_id=pid, peer=names.get(pid), peer_team=record['team'],
                    prior_week=peer['week'], prior_event=peer.get('event_id'), actual=peer['actual'],
                    comparison=peer['other_average'], known=peer['other_known'], unknown=peer['other_unknown'],
                    status='Retained event ID' if peer.get('event_id') else 'Event ID unavailable',
                    trace_id=trace_hash))
    if bound != set(bundle['target_bindings']):
        raise ValueError('Unused or missing target binding')
    return support, peer_evidence


def source_field(body, pointer):
    value = body
    for token in pointer.split('/')[1:]:
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def source_weather(repo, packet):
    bodies = {}
    for receipt in packet['source_receipts']:
        if receipt.get('state') != 'CAPTURED' or not receipt['url'].startswith('https://api.weather.gov/'):
            continue
        sha = receipt['sha256']
        raw = checked_repo_file(repo, SUCCESSOR, CAPTURE+'/nws/'+sha+'.json', sha)
        if len(raw) != receipt['bytes']:
            raise ValueError('NWS receipt length mismatch')
        body = json.loads(raw)
        for field in ('generatedAt', 'updateTime'):
            stamp = body['properties'].get(field)
            if stamp and datetime.fromisoformat(stamp) > datetime.fromisoformat(receipt['captured_at']):
                raise ValueError('NWS revision after first capture')
        bodies[sha] = body
    return bodies


def read_weather(packet, receipt, bodies):
    if packet['coverage'] != receipt['coverage'] or packet['scope'] != 'LATE_ORIGIN_CONTEXT_ONLY':
        raise ValueError('Capture coverage or origin mismatch')
    capture_ids = {s['sha256']: s for s in packet['source_receipts'] if s['state'] == 'CAPTURED'}
    event_rows, periods, grid_rows = [], [], []
    events = set()
    for r in packet['events']:
        event = r['event']
        gid = event['game_id']
        if gid in events or gid != r['game_id'] or event['season'] != packet['season'] or event['week'] != packet['week']:
            raise ValueError('Event identity mismatch')
        events.add(gid)
        base = dict(event=gid, season=event['season'], week=event['week'],
                    team=event['home_team'], opponent=event['away_team'], venue=event['venue_name'],
                    model='Website context capture v1', context_type='Pregame weather forecast',
                    status=r['weather_state'], kickoff=text_of_instant(event['kickoff_utc']))
        row = dict(base, roof=event['roof_decision'], exposure=event['field_exposure'],
                   indoor_flag=event['venue_indoor_flag'], neutral_site=event['neutral_site'],
                   coordinate_basis=r.get('coordinates', {}).get('basis'), source_gap=r.get('gap'),
                   observation_time=r.get('weather_cutoff'))
        event_rows.append(row)
        wx = r.get('weather')
        if not wx:
            continue
        row['source_update'] = updated = text_of_instant(wx['forecast_updated_at'])
        source = capture_ids[wx['hourly_source_sha256']]
        row['capture_time'] = captured = text_of_instant(source['captured_at'])
        if datetime.fromisoformat(updated) > datetime.fromisoformat(captured):
            raise ValueError('Forecast revision after observation')
        points = bodies[wx['points_source_sha256']]['properties']
        if points['forecastHourly'] != source['url']:
            raise ValueError('NWS points and hourly identity mismatch')
        for p in wx['periods']:
            raw_period = source_field(bodies[wx['hourly_source_sha256']], p['source_pointer'])
            keys = ('startTime', 'endTime', 'temperature', 'temperatureUnit',
                    'windSpeed', 'windDirection', 'shortForecast')
            values = (p['start'], p['end'], p['temperature']['value'], p['temperature']['unit'],
                      p['wind']['raw'], p['wind_direction'], p['conditions'])
            if tuple(raw_period[k] for k in keys) != values or raw_period[
                    'probabilityOfPrecipitation']['value'] != p['precipitation_probability']['value']:
                raise ValueError('NWS forecast period field mismatch')
            rh = raw_period.get('relativeHumidity') or {}
            periods.append(dict(base, starts=text_of_instant(p['start']), ends=text_of_instant(p['end']),
                temperature=p['temperature']['value'], temperature_unit=p['temperature']['unit'],
                humidity=rh.get('value') if rh.get('unitCode') == 'wmoUnit:percent' else None,
                wind=p['wind']['raw'], wind_direction=p['wind_direction'],
                precipitation=p['precipitation_probability']['value'], sky=p['conditions'],
                source_url=source['url'], capture_time=captured, source_update=updated,
                source_sha256=wx['hourly_source_sha256']))
        for field, series in wx['grid'].items():
            grid_sha = series['source_sha256']
            if capture_ids[grid_sha]['url'] != points['forecastGridData']:
                raise ValueError('NWS grid URL mismatch')
            for value in series.get('values', []):
                raw_grid = source_field(bodies[grid_sha], value['source_pointer'])
                if (value['valid_time'], value['value'], value['unit']) != (
                        raw_grid['validTime'], raw_grid['value'], bodies[grid_sha]['properties'][field]['uom']):
                    raise ValueError('NWS grid field mismatch')
                grid_rows.append(dict(base, variable=field, valid_interval=value['valid_time'],
                    value=value['value'], unit=value['unit'], value_state=value['state'],
                    source_sha256=series['source_sha256'], source_url=capture_ids[series['source_sha256']]['url'],
                    capture_time=text_of_instant(capture_ids[series['source_sha256']]['captured_at'])))
    if len(event_rows) != receipt['coverage']['expected'] or Counter(r['status'] for r in event_rows) != receipt['coverage']['weather']:
        raise ValueError('Event or weather count mismatch')
    return event_rows, periods, grid_rows


COLUMNS = {
    'player':'Player', 'team':'Team', 'opponent':'Opponent', 'category':'Category', 'factor':'Classic factor',
    'position':'Position', 'peer':'Comparable player', 'peer_id':'Comparable player ID',
    'prior_week':'Prior week', 'prior_event':'Prior event ID', 'peer_team':'Prior team', 'actual':'Recorded total',
    'comparison':'Other-game mean', 'known':'Known games', 'unknown':'Unknown games',
    'status':'Qualification', 'event':'Event ID', 'venue':'Venue', 'kickoff':'Kickoff (UTC)',
    'roof':'Roof decision', 'exposure':'Field exposure', 'neutral_site':'Neutral site','indoor_flag':'Venue indoor flag',
    'starts':'Period start (UTC)', 'ends':'Period end (UTC)', 'sky':'Forecast', 'temperature':'Temperature',
    'wind_direction':'Wind direction', 'precipitation':'Hourly precipitation chance (%)', 'wind':'Sustained wind',
    'humidity':'Relative humidity (%)', 'temperature_unit':'Temperature unit', 'value_state':'Value state', 'source_gap':'Coverage gap',
    'observation_time':'Weather decision time (UTC)', 'capture_time':'Collected (UTC)',
    'source_update':'NWS forecast update (UTC)', 'target_average':'Target history mean',
    'sensitivity_low':'Leave-one-week-out low', 'sensitivity_high':'Leave-one-week-out high',
    'peer_entries':'Peer appearances', 'opponent_weeks':'Opponent weeks', 'missing_events':'Peers missing event ID',
    'actual_total':'Sum of peer actuals','expected_total':'Sum of other-game means',
    'trace_id':'Factor trace SHA-256', 'binding_id':'Target binding SHA-256', 'unit':'NWS unit',
    'variable':'Grid variable', 'value':'Grid value','valid_interval':'NWS validity interval',
}
NUMERIC = {'factor','prior_week','actual','comparison','known','unknown','temperature','precipitation',
           'humidity','target_average','sensitivity_low','sensitivity_high','peer_entries','opponent_weeks',
           'missing_events','actual_total','expected_total','value'}


def save_dataset(root, key, rows, title, description, columns, denominator, source, as_of, status):
    partitions = []
    groups = defaultdict(list)
    for row in rows:
        groups[row.get('category', 'events')].append(row)
    for category, group in sorted(groups.items()):
        for offset in range(0, len(group), 1000):
            batch = group[offset:offset + 1000]
            relative = f'{key}/{category}-{offset // 1000 + 1}.json'
            path = root/relative
            path.parent.mkdir(exist_ok=True, parents=True)
            raw = encode(batch) + b'\n'
            path.write_bytes(raw)
            partitions.append(dict(path=relative, rows=len(batch), season=2026, week=13,
                                   sha256=digest(raw), **({'category': category} if category != 'events' else {})))
    return dict(id=key,title=title,description=description,denominator=denominator,source_url=source,
                columns=[dict(key=k,label=COLUMNS[k],type='number' if k in NUMERIC else 'text') for k in columns.split()],
                partitions=partitions,status=status,as_of=as_of,rows=len(rows))


def build(repo, directory):
    """The destination release is immutable. Replay an existing version into a fresh directory."""
    board = json.loads(checked_repo_file(repo, BOARD, 'output/data/week.json', BOARD_SHA))
    desc = board['history_admission']['factor_bundle']
    factor_bytes = gzip.decompress(checked_repo_file(repo, BOARD, desc['path'], desc['sha256']))
    if digest(factor_bytes) != desc['raw_sha256']:
        raise ValueError('Decoded factor bundle hash mismatch')
    support, peers = read_peers(board, json.loads(factor_bytes))
    receipt = json.loads(checked_repo_file(repo, SUCCESSOR, CAPTURE+'/RECEIPT.json',
                                        '45d76932127e9c0e426155e51402acdf55d8678d7b186cc00954a0cf35c9d73f'))
    raw = checked_repo_file(repo,SUCCESSOR,CAPTURE+'/context.json.gz',receipt['files']['context.json.gz'])
    packet = json.loads(gzip.decompress(raw))
    bodies = source_weather(repo, packet)
    events, periods, grid = read_weather(packet, receipt, bodies)
    as_of = receipt['materialized_at']
    cutoff = board['history_admission']['forecast_cutoff_utc']
    args = [
        ('factor_support', support, 'Player factor support',
         'One row per saved target. Leave-one-week-out sensitivity removes each fixed-opponent week in turn with peer expectations held fixed. It measures influence. Predictive intervals remain unestimated.',
         'player team opponent position category factor peer_entries opponent_weeks actual_total expected_total target_average known unknown missing_events sensitivity_low sensitivity_high status event binding_id trace_id',
         'Each included player appearance is one shrinkage unit. The ratio divides summed peer actuals by summed other-game means.',
         f'{WEBSITE}/blob/{BOARD}/{desc["path"]}',board['generated_at'],'Published / retrospective sensitivity'),
        ('comparables', peers, 'Comparable player evidence',
         'Same-position observations in the saved full-strength comparison. The prior result is paired with this peer’s mean across other known games in the retained board history.',
         'player category peer peer_team prior_week actual comparison known unknown prior_event peer_id team opponent position status event trace_id',
         'One included appearance per target and category. A peer can contribute to several targets. Missing exact event IDs remain unknown.',
         f'{WEBSITE}/blob/{BOARD}/{desc["path"]}',board['generated_at'],'Retrospective diagnostic'),
        ('weather_review',events,'Week 13 late weather coverage',
         'The Website successor recorded these venue and forecast-availability facts after the Wednesday cutoff. Outdoor weather is a local grid forecast. Effective field conditions and roof decisions remain separate.',
         'team opponent venue status source_gap kickoff roof exposure indoor_flag neutral_site source_update capture_time observation_time event',
         'One event per scheduled game in this capture. Home and away are the schedule designations.',
         f'{WEBSITE}/tree/{SUCCESSOR}/{CAPTURE}',as_of,'Late-origin context'),
        ('weather_hourly',periods,'Kickoff-window hourly forecasts',
         'NWS hourly periods overlapping the four-hour game window, as retained on December 2. Wind values preserve the reported range and unit. A null precipitation chance is unknown.',
         'team opponent venue starts ends sky temperature temperature_unit wind wind_direction precipitation humidity source_update capture_time event',
         'One forecast period per matched event. Each precipitation chance applies to its own period.',
         f'{WEBSITE}/tree/{SUCCESSOR}/{CAPTURE}',as_of,'Late-origin context'),
        ('weather_grid',grid,'NWS gust and precipitation intervals',
         'The grid series retain native units and duration. Accumulations apply to the stated interval.',
         'team opponent venue variable value unit valid_interval value_state capture_time event',
         'One event, variable and NWS validity interval per observation.',
         f'{WEBSITE}/tree/{SUCCESSOR}/{CAPTURE}',as_of,'Late-origin context')]
    directory = Path(directory)
    if directory.exists():
        raise FileExistsError('Choose a new output directory')
    directory.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as pending:
        stage = Path(pending)/'release'
        stage.mkdir()
        datasets = [save_dataset(stage, *entry) for entry in args]
        manifest = dict(schema_version=1, as_of=as_of, datasets=datasets, season=2026, week=13,
                        board_sha256=BOARD_SHA, board_cutoff=cutoff, board_issued=board['generated_at'],
                        forecast_capture_sha256=digest(raw), nws_bodies_checked=len(bodies), context_completed=packet['completed_at'],
                        source_commits={'board':BOARD,'context':SUCCESSOR})
        (stage/'manifest.json').write_text(json.dumps(manifest, sort_keys=True, indent=2)+'\n')
        stage.rename(directory)
    return {d['id']:d['rows'] for d in datasets}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, type=Path, help='Read-only Website Git object store')
    parser.add_argument('--out', required=True, type=Path, help='Fresh directory for public extracts')
    args = parser.parse_args()
    print(json.dumps(build(args.repo, args.out), sort_keys=True))
