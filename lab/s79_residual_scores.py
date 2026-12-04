"""Evaluate frozen residual and baseline predictions with the registered outcome masks."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .s77_windows import CATS, digest, encode, gz_records, put
from .s79_residual import ARMS, CONTROL, NEUTRAL, PREV, PRIMARY, REGISTRATION, frac, grade_eligible
from .selection_policy import PICK_LIMITS

CAPACITIES=(1,2,3,4,5,6,10,12,20)
METHODS=(*ARMS,PREV,NEUTRAL,*CONTROL)
SIDES=('over','under','mixed')


def binary_auc(p,y):
    pos = sum(y)
    neg = len(y)-pos
    if not pos or not neg:
        return None
    order=np.argsort(p,kind='stable')
    scores, labels = p[order],y[order]
    begin=np.flatnonzero(np.r_[True,scores[1:]!=scores[:-1]])
    multi=np.diff(np.r_[begin,len(scores)])
    midrank=begin+(multi+1)/2
    return float((sum(midrank*np.add.reduceat(labels,begin))-pos*(pos+1)/2)/(pos*neg))


def summarize(rows,method):
    available = [r for r in rows if method in r['laws']]
    numeric = [r for r in available if r['qualified'] and r['laws'][method][1] is not None]
    binary = [r for r in available if r['qualified'] and r['laws'][method][0] is not None]
    issued = [(r,r['ranks'][method][0]) for r in available if method in r['ranks']]
    tally=Counter(verdict(r,side) for r,side in issued)
    s=dict(eligible=len(rows),available=len(available),no_forecast=len(rows)-len(available),issued=len(issued),
           abstentions=len(available)-len(issued),issued_over=sum(side=='over' for _,side in issued),
           issued_under=sum(side=='under' for _,side in issued),wins=tally['win'],losses=tally['loss'],
           dnp=tally['dnp'],unknown=tally['unknown'],pushes=tally['push'],known_outcomes=sum(r['actual'] is not None for r in rows),
           known_unconfirmed_use=sum(r['actual'] is not None and not r['qualified'] for r in rows),
           eligible_dnp=sum(r['state']=='dnp' for r in rows),eligible_unknown=sum(r['state']=='unknown' for r in rows),
           accuracy=tally['win']/(tally['win']+tally['loss']) if tally['win']+tally['loss'] else None,
           graded=len(binary),point_graded=len(numeric),games=len({r['game'] for r in binary}),players=len({r['person'] for r in binary}),
           weeks=len({r['week'] for r in binary}),years=len({r['season'] for r in binary}),
           issued_games=len({r['game'] for r,_ in issued}),point_games=len({r['game'] for r in numeric}),
           mae=None,rmse=None,bias=None,brier=None,multiclass_sum_brier=None,log_loss=None,log_loss_state='unavailable',
           zero_mass_actuals=0,auc=None,observed_over=None,mean_p_over=None,over_calibration_gap=None)
    if numeric and len({r['category'] for r in numeric})==1:
        err=np.array([float(r['laws'][method][1])-r['actual'] for r in numeric])
        s.update(mae=float(np.mean(abs(err))),rmse=float(np.sqrt(np.mean(err**2))),bias=float(np.mean(err)))
    if binary:
        p=np.array([float(r['laws'][method][0]) for r in binary])
        y=np.array([int(r['state']=='over') for r in binary])
        # Use exact complements for positive probabilities indistinguishable from one as floats.
        m=np.array([float(r['laws'][method][0] if r['state']=='over' else 1-r['laws'][method][0]) for r in binary])
        q=float(np.mean((p-y)**2))
        zero=int(np.sum(m==0))
        s.update(brier=q,multiclass_sum_brier=2*q,log_loss=None if zero else float(-np.mean(np.log(m))),
                 log_loss_state='infinite' if zero else 'finite',zero_mass_actuals=zero,auc=binary_auc(p,y),
                 observed_over=float(y.mean()),mean_p_over=float(p.mean()),over_calibration_gap=float(np.mean(p-y)))
    return s


def reliability(rows,method):
    buckets=defaultdict(list)
    for r in rows:
        if method not in r['laws'] or r['laws'][method][0] is None:
            continue
        p=r['laws'][method][0]
        for view,mass in (('over',p),('selected',max(p,1-p))):
            if view=='selected' and p==F(1,2):
                continue
            buckets[view,min(9,int(mass*10))].append((r,mass))
    out=[]
    for (view,b),values in sorted(buckets.items()):
        good=[(r,p) for r,p in values if r['qualified']]
        if view=='over':
            actual=[r['state']=='over' for r,p in good]
        else:
            actual=[r['state']==r['ranks'][method][0] for r,p in good]
        mean=sum(float(p) for r,p in good)/len(good) if good else None
        accuracy=sum(actual)/len(good) if good else None
        out.append(dict(view=view,bin=f'{b*10}–{(b+1)*10}%',issued=len(values),graded=len(good),
                        games=len({r['game'] for r,p in good}),players=len({r['person'] for r,p in good}),
                        weeks=len({r['week'] for r,p in good}),confidence=mean,accuracy=accuracy,
                        gap=mean-accuracy if good else None,wins=sum(actual),ungraded=len(values)-len(good)))
    return out


def verdict(r,side):
    if r['state'] in ('dnp','unknown','push'):
        return r['state']
    return 'win' if r['state']==side else 'loss'


def exact_rank(row,method,p,point):
    if p is not None:
        if p==F(1,2):
            return None
        return ('over',p) if p>F(1,2) else ('under',1-p)
    if point is None or row['category'] not in PICK_LIMITS:
        return None
    gap=point-frac(row['line'])
    if not gap:
        return None
    if method=='saved-website':
        scaled=frac(row['scaled_gap'])
        if scaled is None or not scaled or (gap>0)!=(scaled>0):
            return None
    else:
        scaled=gap/frac(PICK_LIMITS[row['category']][0])
    return ('over' if gap>0 else 'under',abs(scaled))


def read_frozen(private,mixtures):
    reg=json.loads(REGISTRATION.read_text())
    if digest(mixtures/'grade-join.ndjson.gz')!=reg['inputs']['mixtures/grade-join.ndjson.gz']:
        raise ValueError('unqualified grade archive')
    grades={}
    for g in gz_records(mixtures/'grade-join.ndjson.gz'):
        if g['case_id'] in grades:
            raise ValueError('duplicate grade')
        grades[g['case_id']]=g
    seen=set()
    for r in gz_records(private/'residual-forecasts.ndjson.gz'):
        if r['case_id'] in seen:
            raise ValueError('duplicate frozen case')
        seen.add(r['case_id'])
        g=grades[r['case_id']]
        actual=g['actual']
        if actual is not None:
            state='over' if actual>r['line'] else 'under' if actual<r['line'] else 'push'
        else:
            state='dnp' if g['source_state']=='statistical DNP' else 'unknown'
        if state!=g['statistical_side']:
            raise ValueError('exact line/grade disagreement')
        r.update(actual=actual,state=state,qualified=grade_eligible(g),ranks={})
        r['laws']={m:(F(n,d) if n is not None else None,F(*pt) if pt is not None else None) for m,(n,d,pt) in r['laws'].items()}
        r['common']=r['common78'] and PRIMARY in r['laws']
        for m,(p,pt) in r['laws'].items():
            rank=exact_rank(r,m,p,pt)
            if rank is not None:
                r['ranks'][m]=rank
        yield r
    if seen!=set(grades):
        raise ValueError('different frozen and outcome cases')


def paired(rows,category,baseline):
    eligible=[r for r in rows if r['common'] and (category=='all' or r['category']==category) and (not baseline.startswith('saved-c-') or all(m in r['laws'] for m in ('saved-c-0_raw','saved-c-0_cal')))]
    matched=[r for r in eligible if r['qualified'] and baseline in r['laws']]
    report=dict(category=category,method=PRIMARY,baseline=baseline,eligible=len(eligible),matched=len(matched),
                games=len({r['game'] for r in matched}),weeks=len({r['week'] for r in matched}),
                players=len({r['person'] for r in matched}),brier=None,baseline_brier=None,delta=None,intervals={})
    if not matched:
        return report
    p=np.array([float(r['laws'][PRIMARY][0]) for r in matched])
    q=np.array([float(r['laws'][baseline][0]) for r in matched])
    y=np.array([r['state']=='over' for r in matched])
    a=(p-y)**2
    b=(q-y)**2
    diff=a-b
    report.update(brier=float(a.mean()),baseline_brier=float(b.mean()),delta=float(diff.mean()))
    if report['games'] < 4 or report['weeks'] < 3:
        return report
    for axis in ('game','week'):
        seed=int.from_bytes(sha256(('|'.join(('s79-residual',category,baseline,axis))).encode()).digest()[:8],'big')
        rng=np.random.default_rng(seed)
        _,inverse=np.unique([r[axis] for r in matched],return_inverse=True)
        sums=np.bincount(inverse,weights=diff)
        counts=np.bincount(inverse)
        idx=rng.integers(len(sums),size=(10000,len(sums)))
        boot=sums[idx].sum(axis=1)/counts[idx].sum(axis=1)
        levels = [('nominal_95', .05)] if category=='all' else [('nominal_95', .05),('familywise_95',.05/24)]
        report['intervals'][axis]={label:np.quantile(boot,[alpha/2,1-alpha/2]).tolist() for label,alpha in levels}
    return report


def rankings(rows,private):
    """Save full maximum-capacity lists once. Each registered capacity is an exact prefix."""
    out=[]
    members=[]
    weeks=sorted({r['week'] for r in rows})
    for mask in ('own','common'):
        subset=[r for r in rows if mask=='own' or r['common']]
        for method in METHODS:
            ranked=defaultdict(list)
            for r in subset:
                if method not in r['ranks']:
                    continue
                side,score=r['ranks'][method]
                for category in ('all',r['category']):
                    for group in ('mixed',side):
                        ranked[category,group,r['week']].append((-score,r['case_id'],r,side))
            for category in ('all',*CATS):
                for side in SIDES:
                    sums=defaultdict(Counter)
                    for week in weeks:
                        ordered=sorted(ranked[category,side,week],key=lambda v:(v[0],v[1]))
                        athletes=set()
                        selected=[]
                        for score,cid,r,direction in ordered:
                            if r['person'] in athletes:
                                continue
                            selected.append((cid,direction,verdict(r,direction)))
                            athletes.add(r['person'])
                            if len(selected)==max(CAPACITIES):
                                break
                        if selected:
                            members.append(dict(method=method,category=category,mask=mask,week=week,side=side,members=selected))
                        for cap in CAPACITIES:
                            tally=sums[cap]
                            origins=selected[:cap]
                            tally.update(x[2] for x in origins)
                            tally['filled']+=len(origins)
                            tally['unfilled']+=cap-len(origins)
                            tally['filled_lists']+=len(origins)==cap
                            tally['fully_graded_lists']+=len(origins)==cap and all(x[2] in ('win','loss') for x in origins)
                            tally['all_hit_lists']+=len(origins)==cap and all(x[2]=='win' for x in origins)
                    for cap in CAPACITIES:
                        t=sums[cap]
                        w,l=t['win'],t['loss']
                        out.append(dict(mask=mask,method=method,category=category,side=side,capacity=cap,
                             weeks=len(weeks),wins=w,losses=l,accuracy=w/(w+l) if w+l else None,
                             wins_per_slot=w/(len(weeks)*cap),unfilled=t['unfilled'],dnp=t['dnp'],unknown=t['unknown'],pushes=t['push'],
                             filled=t['filled'],filled_lists=t['filled_lists'],fully_graded_lists=t['fully_graded_lists'],all_hit_lists=t['all_hit_lists']))
    put(private/'residual-rank-members.ndjson.gz',members,immutable=True)
    return out


def score(private,mixtures,public):
    rows=list(read_frozen(private,mixtures))
    ordinary=[]
    bins=[]
    for mask in ('own','common','common-c'):
        pool=[r for r in rows if mask=='own' or r['common'] and (mask!='common-c' or all(m in r['laws'] for m in ('saved-c-0_raw','saved-c-0_cal')))]
        for cat in ('all',*CATS):
            subset=[r for r in pool if cat=='all' or r['category']==cat]
            for m in METHODS:
                keys=dict(mask=mask,category=cat,method=m)
                ordinary.append({**keys,**summarize(subset,m)})
                if mask=='common':
                    bins.extend({**keys,**b} for b in reliability(subset,m))
    freeze=json.loads((private/'residual-freeze.json').read_text())
    core=dict(id='s79-provider-error-transport-v1',registration_sha256=digest(REGISTRATION),
         offer_population=len(rows),s78_common=sum(r['common78'] for r in rows),common=sum(r['common'] for r in rows),
         source_sha256=freeze['source_hashes'],forecasts_sha256=digest(private/'residual-forecasts.ndjson.gz'),
         donors_sha256=digest(private/'residual-donors.ndjson.gz'),donor_weeks=freeze['weeks'],
         evidence='Development-exposed W5–12. Forecast and source-label availability clocks remain retrospective; statistical all-hit distinct from venue settlement.',
         masks='Own = all original offers; common = original S78 common-all and available contracted residual; common-c additionally requires both saved C H1 laws.',
         direction='Grade known exact half-point statistical decisions. DNP/unknown separated. Binary and point scores require confirmed offensive appearance; no imputed prices or venue action.',
         units='Point bias = prediction minus actual. Heterogeneous category units are never pooled. Positive Over calibration gap = predicted Over rate exceeds observed.',
         ordinary=ordinary,reliability=bins,error_distributions=freeze['error_distributions'],
         pairs=[paired(rows,c,b) for c in CATS for b in (NEUTRAL,'all-p050')],
         exploratory_pooled_pairs=[paired(rows,'all',b) for b in (NEUTRAL,PREV,'all-p050','saved-c-0_raw','saved-c-0_cal')])
    public.mkdir(parents=True,exist_ok=True)
    (public/'residual-results.json').write_bytes(encode(core))
    ranked=rankings(rows,private)
    # Registered capacities are prefixes; only group aggregates may leave the owner package.
    (public/'residual-ranks.json').write_bytes(encode(dict(method='registered exact rank; one athlete per list',rows=ranked,
        portfolio='Each complete statistical list is counted once. No venue settlement or joint probabilistic claim.',
        frozen_members_sha256=digest(private/'residual-rank-members.ndjson.gz'))))
    return core


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('private','mixtures','public'):
        ap.add_argument('--'+name,type=Path,required=True)
    args=ap.parse_args()
    core=score(args.private,args.mixtures,args.public)
    print(json.dumps({k:core[k] for k in ('offer_population','s78_common','common','forecasts_sha256','donors_sha256')}))
