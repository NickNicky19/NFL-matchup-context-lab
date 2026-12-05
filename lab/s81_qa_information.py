"""Recompute the opportunity-law score cells using frozen memberships, ratios, and original grades."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path

from .s81_qa import need, outcome, probability_metrics, stream, unique


def verify(folder, source):
    predictions = unique(stream(folder/'case-probabilities.ndjson.gz'),lambda r:r['case_id'])
    grades = unique(stream(folder/'grades.ndjson.gz'),lambda r:r['case_id'])
    need(predictions.keys() == grades.keys(),'Information case/classification populations differ')
    labels = {k:outcome(grades[k],r) for k,r in predictions.items()}
    checks = set()
    for reported in json.loads(source.read_bytes())['probabilities']:
        category,mask,policy,method = (reported[k] for k in ('category','mask','population','method'))
        cell = (category,mask,policy,method)
        need(cell not in checks,'Repeated score cell')
        checks.add(cell)
        decisions = []
        eligible = supported = 0
        for k,r in predictions.items():
            if r['category'] != category:
                continue
            flag = {'all-original-statistical':None,'native-strict-both':'strict','native-broader-statistical':'statistical'}[mask]
            if flag and not r[flag]:
                continue
            if policy == 'matched-feature' and (r['ratio'] is None or 'base' not in r):
                continue
            eligible += 1
            if 'base' not in r:
                continue
            supported += 1
            if labels[k][1]:
                probability = Fraction(1,2) if method=='neutral' else Fraction(*r[method])
                decisions.append((probability, labels[k][0]=='over'))
        observed = probability_metrics(decisions)
        need((reported['eligible'],reported['law_available'],reported['qualified']) == (eligible,supported,len(decisions)),
             'Information coverage differs')
        for metric in ('brier','log_loss','bias','auc'):
            a,b = observed.get(metric), reported.get(metric)
            need(a is None and b is None or a is not None and b is not None and math.isclose(a,b,abs_tol=1e-12,rel_tol=0),
                 f'Information {metric} differs in {cell}')
    return dict(schema='s81-independent-opportunity-score-check/1',original_case_grade_joins=len(labels),
                score_cells=len(checks),categories=sorted(set(k[0] for k in checks)),
                scope='Recomputed binary Brier, log loss, AUC, signed probability bias and support for all supplied opportunity probability cells from frozen case probabilities and separate grades. Inputs are development-exposed.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ('folder','source','output'):
        parser.add_argument(k,type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(verify(args.folder,args.source),sort_keys=True,indent=2)+'\n')
