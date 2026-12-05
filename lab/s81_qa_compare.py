"""Verify frozen first-six memberships and scored endpoints against an independent reconstruction."""
import argparse
import json
import math
from pathlib import Path

from .s81_qa import CONTRACTED, LOCAL, PREVALENCE, WEEKS, need, sha, stream, unique


def unpack(table):
    return (dict(zip(table['columns'], row, strict=True)) for row in table['rows'])


def verify(reference, producer, orders):
    ref = json.loads(reference.read_bytes())['frames']
    new = json.loads(producer.read_bytes())
    primary = [r for r in unpack(new['paired']) if r['multiplicity'] == 10]
    need(len(primary) == 10, 'Unexpected primary family')
    ranks = unique((r for r in stream(orders) if r['policy']=='common-supported' and r['category']=='all'
                    and r['method'] in ('website', 'C-0_cal') and r['side'] != 'mixed'),
                   lambda r: (r['frame'], r['comparison'], r['side'], r['week'], r['method']))
    probs = unique((r for r in unpack(new['probability']) if r['policy']=='common-supported'
                    and r['category']=='all'), lambda r: (r['frame'],r['method']))
    n_scores = 0
    n_orders = 0
    for frame, evidence in ref.items():
        for name, result in evidence['scores'].items():
            if name == PREVALENCE:
                continue  # The separately named S79 residual prevalence is retained in the reference only.
            method = {CONTRACTED:'contracted-residual',LOCAL:'local-residual',PREVALENCE:'earlier-prevalence'}.get(name,
                      name.replace('saved-c-', 'C-'))
            r = probs[frame,method]
            need(r['graded'] == result['decided'] and r['zero_mass'] == result['zero_mass'], 'Probability denominator mismatch')
            for metric in ('brier','bias','log_loss','auc'):
                x,y = result[metric], r[metric]
                need(x is None and y is None or x is not None and y is not None and math.isclose(x,y,abs_tol=1e-12,rel_tol=0),
                     'Probability metric differs: '+frame+'/'+method+'/'+metric)
            n_scores += 1
        for r in primary:
            if r['frame'] != frame:
                continue
            if r['type'] == 'first-six':
                evidence_rows = unique(evidence['order_checks'], lambda o:(o['scope'],o['side']))
                o = evidence_rows[r['comparison'],r['side']]
                logs = []
                for w in WEEKS:
                    keys = (frame,r['comparison'],r['side'],w)
                    logs.append((w,*[ranks[keys+(method,)]['members'][:6] for method in ('website','C-0_cal')]))
                need(sha(json.dumps(logs,sort_keys=True,separators=(',',':')).encode()) == o['membership_sha256'],
                     'Independently reconstructed list membership or order differs')
                need(o['difference']==r['net_wins'] and o['delta_per_requested_slot']==r['delta']
                     and r['requested']==o['requested'] and r['overlap']==o['common_selections']
                     and r['net_unknown_bounds']==o['unresolved_win_count_bounds'], 'Paired selection endpoint mismatch')
                need(o['exact_week_bootstrap_support'][0] <= r['week_interval'][0] <= r['week_interval'][1]
                     <= o['exact_week_bootstrap_support'][1], 'Week interval outside exact resampling support')
                n_orders += len(WEEKS) * 2
            else:
                need(math.isclose(r['delta'],evidence['delta_brier'],abs_tol=1e-12,rel_tol=0), 'Paired Brier mismatch')
    return dict(schema='s81-separate-reference-crosscheck/1',primary_endpoints=len(primary),
                exact_ordered_first_six_by_method_week=n_orders,probability_cells=n_scores,
                probability_metrics=['binary Brier','mean probability minus observed proportion','natural log loss','AUC with half-credit ties'],
                scope='Compared independent source-capsule reconstruction to producer scores and weekly order bytes. The week interval bounds check uses the exhaustive support of four-week resampling. It does not reproduce bootstrap draws or authenticate provider clocks.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('reference','producer','orders','output'):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    a.output.write_text(json.dumps(verify(a.reference,a.producer,a.orders),sort_keys=True,indent=2)+'\n')
