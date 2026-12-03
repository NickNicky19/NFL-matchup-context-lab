"""Replay a time-stamped native NOAA HRRR field from a conditional object range."""
import argparse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
from pathlib import Path
import re
import subprocess
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from .environment_io import encoded, sealed, sha, verify
from .environment_weather import clock

ROOT=Path(__file__).resolve().parents[1]
GRIB='hrrr-metlife-tmp2m.grib2'
INDEX='hrrr-idx.doc'


def grib_origin(raw):
    if raw[:4]!=b'GRIB' or raw[7]!=2 or raw[-4:]!=b'7777' or int.from_bytes(raw[8:16],'big')!=len(raw):
        raise ValueError('Invalid GRIB2 message envelope')
    i=16
    sections={}
    while i<len(raw)-4:
        length=int.from_bytes(raw[i:i+4],'big')
        if length<5 or i+length>len(raw)-4 or raw[i+4] in sections:
            raise ValueError('Invalid or repeated GRIB section')
        sections[raw[i+4]]=raw[i:i+length]
        i+=length
    if i!=len(raw)-4 or set(sections)!={1,3,4,5,6,7}:
        raise ValueError('Expected one complete meteorological field')
    ref,prod=sections[1],sections[4]
    if (raw[6]!=0 or int.from_bytes(ref[5:7],'big')!=7 or ref[11]!=1 or ref[19:21]!=bytes([0,1])
        or prod[7:11]!=bytes([0,0,0,0]) or prod[17]!=1 or prod[22]!=103 or prod[23]!=0
        or int.from_bytes(prod[24:28],'big')!=2):
        raise ValueError('Unexpected NOAA operational temperature field')
    init=datetime(int.from_bytes(ref[12:14],'big'),*ref[14:19],tzinfo=timezone.utc)
    lead=int.from_bytes(prod[18:22],'big')
    return init,init+timedelta(hours=lead),lead


def published_clocks(spec,idx,head,expected_range):
    h=spec['headers'];j=idx['headers'];p=head['headers']
    if (spec['http']!=206 or idx['http']!=200 or head['http']!=200 or h['ETag']!=p['ETag'] or
        h['Last-Modified']!=p['Last-Modified'] or h['Content-Range']!=expected_range):
        raise ValueError('Archive range entity differs from the index or HEAD evidence')
    stamp=parsedate_to_datetime(h['Last-Modified']);idxstamp=parsedate_to_datetime(j['Last-Modified'])
    if stamp>clock(spec['observed_at']) or idxstamp>clock(idx['observed_at']):
        raise ValueError('Impossible source archive clock')
    return stamp,idxstamp


def index_field(raw):
    lines=[line.split(':') for line in raw.decode('ascii').splitlines() if line]
    matches=[i for i,r in enumerate(lines) if len(r)>=6 and r[2:6]==['d=2026112100','TMP','2 m above ground','45 hour fcst']]
    if len(matches)!=1 or matches[0]+1>=len(lines):
        raise ValueError('Expected one 45-hour temperature field in index')
    i=matches[0];start,end=int(lines[i][1]),int(lines[i+1][1])-1
    if end<start:raise ValueError('Invalid GRIB message offsets')
    return start,end


def retained(cache,name,spec,fetch):
    path=cache/name
    if path.exists():return verify(path.read_bytes(),spec)
    if not fetch:raise FileNotFoundError(path)
    headers={'User-Agent':'NFL Matchup Context Lab'}
    if name==GRIB:
        start_end=spec['headers']['Content-Range'].split('/')[0].split()[1]
        headers.update({'Range':'bytes='+start_end,'If-Match':spec['headers']['ETag']})
    with urlopen(Request(spec['url'],headers=headers),timeout=30) as res:
        if res.status!=spec['http'] or res.headers.get('ETag')!=spec['headers']['ETag']:
            raise ValueError('Archive entity or response status changed')
        if name==GRIB and res.headers.get('Content-Range')!=spec['headers']['Content-Range']:
            raise ValueError('Server returned a different field range')
        raw=verify(res.read(spec['bytes']+1),spec)
    sealed(path,raw)
    return raw


