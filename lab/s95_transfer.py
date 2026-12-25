"""Descriptive sensitivity on released W13–15 grades only. Never issue a forecast."""
import math
import json
import copy
import sys
from fractions import Fraction as F
from pathlib import Path
from statistics import mean
from .selection_policy import digest,encoded
from .sources import immutable_write
from . import s86_grades as g
from .s78_forward import ordered
from .s95 import required,side,ROOT

HALF=F(1,2)


def summarize(rows):
    calls=[(p,y) for p,y in rows if p is not None and y is not None]
    if not calls:
        return dict(n=0)
    pos=[p for p,y in calls if y]
    neg=[p for p,y in calls if not y]
    auc=(sum((a>b)+(a==b)/2 for a in pos for b in neg)/(len(pos)*len(neg))) if pos and neg else None
    def metrics(data):
        obs=[float(p if y else 1-p) for p,y in data]
        return dict(brier=float(mean((p-y)**2 for p,y in data)),
                    log_loss=mean(-math.log(q) for q in obs) if min(obs)>0 else 'infinite',
                    mean_score=float(mean(p for p,y in data)))
    return dict(n=len(calls),observed=float(mean(y for p,y in calls)),auc=auc,
                original=metrics(calls),half_neutral=metrics([((p+HALF)/2,y) for p,y in calls]),
                neutral=metrics([(HALF,y) for p,y in calls]))


def review(owner):
    report=ROOT/'reports/section95'
    bindings=json.loads((report/'bindings.json').read_bytes())
    rows=[]
    count=0
    for w in (13,14,15):
        if w==15:
            base=owner/'section78/forward/weekly/2026/w15'
            issue=ROOT/'releases/section78/forward/2026/w15/issue.json'
            path,wit,ledger=base/'issued.json.gz',issue.with_name('witness.json'),base/'ledger'
        else:
            path,issue,wit,ledger=g.mixture_files(owner,w)
        pkt,pub,proof=g.mix.verified_issue(path,issue,wit)
        key,gr,bad=g.ledger.reopen(ledger/'grades',issue_sha=digest(pub),input_sha=pub['private_packet_sha256'])
        b,=[b for b in bindings if b['study']=='78' and b['week']==str(w)]
        required(not bad and key==digest(gr)==b['grade'] and digest(pkt)==b['issue'] and
                 digest(pub)==b['public'] and digest(proof)==b['witness'])
        labels=g.read(ledger/'labels'/(gr['labels_sha256']+'.json.gz'))
        required(digest(labels)==gr['labels_sha256'])
        top={i for o in pkt['lists'] if o['model']=='player' and o['capacity']==6 and o['side']!='mixed'
             for i in o['ordered']}
        cases=copy.deepcopy(pkt['cases'])
        for r,l in zip(cases,labels,strict=True):
            required(r['offer_id']==l['offer_id'] and r['week']==w and r['season']==2026 and r['line']%1==.5)
            actual=l['actual']
            y=None if actual is None else int(actual>r['line'])
            required((y is None and l['state']=='unresolved') or (y is not None and l['state']==('over' if y else 'under')))
            z=r['methods']['player']
            p=F(*z['over']) if z and z['over'] is not None else None
            if p is not None:
                q=(p+HALF)/2
                required(0<=p<=1 and side(p)==side(q)==z['side'])
                z['over']=[q.numerator,q.denominator]
            rows.append((w,r['category'],p,y,r['offer_id'] in top))
        required(ordered(cases)==pkt['lists'])
        count+=sum(o['model']=='player' for o in pkt['lists'])
    out=[]
    for w in (0,13,14,15):
        for cat in ['all',*sorted({r[1] for r in rows})]:
            group=[(p,y,t) for week,k,p,y,t in rows if w in (0,week) and cat in ('all',k)]
            for scope in ('board','over','under','first-six-over','first-six-under'):
                s=scope.split('-')[-1]
                data=[(1-p if s=='under' else p,1-y if s=='under' and y is not None else y)
                      for p,y,t in group if scope=='board' or (p is not None and side(p)==s and
                      (not scope.startswith('first') or t))]
                out.append(dict(week=w,category=cat,scope=scope,terms=len(data),
                                missing=sum(p is None for p,y in data),unknown=sum(y is None for p,y in data),
                                **summarize(data)))
    return dict(rows=out,orders_preserved=count,source=digest(bindings))


if __name__=='__main__':
    immutable_write(Path(sys.argv[2]),encoded(review(Path(sys.argv[1]))))
