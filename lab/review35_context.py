"""Reconcile the Website's late Week 13 artifact without modifying any earlier context origin."""
from collections import Counter
from datetime import timedelta
import csv
import gzip
import io
import json
from pathlib import Path
from zipfile import ZipFile

from .environment import PACKET_SHA, PUBLIC_WEATHER
from .environment_io import sha
from .environment_weather import canonical_club, clock, faa_center, norm, reviewed_module, REGISTRY
from .review35_probability import require, index, read
from .sources import BOARD_PATH


def membership(context, board, supplied):
    expected=[]
    for i,p in enumerate(board['players']):
        report=p.get('inj_report') or {}
        if not any((p.get('injury'),p.get('injury_part'),report.get('fantasy'))):
            continue
        expected.append(dict(board_pointer=f'/players/{i}',game_id=p['game_id'],player_id=p['id'],team=p['team'],
                             opponent=p['opp'],position=p['pos'],reported_status=p.get('injury'),
                             body_part=p.get('injury_part'),report_date=report.get('date'),
                             reported_designation=report.get('fantasy'),state='BOARD_REPORTED_ONLY_CURRENT_WORKLOAD_UNKNOWN'))
    require(expected==context['restrictions'],'Restriction rows differ from the source board')
    people=index(board['players'],lambda p:(str(p['game_id']),str(p['id'])))
    relations=index(supplied,lambda r:(str(r['game_id']),str(r['target'])))
    eligible={key for key,p in people.items() if p['pos']=='QB'}
    require(set(relations)==eligible,'Relationship target membership changed')
    counts=Counter()
    for key,r in relations.items():
        target=people[key]
        facts=[]
        for i,obs in enumerate(expected):
            if str(obs['game_id'])!=key[0] or obs['team']!=target['team']:
                continue
            label='own_player' if str(obs['player_id'])==key[1] else 'teammate_quarterback' if obs['position']=='QB' else 'teammate'
            facts.append(dict(injured_player=obs['player_id'],relation=label,restriction_index=i))
            counts[label]+=1
        require(r['facts']==facts and r['restriction_effect']=='UNKNOWN' and
                r['availability_change']=='UNKNOWN_WITHOUT_COMPARABLE_PRIOR_STATUS','Relationship evidence differs')
    return Counter(p['position'] for p in expected), counts


