"""Report operational ages by source and event, keeping all forecast origins immutable."""
import argparse
from collections import defaultdict
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .evaluate import instant
from .release import ROOT, encoded, put, validate_pack
from .outcome_feed import digest


def freshness(clock, checked_at, *, hours, kickoff=None):
    if not clock:
        return None,'Original clock unavailable'
    elapsed = (instant(checked_at)-instant(clock)).total_seconds()/3600
    if elapsed<0:
        return None,'Clock follows check'
    if kickoff and instant(checked_at)>=instant(kickoff):
        return round(elapsed,2),'Game has started'
    return round(elapsed,2),('Review source age' if elapsed>hours else 'Within monitoring interval')


def latest(*values):
    return max((v for v in values if v), key=instant, default=None)


def build(data):
    release = json.loads((data/'status.json').read_bytes())
    research = validate_pack(data/'research/manifest.json')
    weather = validate_pack(data/'weather_live/index.json')
    season,week = research['season'],research['week']
    def partition_rows(m,folder,name):
        ds, = (d for d in m['datasets'] if d['id']==name)
        for part in ds['partitions']:
            if part.get('season',season)!=season or part.get('week',week)!=week:
                continue
            yield from json.loads((data/folder/part['path']).read_bytes())
    games = {r['event']:r for r in partition_rows(research,'research','games')}
    injury = defaultdict(list)
    for row in partition_rows(research,'research','injuries'):
        injury[row['event']].append(row)
    weather_rows = {r['event']:r for r in partition_rows(weather,'weather_live','weather_live')}
    weather_health = weather['weather']
    as_of = latest(release['checked_at'],weather_health.get('attempted_at'),weather_health.get('last_qualified_at'))
    last_success = latest(*(r['checked_at'] for r in [release,*release.get('history',[])] if r['state'] in ('Stale','Current')))
    rows=[]
    def add(source,clock,hours,reason,game=None,known=1,total=1,source_url=None,oldest=None):
        kickoff = game.get('kickoff') if game else None
        age,state = freshness(clock,as_of,hours=hours,kickoff=kickoff)
        rows.append(dict(season=season,week=week,event=game.get('event') if game else None,
                         team=game.get('team') if game else None,opponent=game.get('opponent') if game else None,
                         context_type=source,source_clock=clock,oldest_clock=oldest,age_hours_at_check=age,
                         monitoring_interval_hours=hours,known_clocks=known,population=total,as_of=as_of,
                         kickoff=kickoff,status=state,interpretation=reason,source_url=source_url or research['source_url']))
    add('Last successful source check',last_success,10,'Longest scheduled overnight gap is eight hours. Two additional hours allow for scheduler delivery.',known=int(bool(last_success)))
    add('Forecast issuance',research['as_of'],36,'Age of the point producer’s board. Each original issuance stays frozen.')
    add('Weather collector check',weather_health.get('attempted_at'),10,'Collection attempt for the weather feed. Event rows carry their own NWS update clocks.',known=int(bool(weather_health.get('attempted_at'))),source_url=weather_health.get('evidence_url'))
    for ev,g in sorted(games.items()):
        soon = timedelta(0) <= instant(g['kickoff'])-instant(as_of) <= timedelta(hours=6)
        bounds = [r['reported_at'] for r in injury[ev] if r.get('reported_at') and instant(r['reported_at'])<=instant(as_of)]
        add('Injury report updates',latest(*bounds),6 if soon else 24,
            'Newest and oldest dated reports among board injury observations. Missing dates and older individual reports retain their original status.',
            g,len(bounds),len(injury[ev]),oldest=min(bounds,key=instant,default=None))
        wx = weather_rows.get(ev,{})
        if wx and (wx['season'],wx['week'])!=(season,week):
            wx={}
        add('NWS area forecast update',wx.get('forecast_update'),6 if soon else 12,
            'Area forecast update clock. Applicability to the field depends on venue exposure and actual roof state.',
            g,int(bool(wx.get('forecast_update'))),1,wx.get('source_url'))
        add('NWS forecast collection',wx.get('collected_at'),6 if soon else 12,
            'Time the Lab collected the matching event window. A later capture has a separate forecast origin.',
            g,int(bool(wx.get('collected_at'))),1,wx.get('source_url'))
    raw = encoded(rows)
    with TemporaryDirectory(dir=data.parent) as temp:
        pack=Path(temp)/'operations'
        pack.mkdir()
        (pack/'freshness.json').write_bytes(raw)
        keys=['context_type','event','source_clock','age_hours_at_check','monitoring_interval_hours','known_clocks','population','status',*rows[0]]
        ds=dict(id='source_freshness',title='Source freshness by event',description='Ages are measured at the displayed check. Monitoring intervals are operational review settings. No statistical effect or current player availability is inferred.',
                columns=[dict(key=k,label=k.replace('_',' ').capitalize()) for k in dict.fromkeys(keys)],
                status='Operational',source_url=research['source_url'],row_count=len(rows),
                partitions=[dict(path='freshness.json',rows=len(rows),sha256=digest(raw),season=season,week=week)])
        put(pack/'index.json',dict(schema_version=1,as_of=as_of,datasets=[ds]))
        validate_pack(pack/'index.json')
        dest=data/'operations'
        backup=Path(temp)/'previous'
        if dest.exists():
            dest.rename(backup)
        try:
            pack.rename(dest)
        except Exception:
            if backup.exists():
                backup.rename(dest)
            raise
    return rows


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data',type=Path,default=ROOT/'site/data')
    print(len(build(ap.parse_args().data)),'source freshness records')
