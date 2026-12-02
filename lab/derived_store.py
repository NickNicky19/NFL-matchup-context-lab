"""Load the verified public partitions alongside their bound private source revision in SQLite."""
import argparse
import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path

from .release import validate_pack
from .sources import PIN, git_blob
from .store import open_store, clock

LAB = 'NickNicky19/NFL-matchup-context-lab'


def partition_source(db, path, data_dir, generation):
    raw = path.read_bytes()
    key = LAB,generation,path.relative_to(data_dir).as_posix()
    digest = hashlib.sha256(raw).hexdigest()
    prior = db.execute('SELECT sha256 FROM source_file WHERE repository=? AND revision=? AND path=?',key).fetchone()
    if prior:
        if prior!=(digest,):
            raise ValueError('changed partition inside an immutable edition')
        return None, []
    sid = db.execute('INSERT INTO source_file(repository,revision,path,blob,sha256,bytes) VALUES(?,?,?,?,?,?)',
                     (*key,git_blob(raw),digest,len(raw))).lastrowid
    return sid,json.loads(raw)


def load(db, data_dir):
    core = validate_pack(data_dir/'research/manifest.json')
    rev = core['revision']
    bound = db.execute("SELECT blob FROM source_file WHERE revision=? AND path='output/data/week.json'",(rev,)).fetchone()
    if bound!=(core['board_blob'],):
        raise ValueError('Run the private source build for this exact board revision first')
    records = db.execute("""SELECT m.event_id,m.player_id,m.team,m.opponent,m.position,m.evidence_id
                            FROM membership m JOIN evidence_clock c ON c.id=m.evidence_id
                            JOIN source_file f ON c.source_id=f.id WHERE f.revision=? AND
                            (f.path LIKE 'output/data/weeks/%' OR f.path='output/data/week.json')""",(rev,))
    subjects = {tuple(row[:5]):row[5] for row in records}
    identities = {e:(t,o) for e,t,o in db.execute('SELECT event_id,home,away FROM schedule')}
    games = {a:b for a,b in db.execute("""SELECT s.event_id,s.kickoff FROM schedule s
        JOIN evidence_clock c ON s.evidence_id=c.id JOIN source_file f ON c.source_id=f.id WHERE f.revision=?""",(rev,))}
    packs = [('research/manifest.json',{'defense','factors'}),('monitoring/index.json',{'live_factors'})]
    if rev==PIN:
        packs.append(('studies/index.json',{'rate_factors'}))
    if (data_dir/'weather_live/index.json').exists():
        packs.append(('weather_live/index.json',{'weather_live'}))
    persisted = datetime.now(timezone.utc).isoformat()
    with db:
        for mpath,include in packs:
            p = data_dir/mpath
            manifest = validate_pack(p)
            if mpath=='monitoring/index.json' and manifest.get('as_of')!=core['as_of']:
                raise ValueError('Monitoring pack and board have different issuances')
            if mpath=='weather_live/index.json':
                status = next(ds for ds in manifest['datasets'] if ds['id']=='weather_status')
                info = json.loads((p.parent/status['partitions'][0]['path']).read_bytes())
                if not info or info[0].get('board_revision') != rev or info[0].get('status') not in ('Current','Partial'):
                    continue
            generation = hashlib.sha256(p.read_bytes()).hexdigest()
            for ds in manifest['datasets']:
                kind = ds['id']
                if kind not in include:
                    continue
                for part in ds['partitions']:
                    sid,rows = partition_source(db,p.parent/part['path'],data_dir,generation)
                    for i,row in enumerate(rows):
                        event = 'espn:'+str(row.get('event',''))
                        loc = f'/{i}'
                        if kind=='weather_live':
                            if row.get('temperature_f') is None or event not in games:
                                continue
                            evidence = db.execute("""INSERT INTO evidence_clock(source_id,locator,scope,event_time,
                                source_updated_at,collected_at,persisted_at) VALUES(?,?,?,?,?,?,?)""",
                                (sid,loc,'NWS_AREA_FORECAST',games[event],row['forecast_update'],row['collected_at'],persisted)).lastrowid
                            for name,unit in [('temperature_f','degF'),('precipitation_pct','percent')]:
                                if row.get(name) is not None:
                                    db.execute('INSERT INTO weather VALUES(?,?,?,?,?,?,?,?)',
                                               (event,'FORECAST',row['valid_from'],None,name,row[name],unit,evidence))
                            continue
                        if kind=='defense':
                            e = clock(db,sid,loc,'PRIOR_WEEK_NATIVE_DESCRIPTIVE',None,persisted)
                            db.execute('INSERT INTO raw_team_production VALUES(?,?,?,?,?,?,?,?,?)',
                                       (e,row['team'],row['season'],row['week'],row['category'],row['position'],
                                        row['appearances'],row['known_outcomes'],row['allowed_mean']))
                            db.execute('INSERT INTO team_stat VALUES(?,?,?,?,?,?,?,?,?,?)',
                                       (row['team'],row['season'],row['week'],row['category'],row['position'],
                                        'PER_OPPORTUNITY',None,row['opportunities'],row['per_opportunity'],e))
                            continue
                        player = 'sleeper:'+row['player_id']
                        subject_key = (event,player,row['team'],row['opponent'],row['position'])
                        subject = subjects.get(subject_key)
                        if kind=='factors':
                            # The issuing archive independently identifies a forecast target.
                            # Native appearance is unnecessary and is never inferred from this listing.
                            if event not in identities or set(identities[event])!={row['team'],row['opponent']}:
                                raise ValueError('archived player-event identity conflict')
                            subject = db.execute('''INSERT INTO evidence_clock(source_id,locator,scope,event_time,
                                observed_at,persisted_at) VALUES(?,?,?,?,?,?)''',
                                (sid,loc+'/subject','RETAINED_ARCHIVE_TARGET',games[event],row['saved_at'],persisted)).lastrowid
                            db.execute('INSERT OR IGNORE INTO player VALUES(?)',(player,))
                            db.execute('INSERT INTO membership VALUES(?,?,?,?,?,?,?)',(*subject_key,row.get('player'),subject))
                        if not subject:
                            db.execute('INSERT INTO quality_finding VALUES(?,?,?)',(sid,loc,'No exact native subject in this revision'))
                            continue
                        model = row['model'] if row['model']!='Unknown' else 'unattributed-archive'
                        db.execute('INSERT OR IGNORE INTO model VALUES(?,?,?)',
                                   (model,'Website' if kind=='factors' else 'Lab','archived' if kind=='factors' else 'diagnostic'))
                        scope = {'factors':'RETAINED_ARCHIVE','rate_factors':'STRICT_WEEK_FROZEN_REPLAY',
                                 'live_factors':'CURRENT_BOARD_SHADOW'}[kind]
                        e = clock(db,sid,loc,scope,games[event],persisted)
                        for name in ('factor','point','research_point','peer_rows','peer_games','prior_games','target_prior_games'):
                            if name in row:
                                db.execute('INSERT INTO retrospective VALUES(?,?,?,?,?,?)',(e,subject,row['category'],model,name,row[name]))
    return {name:db.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in
            ('raw_team_production','team_stat','weather','retrospective','quality_finding')}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True)
    args=p.parse_args()
    db=open_store(args.database)
    try:
        print(json.dumps(load(db,args.data),indent=2))
    finally:
        db.close()