def analyze(cache, website_cache):
    release=read(cache,'PR29_RELEASE_RECEIPT.json'); api=read(cache,'website-artifact-metadata.json')
    rc=release['context']; rev=release['data_commit']
    archive=cache/'website-context-capture.zip'
    require('sha256:'+sha(archive.read_bytes())==api['digest']==rc['zip_sha256'] and
            archive.stat().st_size==api['size_in_bytes'] and api['id']==rc['artifact_id'] and
            api['workflow_run']['id']==release['writer_run'] and api['name']==rc['name'],'Hosted artifact identity differs')
    with ZipFile(archive) as z:
        require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),'ZIP CRC or duplicate member')
        records={name:z.read(name) for name in z.namelist()}
    receipt=json.loads(records['RECEIPT.json'])
    companion=json.loads(records['companions/RECEIPT.json'])
    for prefix, item in (('',receipt),('companions/',companion)):
        for name,digest in item['files'].items():
            require(sha(records[prefix+name])==digest,'Internal member checksum differs')
    context=json.loads(gzip.decompress(records['context.json.gz']))
    rel=json.loads(gzip.decompress(records['companions/relations.json.gz']))
    qb=json.loads(records['qb-shadow.json'])
    require(sha(records['context.json.gz'])==rc['context_sha256']==rel['context_sha256'],'Context, receipt and relation bindings differ')
    require(rev==context['inputs']['board_ref'] and context['inputs']==qb['source'],'O1 and weather have different source boards')
    source_raw=(website_cache/rev/BOARD_PATH).read_bytes()
    require(sha(source_raw)==context['inputs']['board_sha256'],'Board SHA-256 differs')
    board=json.loads(source_raw)
    require(board['execution_model']['model']==release['model'] and board['execution_model']['matchup_strength']==release['strength']==1,
            'Unqualified point model or strength')
    require(context['scope']==rc['scope']=='LATE_ORIGIN_CONTEXT_ONLY' and qb['track']==rc['O1_track'] and
            len(qb['points'])==rc['O1_query_rows']==receipt['query_rows']==0 and release['selected_overlay_rows']==0,
            'Unexpected O1 scope, points or overlay')
    start,end=map(clock,(context['started_at'],context['completed_at']))
    require(context['completed_at']==rc['completed'] and context['started_at']==rc['started'] and
            clock(board['generated_at'])<=start<=end<=clock(receipt['materialized_at'])<=clock(companion['observed_at'])<=clock(api['created_at'])
            and clock(qb['deadline'])<start,'Capture timestamps inconsistent')
    sources=index(context['source_receipts'],lambda r:r['sha256'])
    by_hash={}
    receipts=[]
    for sig,s in sources.items():
        require(start<=clock(s['started_at'])<=clock(s['captured_at'])<=end and s['http']==200 and s['state']=='CAPTURED',
                'Source acquisition time or HTTP state differs')
        kind='Referenced original body unavailable'
        if 'body' in s:
            require(s['body']==f'nws/{sig}.json' and s['url'].startswith('https://api.weather.gov/'),'Unbound NWS body')
            raw=records[s['body']]
            require(len(raw)==s['bytes'] and sha(raw)==sig,'Source-body digest or size differs')
            by_hash[sig]=(dict(s,status='ELIGIBLE',available_not_after=s['captured_at']),raw)
            kind='Retained NWS body verified'
        elif 'stadium_coordinates.csv' in s['url']:
            data=(cache/'stadium_coordinates.csv').read_bytes()
            require(len(data)==s['bytes'] and sha(data)==sig,'Coordinate source digest differs')
            kind='Exact coordinate bytes recovered by digest'
        receipts.append(dict(source=s['url'],sha256=sig,bytes=s['bytes'],started_at=s['started_at'],
                             collected_at=s['captured_at'],http_date=s['date'],source_revision=s['revision'],status=kind))
    require(len(by_hash)==rc['checked_source_body_references'] and
            set(records)=={'RECEIPT.json','companions/RECEIPT.json','context.json.gz','qb-shadow.json','companions/relations.json.gz',
                           *(f'nws/{sig}.json' for sig in by_hash)},'ZIP member inventory differs')
    pos,facts=membership(context,board,rel['relations'])
    require(dict(pos)==rc['coverage']['restriction_rows_by_position'] and sum(pos.values())==rc['restrictions']
            and len(rel['relations'])==rc['relations'],'Restriction or relationship coverage differs')
    locked=json.loads(REGISTRY.read_bytes())
    require(sha((cache/'capture-parser.py').read_bytes())==locked['context']['reviewed-weather.py']['sha256'],'Unreviewed weather implementation')
    # The previous scientific package already contains the same digest-locked read-only weather parser.
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as folder:
        target=Path(folder)
        (target/'reviewed-weather.py').write_bytes((cache/'capture-parser.py').read_bytes())
        parser=reviewed_module(target,locked,False)
    faa_body=PUBLIC_WEATHER/(PACKET_SHA+'.json')
    require(sha(faa_body.read_bytes())==PACKET_SHA,'FAA packet hash differs')
    previous=json.loads(faa_body.read_bytes())
    faarows=index(previous['events'],lambda row:row['event'])
    land=locked['context']['faa-all.json']['sha256']
    faa=(PUBLIC_WEATHER/'faa'/(land+'.json')).read_bytes()
    require(sha(faa)==land,'FAA facility source digest differs')
    facilities=json.loads(faa)
    games=index(board['games'],lambda g:str(g['id']))
    events=index(context['events'],lambda e:e['game_id'])
    require(events.keys()==games.keys()==faarows.keys(),'Week 13 event membership differs')
    out=[]
    coordinates=list(csv.DictReader(io.StringIO((cache/'stadium_coordinates.csv').read_text(encoding='utf-8-sig'))))
    for gid,r in sorted(events.items()):
        event=r['event'];game=games[gid];fr=faarows[gid];f=fr['fields']
        require(r['event_source_sha256'] in sources and sources[r['event_source_sha256']]['url'].startswith('https://site.api.espn.com/'),
                'Unbound event-source receipt')
        require(r['numerical_features']=={} and r['event_state']=='QUALIFIED_EVENT_FIELDS' and
                (event['game_id'],event['week'],event['season'])==(gid,context['week'],context['season']) and
                (event['venue_id'],norm(event['venue_name']),clock(event['kickoff_utc']))==(f['venue_id'],norm(game['venue']),clock(game['kickoff'])) and
                tuple(map(canonical_club,(event['home_team'],event['away_team'])))==tuple(map(canonical_club,(game['home'],game['away'])))
                and event['neutral_site']==f['neutral_site'] and event['roof_decision']=='UNKNOWN' and event['field_exposure']=='UNKNOWN',
                'Event identity, execution scope or exposure differs')
        lat,lon,feature=faa_center(f,facilities)
        require(feature==fr['faa_feature'] and (round(lat,4),round(lon,4))==(f['latitude'],f['longitude']),'FAA identity differs')
        has_weather='weather' in r
        if has_weather:
            wx=r['weather']; coords=r['coordinates']
            require(coords['venue_id']==event['venue_id'] and norm(coords['name'])==norm(event['venue_name']) and
                    any(norm(q['StadiumName'])==norm(coords['name']) and float(q['Latitude'])==coords['lat'] and float(q['Longitude'])==coords['lon']
                        for q in coordinates),'Coordinate origin differs')
            data={k:by_hash[wx[k+'_source_sha256']] for k in ('points','hourly')}
            spec=dict(points_source_id='points',hourly_source_id='hourly',max_forecast_age_seconds=21600,
                      valid_until_utc=(clock(game['kickoff'])+timedelta(hours=4)).isoformat())
            if wx['grid']:
                grid_sig,={q['source_sha256'] for q in wx['grid'].values()}
                data['grid']=by_hash[grid_sig]
                spec['grid_source_id']='grid'
            require(all(clock(v[0]['captured_at'])<=clock(r['weather_cutoff'])<=end for v in data.values()),'Weather cutoff mismatch')
            replay=parser.weather(dict(event,latitude=round(coords['lat'],4),longitude=round(coords['lon'],4)),spec,data,r['weather_cutoff'])
            require(replay==wx and wx['status']=='ELIGIBLE_CONTEXT' and r['weather_state']=='QUALIFIED_CONTEXT_ONLY',
                    'Four-hour source window or weather qualification changed')
        else:
            require(r['weather_state']=='UNSUPPORTED' and r.get('gap')=='NO_UNIQUE_VENUE_COORDINATE_ROW','Missing venue-coordinate gap')
        out.append(dict(season=context['season'],week=context['week'],event=gid,venue=event['venue_name'],venue_id=event['venue_id'],
                        team=event['home_team'],opponent=event['away_team'],kickoff=event['kickoff_utc'],status=r['weather_state'],
                        source_reason=r.get('gap'), stadium_id=f['stadium_id'],faa_feature=feature,latitude=round(lat,4),longitude=round(lon,4),
                        secondary_distance_km=fr.get('secondary_distance_km'),roof_state=event['roof_decision'],field_exposure=event['field_exposure'],
                        forecast_updated_at=r.get('weather',{}).get('forecast_updated_at'),weather_cutoff=r.get('weather_cutoff'),
                        recommendation=('Use event, facility ID, name, city and state to bind the FAA center at a new origin.' if not has_weather else None)))
    states=Counter(v['status'] for v in out)
    require(all(rc['coverage']['weather'][k]==n for k,n in states.items()) and context['coverage']==receipt['coverage']==rc['coverage'],
            'Context states differ from the three manifests')
    older=read(cache,'website-earlier-context.json.gz');old_receipt=read(cache,'website-earlier-receipt.json')
    require(sha((cache/'website-earlier-context.json.gz').read_bytes())==old_receipt['files']['context.json.gz'],'Earlier Website context differs')
    old_ok=sum(r['weather_state']=='QUALIFIED_CONTEXT_ONLY' for r in older['events'])
    variants=[
        dict(source='Earlier Website capture',as_of=older['completed_at'],sha256=old_receipt['files']['context.json.gz'],events=len(older['events']),windows=old_ok,status=older['scope']),
        dict(source='Lab FAA area-weather checkpoint',as_of=previous['completed_at'],sha256=PACKET_SHA,events=len(faarows),windows=sum(r['status']=='ELIGIBLE_CONTEXT' for r in faarows.values()),status='Later Lab area forecast'),
        dict(source='Website PR 29 artifact',as_of=context['completed_at'],sha256=rc['context_sha256'],events=len(events),windows=states['QUALIFIED_CONTEXT_ONLY'],status=context['scope'])]
    personnel=[dict(season=2026,week=13,position=k,restrictions=v,as_of=context['completed_at'],status='Board-reported restriction') for k,v in sorted(pos.items())]
    members=[dict(member=name,bytes=len(raw),sha256=sha(raw),status='Private artifact member verified') for name,raw in sorted(records.items())]
    result=dict(events=len(out),weather_states=dict(states),captured_from=context['started_at'],completed=context['completed_at'],
                weather_references=len(by_hash),source_references=len(sources),artifact_members=len(records),
                source_body_status=dict(Counter(r['status'] for r in receipts)),restrictions=sum(pos.values()),restriction_positions=dict(pos),
                relationship_rows=len(rel['relations']),related_facts=dict(facts),O1_points=len(qb['points']),original_wednesday=release['w13_wednesday']['state'],
                overlay_rows=release['selected_overlay_rows'],production_model=release['model'],strength=release['strength'],
                data_commit=rev,artifact_expires_at=api['expires_at'],archive_sha256=sha(archive.read_bytes()),context_sha256=rc['context_sha256'],
                source_board_sha256=sha(source_raw),zip_crc='passed')
    return {'website_capture_venues':out,'website_capture_sources':receipts,'website_context_origins':variants,
            'website_capture_personnel':personnel,'website_capture_members':members},result
