"""Apply the registered four-week exposed-cohort sensitivity analysis."""
import argparse
from collections import defaultdict
import csv
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

REGISTRATION = Path(__file__).resolve().parents[1]/'docs/registrations/weekly-stability-v1.json'
CATEGORIES = ('pass_yd','pass_td','pass_cmp','pass_att','pass_int','rush_yd','rush_att','rec','rec_yd','rush_rec_yd')
WEEKS = (9,10,11,12)


def holm(probabilities):
    """Preserve the full preregistered family, including any untested hypotheses."""
    ordered = sorted((p,cat) for cat,p in probabilities.items() if p is not None)
    adjusted, prior = {}, 0
    for i,(p,cat) in enumerate(ordered):
        prior = max(prior,min(1,(len(probabilities)-i)*p))
        adjusted[cat] = prior
    return adjusted


def analyse(path):
    protocol=json.loads(REGISTRATION.read_bytes())
    if sha256(path.read_bytes()).hexdigest()!=protocol['source_sha256']:
        raise ValueError('Input differs from registered study')
    sums, known, eligible, fallback = (defaultdict(int) for _ in range(4))
    seen=set()
    with path.open(newline='') as stream:
        for r in csv.DictReader(stream):
            wk,cat=int(r['week']),r['category']
            identity=wk,r['game'],r['player'],cat
            if identity in seen or wk not in WEEKS or cat not in CATEGORIES or r['scope']!='EXPOSED_NATIVE_ONLY_REPLAY':
                raise ValueError('unregistered case or repeated opportunity')
            seen.add(identity)
            key=cat,wk
            eligible[key]+=1
            if r['actual']=='':
                continue
            y,p,b=map(Decimal,(r['actual'],r['candidate'],r['none']))
            if not r['candidate_factor']:
                if p!=b:
                    raise ValueError('unqualified estimate failed raw fallback')
                fallback[key]+=1
            known[key]+=1
            sums[key]+=abs(y-p)-abs(y-b)
    rows, probabilities = [], {}
    for cat in CATEGORIES:
        blocks=[sums[cat,w] for w in WEEKS]
        total=sum(blocks)
        ns=[known[cat,w] for w in WEEKS]
        n=sum(ns)
        weeks={str(w):{'eligible':eligible[cat,w],'known':known[cat,w],
                       'delta_mae':float(sums[cat,w]/known[cat,w]) if known[cat,w] else None} for w in WEEKS}
        leave_out=[(total-b)/(n-k) for b,k in zip(blocks,ns) if n>k]
        p=None
        if all(ns):
            flips=[sum(s*v for s,v in zip(signs,blocks)) for signs in product((-1,1),repeat=4)]
            p=sum(abs(v)>=abs(total) for v in flips)/len(flips)
        probabilities[cat]=p
        rows.append({'category':cat,'eligible':sum(eligible[cat,w] for w in WEEKS),'known':n,
                     'fallback_on_known':sum(fallback[cat,w] for w in WEEKS),'weeks':weeks,
                     'delta_mae':float(total/n) if n else None,'loo_range':[float(min(leave_out)),float(max(leave_out))] if leave_out else None,
                     'improving_weeks':sum(b<0 and k>0 for b,k in zip(blocks,ns)),
                     'worsening_weeks':sum(b>0 and k>0 for b,k in zip(blocks,ns)),
                     'tied_weeks':sum(b==0 and k>0 for b,k in zip(blocks,ns)),'p_week_sign_flip':p})
    adjusted=holm(probabilities)
    for r in rows:r['p_holm']=adjusted.get(r['category'])
    return {'study':protocol['id'],'input_sha256':protocol['source_sha256'],'registration_sha256':sha256(REGISTRATION.read_bytes()).hexdigest(),
            'qualification':'Development-exposed sensitivity analysis','eligible':len(seen),'known':sum(known.values()),'categories':rows}


def publish(result,directory):
    directory.mkdir(parents=True,exist_ok=True)
    rows=[{'season':2026,'category':r['category'],'eligible':r['eligible'],'known':r['known'],
           'fallback_on_known':r['fallback_on_known'],'delta_mae':r['delta_mae'],
           'loo_min':r['loo_range'][0],'loo_max':r['loo_range'][1],'weeks_improved':r['improving_weeks'],
           'p_week_sign_flip':r['p_week_sign_flip'],'p_holm':r['p_holm'],'status':'Development-exposed',
           'model':'opportunity-rate-exploratory-v0'} for r in result['categories']]
    raw=(json.dumps(rows,sort_keys=True,separators=(',',':'))+'\n').encode()
    (directory/'by-category.json').write_bytes(raw)
    columns=['category','known','eligible','delta_mae','loo_min','loo_max','weeks_improved',
             'p_week_sign_flip','p_holm','fallback_on_known','model','status','season']
    labels=['Category','Known outcomes','Literal pairs','MAE change vs raw','Lowest leave-week-out change',
            'Highest leave-week-out change','Improving weeks (of 4)','Paired week sensitivity p','Holm-adjusted p',
            'Raw fallbacks among known','Model','Qualification','Season']
    ds={'id':'weekly_stability','title':'V0 stability across exposed weeks','status':'Experimental',
        'source_url':'https://github.com/NickNicky19/NFL-matchup-context-lab/blob/main/reports/weekly-stability.md',
        'description':'2026 Weeks 9–12. Negative change means lower error. The range omits one week at a time. Four weeks provide only 16 whole-week sign allocations.',
        'row_count':len(rows),'columns':[{'key':k,'label':l} for k,l in zip(columns,labels)],
        'partitions':[{'path':'by-category.json','season':2026,'rows':len(rows),'sha256':sha256(raw).hexdigest()}]}
    (directory/'index.json').write_text(json.dumps({'schema_version':1,'season':2026,'revision':result['registration_sha256'],'datasets':[ds]},indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cases',type=Path)
    p.add_argument('--site',type=Path)
    args=p.parse_args()
    result=analyse(args.cases)
    if args.site: publish(result,args.site)
    print(json.dumps(result,indent=2))