def validate_decoder(path,binding,expected):
    env=dict(os.environ,GDAL_PAM_ENABLED='NO')
    definition=json.loads(subprocess.check_output(['gdalinfo','-json',str(path)],env=env))
    props=definition['bands'][0]['metadata']['']
    if (definition['size']!=expected['grid'] or props['GRIB_ELEMENT']!='TMP' or props['GRIB_UNIT']!='[C]'
        or [int(props[k]) for k in ['GRIB_REF_TIME','GRIB_VALID_TIME']]!=[expected['reference_epoch'],expected['valid_epoch']]):
        raise ValueError('Native field metadata differs from archived decoder receipt')
    xml=ElementTree.fromstring(subprocess.check_output(['gdallocationinfo','-xml','-wgs84',str(path),str(binding['longitude']),str(binding['latitude'])],env=env))
    if ([int(xml.attrib[k]) for k in ['pixel','line']]!=expected['wgs84_pixel'] or
        not math.isclose(float(xml.findtext('./BandReport/Value')),expected['temperature_c'],rel_tol=0,abs_tol=1e-5)):
        raise ValueError('Independent native field readback differs')


def run(cache, verify_gdal=False, fetch=False):
    lock=json.loads((ROOT/'registry/external-hrrr.json').read_bytes());files=lock['files'];binding=lock['binding'];decoder=lock['decoder_receipt']
    idx=retained(cache,INDEX,files[INDEX],fetch);raw=retained(cache,GRIB,files[GRIB],fetch)
    start,end=index_field(idx)
    if end-start+1!=len(raw):raise ValueError('Index and GRIB lengths disagree')
    expected_range=f"bytes {start}-{end}/"+lock['head']['headers']['Content-Length']
    data_at,idx_at=published_clocks(files[GRIB],files[INDEX],lock['head'],expected_range)
    init,valid,lead=grib_origin(raw)
    if (init.isoformat(),valid.isoformat(),lead)!=(lock['origin']['initialized'],lock['origin']['valid'],lock['origin']['lead_hours']):
        raise ValueError('Archive field, reference time or lead differs')
    if int(init.timestamp())!=decoder['reference_epoch'] or int(valid.timestamp())!=decoder['valid_epoch']:
        raise ValueError('Independent reference clocks conflict')
    packet=(ROOT/'evidence-public/weather'/(binding['faa_packet_sha256']+'.json')).read_bytes()
    if sha(packet)!=binding['faa_packet_sha256']:raise ValueError('Venue identity source changed')
    coords={(x['fields']['longitude'],x['fields']['latitude']) for x in json.loads(packet)['events'] if x['fields']['stadium_id']==binding['venue_id']}
    if coords!={(binding['longitude'],binding['latitude'])}:raise ValueError('Venue point lacks unique FAA binding')
    evidence={}
    for k,p in binding['public_partitions'].items():
        dataset=(ROOT/'site/data/environment'/p['path']).read_bytes()
        if sha(dataset)!=p['sha256']:raise ValueError('Event source hash differs')
        rows=[r for r in json.loads(dataset) if r['event']==binding['event'] and r['venue']==binding['venue']]
        if len(rows)!=1:raise ValueError('Missing or ambiguous venue/event in retained evidence')
        evidence[k]=rows[0]
    site=evidence['event_identity'];station=evidence['station_observations'];kick=clock(site['kickoff'])
    if site['schedule_id']!=binding['official_schedule'] or not (init<=data_at<=idx_at<kick and valid<=kick<valid+timedelta(hours=1)):
        raise ValueError('Run archive and game chronology disagree')
    if verify_gdal:validate_decoder(cache/GRIB,binding,decoder)
    return dict(version=lock['version'],status='Retrospective archive verification',event=site['event'],schedule=site['schedule_id'],
                venue=site['venue'],kickoff=kick.isoformat(),initialized=init.isoformat(),valid_hour=valid.isoformat(),lead_hours=lead,
                archive_data_last_modified=data_at.isoformat(),archive_index_last_modified=idx_at.isoformat(),
                source_first_disseminated=None,lab_collected=files[GRIB]['observed_at'],archive_version_id=files[GRIB]['headers'].get('x-amz-version-id'),
                field_bytes=len(raw),field_sha256=sha(raw),index_sha256=sha(idx),field_temperature_c=decoder['temperature_c'],
                nearest_pixel=decoder['wgs84_pixel'],decoder=decoder['decoder'],station_observed=station['observed_at'],
                station_temperature_f=station['temperature_f'],station_distance_km=station['distance_km'],
                provenance=lock['overlap'],terms=lock['terms'])


def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--cache',type=Path,required=True);a.add_argument('--receipt',type=Path,required=True)
    a.add_argument('--gdal',action='store_true');a.add_argument('--fetch',action='store_true');args=a.parse_args()
    sealed(args.receipt,encoded(run(args.cache,args.gdal,args.fetch)))


if __name__=='__main__':main()
