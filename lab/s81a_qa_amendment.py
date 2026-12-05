"""Check the separate whole-line sensitivity with exact donor counts at both adjacent half points."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction as F
import gzip
import json
from pathlib import Path


def rows(path):
    with gzip.open(path,'rt') as f:yield from map(json.loads,f)


def verify(source,original,revised):
    old={r['case']:r for r in rows(original)}
    league=defaultdict(Counter);people=defaultdict(Counter)
    for r in rows(source):
        if int(r['season'])!=2025:continue
        for cat in ('pass_yd','rush_yd','rec_yd','rec'):
            v=r['full'].get(cat)
            if v is not None:
                league[r['role'],cat][v]+=1
                people[r['role'],r['player'],cat][v]+=1
    checked=Counter();curves=defaultdict(lambda:defaultdict(set))
    for r in rows(revised):
        b=old.pop(r['case']);line=F(b['line'])
        for key in ('athlete','event','team','category','variant','frame','week','cutoff','quotes','points','sides','personal_fallback'):
            if r[key]!=b[key]:raise ValueError('Amendment changed '+key)
        q=league[b['position'],b['category']];h=people[b['position'],b['athlete'],b['category']];n=sum(q.values());m=sum(h.values())
        for method,vector in r['laws'].items():
            present=tuple(F(x) for x in vector)
            if line.denominator!=1:
                if b['laws'][method]!=vector:raise ValueError('Originally frozen half-line forecast changed')
                checked['unchanged_half_line_vectors']+=1
            else:
                def over(t):
                    prob=F(1+2*sum(c for x,c in q.items() if x>t),2+2*n)
                    if method=='player-shrink8' and m>=4:prob=(8*prob+sum(c for x,c in h.items() if x>t))/(8+m)
                    return prob
                below,above=over(line-F(1,2)),over(line+F(1,2))
                expected=(1-below,below-above,above)
                if present!=expected:raise ValueError('Incorrect whole-line interpolation')
                checked['checked_integer_vectors']+=1
            if min(present)<0 or sum(present)!=1:raise ValueError('Incoherent conditional class probability')
            curves[b['frame'],b['athlete'],b['event'],b['category'],b['cutoff'],method][line].add(present[2])
    if old:raise ValueError('Amendment omitted original cases')
    for curve in curves.values():
        keys=sorted(curve)
        for a,b in zip(keys,keys[1:]):
            if max(curve[b])>min(curve[a]):raise ValueError('Increasing Over probability at higher threshold')
            checked['adjacent_survival_checks']+=1
    return dict(schema='s81a-independent-integer-sensitivity/1',counts=dict(checked),
                scope='Every supplied noninteger class vector matches its original strings. Integer probabilities were reconstructed from the original 2025 donor census at both neighboring half points. The original scores and their two exceptions remain in the original edition.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('source','original','amended','output'):parser.add_argument(name,type=Path)
    a=parser.parse_args()
    a.output.write_text(json.dumps(verify(a.source,a.original,a.amended),sort_keys=True,indent=2)+'\n')
