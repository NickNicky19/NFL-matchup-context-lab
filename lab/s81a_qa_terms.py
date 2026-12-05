"""Independent publisher-to-game joins for late-recovered PrizePicks records and exact timed lines."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

LOCK = 'e6694d240553b221806c6f9c8cd655997699017a3b4a8c0b3a91f07ea77396c2'
CODES = dict(zip('Cardinals Falcons Ravens Bills Panthers Bears Bengals Browns Cowboys Broncos Lions Packers Texans Colts Jaguars Chiefs Raiders Chargers Rams Dolphins Vikings Patriots Saints Giants Jets Eagles Steelers 49ers Seahawks Buccaneers Titans Commanders'.split(),
                 'ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LA MIA MIN NE NO NYG NYJ PHI PIT SF SEA TB TEN WAS'.split(),strict=True))
FIELDS = ('event_id','commence_time','away_team','home_team','player_id','market','outcome_name','dfs_odds_type','outcome_id',
          'opening_point','opening_at','closing_point','closing_at','actual_value')
CATS={'player_reception_yds':'receiving_yards','player_rush_yds':'rushing_yards','player_receptions':'receptions','player_pass_yds':'passing_yards'}


def need(v,msg):
    if not v:raise ValueError(msg)


def file_hash(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def project(raw,external,output):
    need(file_hash(raw)==LOCK,'Wrong recovered raw publisher artifact')
    with raw.open() as f:
        quotes=[[r[k] for k in FIELDS] for r in csv.DictReader(f) if r['sport_key']=='football_nfl' and r['bookmaker']=='prizepicks']
    sources={};facts={}
    for name,fields in (
        ('games',('game_id','week','gameday','gametime','away_team','home_team')),
        ('roster_weekly_2026',('week','team','gsis_id','espn_id','position')),
        ('stats_player_week_2026',('game_id','player_id','team','opponent_team',*CATS.values())),
    ):
        path=external/(name+'.csv.gz')
        sources[name]=file_hash(path)
        with gzip.open(path,'rt') as f:
            filtered=(r for r in csv.DictReader(f) if r['season']=='2026' and r['week'] in ('2','3') and
                      r.get('game_type',r.get('season_type'))=='REG')
            facts[name]=[[r[k] for k in fields] for r in filtered]
    data={'source':LOCK,'ancestor_files':sources,'fields':FIELDS,'quotes':quotes,'facts':facts}
    output.write_bytes(gzip.compress((json.dumps(data,sort_keys=True,separators=(',',':'))+'\n').encode(),mtime=0))


def opportunities(bundle, normalized):
    need(bundle['source']==LOCK and tuple(bundle['fields'])==FIELDS,'Different publisher projection')
    def team(t):return {'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(t,t)
    games={};kickoffs={}
    for g,w,d,tm,a,h in bundle['facts']['games']:
        k=(d,team(a),team(h))
        need(k not in games,'Duplicate team/date')
        games[k]=(g,w)
        kickoffs[g]=datetime.fromisoformat(d+'T'+tm).replace(tzinfo=ZoneInfo('America/New_York')).astimezone(timezone.utc)
    roster=defaultdict(set)
    for w,t,player,espn,pos in bundle['facts']['roster_weekly_2026']:
        if player and espn:roster[w,team(t),espn].add(player)
    official={}
    for game,player,t,opp,*values in bundle['facts']['stats_player_week_2026']:
        k=game,player
        need(k not in official,'Repeated official player-game')
        official[k]=(team(t),team(opp),dict(zip(CATS.values(),values,strict=True)))
    phases=defaultdict(lambda:defaultdict(set))
    counts=Counter(); grouped=defaultdict(set); both=defaultdict(set); ids=set(); native_events=set(); grades={}; disagreement=set()
    for raw in bundle['quotes']:
        r=dict(zip(FIELDS,raw,strict=True));oid=r['outcome_id']
        need(oid not in ids,'Duplicate native publisher outcome');ids.add(oid)
        away,home=(CODES[r[k].split()[-1]] for k in ('away_team','home_team'))
        local=datetime.fromisoformat(r['commence_time']).astimezone(ZoneInfo('America/New_York'))
        g,w=games[local.date().isoformat(),away,home];native_events.add((r['event_id'],g))
        counts['source_rows']+=1; counts['side_'+r['outcome_name']]+=1;counts['tier_'+r['dfs_odds_type']]+=1
        espn=r['player_id'].removeprefix('espn:')
        players=set.union(roster[w,away,espn],roster[w,home,espn]) if espn else set()
        if not espn:counts['missing_vendor_player_id']+=1
        if not players:counts['no_exact_same_week_roster_id']+=1
        if len(players)>1:counts['ambiguous_id']+=1
        player=next(iter(players)) if len(players)==1 else None
        cat=CATS[r['market']]
        if player and (g,player) in official:
            t,opp,values=official[g,player];need({t,opp}=={away,home},'Official opponents differ')
            if values[cat] and r['actual_value']:
                grade=Fraction(values[cat]);key=(g,player,cat)
                if grade!=Fraction(r['actual_value']):disagreement.add(key)
                grades[key]=grade
        if not r['opening_at'] and not r['closing_at']:counts['no_pair_of_clocks']+=1
        seen=set()
        for origin in ('opening','closing'):
            point,stamp=r[origin+'_point'],r[origin+'_at']
            if not point or not stamp:continue
            clock=datetime.fromisoformat(stamp)
            if clock>=kickoffs[g]:counts['excluded_at_or_after_official_kickoff']+=1;continue
            counts['pregame_'+origin+'_observations']+=1
            if not player:continue
            date=clock.astimezone(timezone.utc).isoformat();x=Fraction(point)
            identity=(g,player,cat,r['dfs_odds_type'],r['outcome_name'].lower(),x,date)
            grouped[identity].add(oid)
            phases[identity][origin].add(oid)
            if r['dfs_odds_type']=='standard':
                both[(g,player,cat,x,date)].add(r['outcome_name'].lower())
            seen.add(identity)
        counts['two_phase_same_quote']+=int(len(seen)==1 and r['opening_at']==r['closing_at'] and r['opening_point']==r['closing_point'] and bool(r['opening_at']))
    tied=[x for x in both if both[x]=={'over','under'}]
    needs={(g,p,c) for g,p,c,x,t in tied}
    agreed=0;source_positive=0
    opened=set()
    for published in normalized:
        k=(published['event'],published['athlete'],CATS[published['market']],published['variant'],published['side'],Fraction(published['line']),published['quote_at'])
        need(k not in opened,'Repeated precise term')
        opened.add(k)
        need(k in grouped and grouped[k]==set(published['ids']) and phases[k]=={phase:set(xs) for phase,xs in published['ids_by_origin'].items()},
             'Qualified identity, timestamp, numeric line or vendor phase/row membership differs')
        need(datetime.fromisoformat(published['scheduled_kickoff'])==kickoffs[k[0]],'Invalid canonical kickoff')
        grade=published['actual']
        if grade is not None:
            source_positive+=1
            if k[:3] in grades:
                need(Fraction(grade)==grades[k[:3]],'Canonical statistical grade and weekly football credit disagree')
                agreed+=1
    need(opened==grouped.keys(),'Original and normalized quote masks differ')
    return dict(original_phase_order_and_ids_compared=len(opened),positive_statistical_credits=source_positive,
                numerically_confirmed_with_weekly_credits=agreed,source_sha256=LOCK,source_blobs=bundle['ancestor_files'],counts=dict(counts),game_bindings=len(native_events),
                identity_time_side_tier_threshold_groups=len(grouped),both_standard_same_instant_threshold=len(tied),
                standard_pair_player_game_categories=len(needs),official_observed_stat_consensus_groups=len(grades.keys()-disagreement),
                vendor_final_disagreement_groups=len(disagreement),
                scope='Counts use nonmissing vendor ESPN identity joined to either team’s same-week roster, the NFL scheduled kickoff and timed point fields. Vendor undated marks, native price columns and vendor outcome resolutions are excluded. No later quote can qualify a pregame observation.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('project','replay'));parser.add_argument('args',nargs='+',type=Path)
    a=parser.parse_args()
    if a.action=='project':project(*a.args)
    else:
        inp,terms,out=a.args
        out.write_text(json.dumps(opportunities(json.loads(gzip.decompress(inp.read_bytes())),json.loads(gzip.decompress(terms.read_bytes()))),sort_keys=True,indent=2)+'\n')
