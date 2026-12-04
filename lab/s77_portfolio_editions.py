"""Independently compare two frozen Section 77 portfolio research editions."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from .s77_portfolios import canonical, records, sha


def load(directory):
    receipt = json.loads((directory/'freeze.json').read_bytes())
    orders = {i:tuple((n,side,slot) for n,side,_,slot in rows) for i,rows in records(directory/'ranks.ndjson.gz')}
    tickets = defaultdict(dict)
    for i,side,schedule,refs,bodies in records(directory/'tickets.ndjson.gz'):
        for j,ref in enumerate(refs):
            tickets[i][side,schedule,j] = tuple(tuple(v) for v in bodies[ref])
    frames = {tuple(r[k] for k in ('week','gate','method','mask')):r for r in receipt['frames']}
    return receipt,orders,tickets,frames


def compare(old,new,old_public,new_public):
    a,ao,ap,af = load(old)
    b,bo,bp,bf = load(new)
    if set(af)!=set(bf):
        raise ValueError('the registered frame identities differ')
    for name in ('offers','gate_index','pilot'):
        if a['inputs'][name]!=b['inputs'][name]:
            raise ValueError('different offer, pilot or eligibility population')
    counts = Counter()
    by_arm = defaultdict(Counter)
    for k,f in af.items():
        g=bf[k]
        left,right=ao[f['order']],bo[g['order']]
        if left!=right:
            counts['changed_rank_frames'] += 1
            if k[1]=='all' and k[3]=='own':
                admitted=set(right)-set(left)
                removed=set(left)-set(right)
                by_arm[k[2]].update({'admitted_case_directions':len(admitted),'removed_case_directions':len(removed),
                                      'changed_weekly_orders':1})
        if f['plan'] is None:
            if g['plan'] is not None:
                raise ValueError('new unregistered plan')
            continue
        old_tickets,new_tickets=ap[f['plan']],bp[g['plan']]
        if set(old_tickets)!=set(new_tickets):
            raise ValueError('the registered schedules or restrictions changed')
        for policy,members in old_tickets.items():
            other=new_tickets[policy]
            counts['compared_portfolios']+=1
            counts['compared_entries']+=len(members)
            if members!=other:
                counts['changed_portfolios']+=1
                counts['changed_entries']+=sum(x!=y for x,y in zip(members,other,strict=True))
    panels={}
    for name in ('ranked-results.json','portfolio-results.json','portfolio-paired.json'):
        if not (old_public/name).exists() and name=='portfolio-paired.json':
            continue
        l,r=(json.loads((dir/name).read_bytes()) for dir in (old_public,new_public))
        if l['dimension_keys']!=r['dimension_keys'] or l['dimension_values']!=r['dimension_values'] or l['metric_keys']!=r['metric_keys']:
            raise ValueError('the public reporting grids changed')
        changed=0
        for x,y in zip(l['rows'],r['rows'],strict=True):
            if x[:-1]!=y[:-1]:
                raise ValueError('unpaired public dimensions')
            changed+=l['metrics'][x[-1]]!=r['metrics'][y[-1]]
        panels[name]={'total':len(l['rows']),'changed':changed}
    return {'schema':'s77-portfolio-edition-comparison-v1','original_freeze':sha(old/'freeze.json'),
            'corrected_freeze':sha(new/'freeze.json'),'original_input_sha256':a['inputs'],
            'corrected_input_sha256':b['inputs'],'original_orders_and_tickets':a['files'],
            'corrected_orders_and_tickets':b['files'],'registered_frames':len(af),
            'comparison_counts':{k:counts[k] for k in ('changed_rank_frames','compared_portfolios','changed_portfolios',
                                                      'compared_entries','changed_entries')},
            'changed_own_all_gate_arms':dict(by_arm),'public_tables':panels}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('old-private','new-private','old-public','new-public','output'):
        p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args()
    evidence=compare(a.old_private,a.new_private,a.old_public,a.new_public)
    body=canonical(evidence)
    a.output.write_bytes(body)
    print(hashlib.sha256(body).hexdigest())


if __name__=='__main__':
    main()
