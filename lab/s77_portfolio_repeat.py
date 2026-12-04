"""Compare unrestricted repetition of complete entries to distinct rank-first tickets."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import fmean

from . import s77_portfolios as base

REGISTERED = '08d6f0fd19ae4798b691d361b014872451938366'
REGISTERED_SHA = 'd21da88f73de604f2dceed3957c571e02a7d08489c8cd827086ec1d7c0f3e6f8'
REG_FILE = base.REGISTRATION.with_name('portfolio-repeated-ticket-registration.json')
DIMS = ('gate','window','method','mask','side','schedule','size')
REPEAT_EXTRA = ('distinct_completed_tickets','duplicate_completed_tickets','distinct_all_hit_tickets',
                'max_entries_lost_simultaneously_one_player','max_entries_lost_simultaneously_one_game',
                'mean_pair_jaccard','hhi_player','hhi_game')
FIELDS = (*base.COUNT_FIELDS,*base.WEEK_STATES,*REPEAT_EXTRA,'represented_weeks','unavailable_weeks',
          'distinct_policy_selected','distinct_policy_full','distinct_policy_all_hit','distinct_policy_guaranteed_loss',
          'distinct_policy_unresolved','distinct_policy_unfilled_entries','distinct_policy_hit_weeks',
          'max_simultaneous_known_losses_in_one_week','weeks_every_requested_entry_guaranteed_loss',
          'distinct_policy_max_simultaneous_known_losses_in_one_week','distinct_policy_weeks_every_requested_entry_guaranteed_loss',
          *base.CI_FIELDS)


def unrestricted_prefix(legs):
    seen_players,seen_outcomes = set(), set()
    selected = []
    for leg in legs:
        o=leg.offer
        if seen_players.intersection(o.athletes) or o.underlying in seen_outcomes:
            continue
        seen_players.update(o.athletes)
        seen_outcomes.add(o.underlying)
        selected.append(o.i)
        if len(selected)==6:
            break
    return selected


def verify_protocol():
    if base.sha(REG_FILE)!=REGISTERED_SHA:
        raise ValueError('unrestricted repeat protocol content changed')
    return base.protocol()


def freeze(source,private):
    verify_protocol()
    if private.resolve().is_relative_to(base.REGISTRATION.parents[2]):
        raise ValueError('repeat private membership cannot be written to the repository')
    private.mkdir(parents=True,exist_ok=True)
    f=json.loads((source/'freeze.json').read_bytes())
    if (f['registration'],f['qualified_law_registration'])!=(base.REG_SHA,base.EXT_SHA):
        raise ValueError('incorrect parent portfolio registration')
    for filename in ('offers.ndjson.gz','ranks.ndjson.gz','tickets.ndjson.gz'):
        if base.sha(source/filename)!=f['files'][filename]:
            raise ValueError('frozen parent readback mismatch')
    offers={i:base.parse_offer(i,row)[0] for i,row,_ in base.records(source/'offers.ndjson.gz')}
    first={}
    for frame in f['frames']:
        if frame['plan'] is not None:
            first.setdefault(frame['plan'],frame)
    by_order=defaultdict(list)
    for plan,frame in first.items():
        by_order[frame['order']].append((plan,frame['method']))
    with base.Rows(private/'repeat-memberships.ndjson.gz') as out:
        for order,rows in base.records(source/'ranks.ndjson.gz'):
            for plan,method in by_order.get(order,()):
                pool=[base.Leg(offers[i],side,score,rank) for i,side,score,rank in rows]
                for side in base.SIDES:
                    if side=='mixed' and method==base.NATIVE:
                        continue
                    candidates=base.pool_for(pool,side,unique_athletes=base.pilot_method(method))
                    selected=unrestricted_prefix(candidates)
                    signs={leg.offer.i:leg.side for leg in candidates}
                    out.write([plan,side,[[i,signs[i]] for i in selected]])
    result={'protocol':REGISTERED,'protocol_sha256':REGISTERED_SHA,'parent_orders_sha256':f['files']['ranks.ndjson.gz'],
            'parent_distinct_tickets_sha256':f['files']['tickets.ndjson.gz'],'prefix_sha256':base.sha(private/'repeat-memberships.ndjson.gz'),
            'plan_sides':'For each parent plan and pool direction, take the K-prefix or its complete available prefix for each of the registered schedule entries, in order. No outcomes enter this file.'}
    base.put(private/'repeat-freeze.json',result)
    return f,offers,result


def score_entry_set(ids,sizes,legs,grades):
    members=[ids[:k] for k in sizes]
    states=[base.ticket_grade([grades[i] for i in ticket],k) for k,ticket in zip(sizes,members,strict=True)]
    totals=Counter()
    completed=set()
    successes=set()
    for k,ticket,state in zip(sizes,members,states,strict=True):
        totals.update(state)
        if len(ticket)==k:
            key=tuple(ticket)
            completed.add(key)
            if state['all_hit']:
                successes.add(key)
    exposure=base.concentration(members,legs,states)
    details={'distinct_completed_tickets':len(completed),'duplicate_completed_tickets':totals['full']-len(completed),
             'distinct_all_hit_tickets':len(successes),
             'max_entries_lost_simultaneously_one_player':exposure['most_all_hit_lost_one_player'],
             'max_entries_lost_simultaneously_one_game':exposure['most_all_hit_lost_one_game'],
             'mean_pair_jaccard':exposure['mean_pair_jaccard'],'hhi_player':exposure['hhi_player'],
             'hhi_game':exposure['hhi_game']}
    return totals,details


def measure_group(by_week, gate, method, mask, reg, table, weekly):
    for key in sorted(set().union(*(r.keys() for r,_ in by_week.values())),key=str):
        side,schedule,size=key
        matched={}
        for w,(repeat,distinct) in sorted(by_week.items()):
            if key not in repeat:
                continue
            c,details=repeat[key]
            b=distinct[key]
            weekly.write([w,gate,method,mask,side,schedule,size,[c[k] for k in base.COUNT_FIELDS],
                          [details[k] for k in REPEAT_EXTRA],[b[k] for k in base.COUNT_FIELDS]])
            matched[w]=c,details,b
        for window,weeks in base.source_week_sets(reg,gate).items():
            rows=[matched[w] for w in weeks if w in matched]
            if not rows:
                continue
            measurements=Counter()
            for c,_,b in rows:
                measurements.update(c)
                measurements.update(base.week_status(c))
                for metric in ('selected','full','all_hit','guaranteed_loss','unresolved','unfilled_entries'):
                    measurements['distinct_policy_'+metric]+=b[metric]
                measurements['distinct_policy_hit_weeks']+=int(b['all_hit']>0)
            for field in REPEAT_EXTRA:
                values=[d[field] for _,d,_ in rows if d[field] is not None]
                if field in ('mean_pair_jaccard','hhi_player','hhi_game'):
                    measurements[field]=round(fmean(values),6) if values else None
                elif field.startswith('max_entries'):
                    measurements[field]=max(values,default=0)
                else:
                    measurements[field]=sum(values)
            measurements['represented_weeks']=len(rows)
            measurements['unavailable_weeks']=len(weeks)-len(rows)
            for prefix,idx in (('',0),('distinct_policy_',2)):
                cohort=[row[idx] for row in rows]
                measurements[prefix+'max_simultaneous_known_losses_in_one_week']=max(x['guaranteed_loss'] for x in cohort)
                measurements[prefix+'weeks_every_requested_entry_guaranteed_loss']=sum(x['entries']>0 and x['guaranteed_loss']==x['entries'] for x in cohort)
            for name,deltas in (('all_hit_diff',[c['all_hit']-b['all_hit'] for c,_,b in rows]),
                                ('hit_week_diff',[int(c['all_hit']>0)-int(b['all_hit']>0) for c,_,b in rows])):
                d=base.paired_differences(tuple(deltas))
                measurements[name+'_mean']=d['mean']
                if d['ci95']:
                    measurements[name+'_lo'],measurements[name+'_hi']=d['ci95']
            table.add([gate,window,method,mask,side,schedule,size],
                      {k:measurements[k] if k not in base.CI_FIELDS else measurements.get(k) for k in FIELDS})


def grade(source,private,pub,f,offers,receipt):
    reg=verify_protocol()
    if base.sha(private/'repeat-memberships.ndjson.gz')!=receipt['prefix_sha256']:
        raise ValueError('frozen unrestricted repeated membership changed')
    labels={i:(state,Decimal(v) if v is not None else None) for i,_,state,v in base.records(source/'grade-join.ndjson.gz')}
    baseline=defaultdict(dict)
    q={tuple(x[k] for k in ('week','gate','method','mask')):x['plan'] for x in f['frames'] if x['plan'] is not None}
    for w,g,m,mask,side,schedule,pol,size,v,_ in base.records(source/'portfolio-weekly.ndjson.gz'):
        if pol=='U':
            plan=q[w,g,m,mask]
            key=side,schedule,size
            counts=Counter(dict(zip(base.COUNT_FIELDS,v,strict=True)))
            if key in baseline[plan] and baseline[plan][key]!=counts:
                raise ValueError('aliases for the same original plan disagree')
            baseline[plan][key]=counts
    plans=defaultdict(dict)
    for plan,side,encoded in base.records(private/'repeat-memberships.ndjson.gz'):
        legs={i:base.Leg(offers[i],z,0) for i,z in encoded}
        ids=[i for i,_ in encoded]
        grades={i:base.leg_grade(labels[i],l.offer,l.side) for i,l in legs.items()}
        for scheme,sizes in reg['schedules'].items():
            for level in ('all',*sorted(set(sizes))):
                use=sizes if level=='all' else [k for k in sizes if k==level]
                plans[plan][side,scheme,level]=score_entry_set(ids,use,legs,grades)
    table=base.CompactTable(DIMS,FIELDS)
    groups=defaultdict(dict)
    for (w,g,m,mask),plan in q.items():
        groups[g,m,mask][w]=plans[plan],baseline[plan]
    with base.Rows(private/'repeat-weekly.ndjson.gz') as weekly:
        for (gate,method,mask),weeks in sorted(groups.items()):
            measure_group(weeks,gate,method,mask,reg,table,weekly)
    pub.mkdir(parents=True,exist_ok=True)
    out=pub/'portfolio-repeat.json'
    base.put(out,{'schema':'s77-unrestricted-repeated-whole-ticket-v1','registration':receipt,
                  'original_statistical_grade_join':base.sha(source/'grade-join.ndjson.gz'),
                  'distinct_policy_weekly':base.sha(source/'portfolio-weekly.ndjson.gz'),
                  'unrestricted_repeat_weekly':base.sha(private/'repeat-weekly.ndjson.gz'),
                  'interpretation':'Repeated entries are separate requested occurrences with the same outcome. Unique winning tickets are counted separately within each slate. Maximum simultaneous confirmed wins lost is the largest weekly stress over all represented weeks. No financial contract or joint probability is implied.',
                  **table.export()})
    return {'panels':len(table.rows),'report_sha256':base.sha(out),'repeat_weekly_sha256':base.sha(private/'repeat-weekly.ndjson.gz')}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('source','private','public'):
        p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args()
    f,o,receipt=freeze(a.source,a.private)
    print(json.dumps(receipt,sort_keys=True),flush=True)
    print(json.dumps(grade(a.source,a.private,a.public,f,o,receipt),sort_keys=True),flush=True)


if __name__=='__main__':
    main()
