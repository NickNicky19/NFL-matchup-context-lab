"""Independently reconstruct signed play targets, chart arithmetic and strictly prior fantasy controls."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix=='.gz' else path.read_bytes())


def rows(path):
    with gzip.open(path, 'rt') as stream:
        yield from map(json.loads,stream)


def project(original, output, registration):
    source_ids=read(registration)['sources']
    locks={k:source_ids[k] for k in ('2025','2026')}
    games=[]
    for season, binding in sorted(locks.items()):
        path=original/season/'inputs.json.gz'
        require(hashlib.sha256(path.read_bytes()).hexdigest()==binding,'Wrong official-credit input')
        for event,play,seq,period,players in read(path)['period_credit_plays']:
            require(period>=1,'Unknown play period')
            for team,player,stats in players:
                if not player:
                    continue
                for field,yardage,kind in [('rush_att','rush_yd','run'),('rec','rec_yd','catch'),('pass_cmp','pass_yd','completion')]:
                    if stats.get(field):
                        require(stats[field]==1,'Ambiguous official opportunity')
                        games.append([event,team,player,kind,seq,play,stats.get(yardage,0)])
    raw=(json.dumps([locks,games],separators=(',',':'),sort_keys=True)+'\n').encode()
    output.write_bytes(gzip.compress(raw,mtime=0))


def sequence_check(case, records):
    ordered=sorted(records)
    plays=[[play,yards] for _,play,yards in ordered]
    require(len(plays)==case['opportunities'] and len({p for p,_ in plays})==len(plays),'Duplicate or missing player play')
    if case['target']=='first_five':
        first=plays[:5]
        partial=sum(y for _,y in first)
        require(case['partial']==partial and case['value']==(partial if len(first)==5 else None)
                and first==case['plays'] and case['state']==('known' if len(first)==5 else 'incomplete'),'Lost signed first-five sequence')
        return any(y<0 for _,y in first)
    maximum=max((y for _,y in plays),default=None)
    require(case['value']==maximum and case['state']==('known' if plays else 'undefined') and
            sorted(case['plays'])==sorted([p for p in plays if p[1]==maximum]),'Wrong maximum or attaining play(s)')
    return False


def expanded(root):
    original,credits=read(root/'qa/credits.json.gz')
    d=read(root/'expanded/credited-games.json.gz')
    require(all(d['locks'][s]['ranking-inputs']==v for s,v in original.items()),'Wrong expanded ranking locks')
    by=defaultdict(list)
    for game,team,player,target,seq,play,yards in credits:
        by[game,team,player,target].append((seq,play,yards))
    counters=Counter()
    punts=defaultdict(lambda: [[],[]])
    seen=set()
    for r in d['cases']:
        game,team,person,target=(r[k] for k in ('event','team','person','target'))
        key=(game,team,person,target)
        require(key not in seen,'Duplicate expanded target identity')
        seen.add(key)
        counters[target]+=1
        if target in ('named_punts','team_punts'):
            plays=[i for i,x in r['plays'] if x==1]
            require(len(plays)==len(set(plays))==len(r['plays'])==r['opportunities'] and
                    ((r['state']=='known' and r['value']==len(plays)) or (r['state']=='missing' and r['value'] is None)),'Unreconciled punts')
            punts[game,team][target=='named_punts'].extend(plays)
        else:
            kind={'first_five':'run','longest_rush':'run','longest_reception':'catch','longest_completion':'completion'}[target]
            negative=sequence_check(r,by[game,team,person,kind])
            if negative:counters['first_five_with_negative_credit']+=1
    require(all(sorted(team)==sorted(named) and len(set(team))==len(team) for team,named in punts.values()),
            'Named punts and team credited attempts disagree')
    return dict(cases=sum(v for k,v in counters.items() if k!='first_five_with_negative_credit'),counts=dict(counters),
                team_game_punt_reconciliations=len(punts),source_credit_observations=len(credits),seasons=original)


def check_chart(record,weights):
    components=record['components']
    require(set(components)==set(weights),'Missing chart component')
    missing=sorted(name for name,(a,b,why) in components.items() if why is not None)
    require(missing==sorted(record['missing']),'Changed unresolved component')
    partial=Decimal(0)
    lo=hi=Decimal(0)
    bounded=True
    for name,(a,b,why) in components.items():
        w=weights[name]
        if a is None or b is None:
            bounded=False
        else:
            require(a<=b,'Inverted component interval')
            v1,v2=sorted((a*w,b*w))
            lo+=v1;hi+=v2
        if a is not None:partial+=a*w
    expected=None if missing else partial
    require(expected==(None if record['score'] is None else Decimal(record['score'])),'Different fantasy chart total')
    observed=record['score_bounds']
    require((bounded and [lo,hi]==list(map(Decimal,observed))) or (not bounded and observed is None),
            'Different signed chart score envelope')


def check_clocks(ledger,cases):
    histories=defaultdict(Counter)
    for r in ledger:
        if r['score'] is not None:
            histories[r['season'],r['product'],r['position'],r['player']][r['week']]+=Fraction(r['score'])
    person_census=defaultdict(lambda:defaultdict(dict))
    for (season,product,position,player),byweek in histories.items():
        for week,score in byweek.items():person_census[season,product,position][week][player]=score
    panels={}
    for r in cases:
        group=r['season'],r['product'],r['position']
        player,week=r['player'],r['week']
        key=group+(week,)
        if key not in panels:
            counts=Counter();scores=Counter()
            for earlier,players in person_census[group].items():
                if earlier>=week:continue
                for p,v in players.items():
                    counts[p]+=1;scores[p]+=v
            panels[key]=(counts,scores,sum(counts.values()),sum(scores.values()))
        n,points,all_n,all_points=panels[key]
        m=n[player];others=all_n-m
        require(m==r['personal_n'] and others==r['position_other_n'] and m>=3 and others>=30 and
                Fraction(r['personal'])==points[player]/m and Fraction(r['position_control'])==(all_points-points[player])/others,
                'Forecast used a different history, cutoff or comparator')
    return len(cases)


def calculate(root,charts):
    chart=read(charts)
    weight={k:{r['key']:Decimal(r['weight']) for r in chart[attr]['components']}
            for k,attr in [('offense','offensive_score'),('kicker','kicker_score')]}
    s=root/'scoring'
    ledger=list(rows(s/'statistical-edition-1.ndjson.gz'))
    count=Counter(); raw=0
    for r in ledger:
        check_chart(r,weight[r['product']])
        count['complete' if r['score'] is not None else 'partial']+=1
        if r['game']=='2026_12_WAS_ARI' and 'offensive_fumble_recovery_touchdowns' in r['missing']:
            raw+=1
            require(r['score'] is None and list(map(Decimal,r['score_bounds']))==[0,6],'Unresolved recovery TD was assigned')
    require(raw==1,'Missing rare recovery credit')
    return dict(schema='s81a-independent-producer-reference/1',expanded=expanded(root),fantasy_chart=dict(count),
                rare_recovery_uncertain=raw,earlier_only_fantasy_pairs=check_clocks(ledger,list(rows(s/'scoring-reference-cases.ndjson.gz'))),
                scope='Independent original credited-play projection and chart arithmetic. Named punts reconcile to team ledgers. The fantasy control check independently rebuilds prior-only means excluding the focal player from the position reference. No claim about venue settlement or source availability at historical issuance.')


if __name__=='__main__':
    cmd=argparse.ArgumentParser(description=__doc__)
    cmd.add_argument('action',choices=('project','replay'))
    for k in ('source','other','output'):cmd.add_argument(k,type=Path)
    a=cmd.parse_args()
    if a.action=='project':project(a.source,a.output,a.other)
    else:a.output.write_text(json.dumps(calculate(a.source,a.other),sort_keys=True,indent=2)+'\n')
