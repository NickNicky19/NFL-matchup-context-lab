"""Score the two single-use fitted artifacts without calling a solver or changing a fit."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from . import s81_fits as original
from . import s80_policy as selection
from .s81_saved_scores import list_summary, group_loss_bounds

ROOT = Path(__file__).resolve().parents[1]
RIDGE = 'receiving-yardage-residual-ridge-proposal-v1'
CALIBRATION = 'proposed-reception-provider-error-calibration-v1'
FIT = 'authorized-fit'
PERIODS = original.PERIODS
SEED = 20261203
DRAWS = 10000
KEY = ('season','week','event','player_id','category')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_lines(path):
    with gzip.open(path, 'rt') as stream:
        return [json.loads(line) for line in stream]


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False)+'\n')


def fitted(root, model):
    folder = root/'section81/fits'/model
    receipt = json.loads((folder/'fit-receipt.json').read_bytes())
    consumed = json.loads((folder/'consumed.json').read_bytes())
    if receipt['charged_fits'] != 1 or consumed['charged_fits'] != 1 or receipt['model_id'] != model:
        raise ValueError('Incorrect canonical fit consumption')
    if any(receipt.get(k)!=v for k,v in consumed.items()):
        raise ValueError('Canonical fit start and completion identity disagree')
    expected={RIDGE:original.PROPOSAL_SHA[0],CALIBRATION:original.PROPOSAL_SHA[1]}.get(model)
    if expected is not None and receipt.get('proposal_sha256')!=expected:
        raise ValueError('Canonical fit belongs to another proposal')
    for name, expected in receipt['files'].items():
        if digest(folder/name) != expected:
            raise ValueError('Canonical fitted artifact changed')
    return read_lines(folder/'predictions.ndjson.gz'), receipt


def scopes(rows):
    return dict(cases=len(rows), athletes=len({r['athlete'] for r in rows}),
                games=len({r['game'] for r in rows}), weeks=sorted({r['week'] for r in rows}))


def interval(rows, deltas, weights=None, multiple=1, normalization=None):
    """Resample entire paired games or weeks. Repeated offers retain their declared weights."""
    if not rows:
        return dict(game_interval=None, week_interval=None)
    weights=np.ones(len(rows)) if weights is None else np.asarray(weights)
    result={}
    for axis in ('game','week'):
        grouped=defaultdict(lambda: [0.,0.])
        for r, delta, weight in zip(rows,deltas,weights,strict=True):
            grouped[r[axis]][0] += float(delta)*weight
            grouped[r[axis]][1] += weight
        blocks=np.array([grouped[k] for k in sorted(grouped)])
        if len(blocks)<2:
            result[axis+'_interval']=None
            continue
        rng=np.random.default_rng(SEED)
        ix=rng.integers(len(blocks),size=(DRAWS,len(blocks)))
        samples=blocks[ix].sum(axis=1)
        denom=samples[:,1] if normalization is None else normalization
        estimates=samples[:,0]/denom
        result[axis+'_interval']=np.quantile(estimates,[.025/multiple,1-.025/multiple]).tolist()
    return result


def point_score(rows, method):
    errors=np.array([r['points'][method]-r['actual'] for r in rows])
    return dict(method=method, **scopes(rows), mae=float(np.mean(abs(errors))),
                rmse=float(np.sqrt(np.mean(errors**2))), bias=float(np.mean(errors)))


def point_analysis(features,labels,predictions):
    ix=original.unique(labels,KEY)
    saved={tuple(r['identity']):r for r in predictions}
    rows=[]
    for r in features:
        if r['category']!='rec_yd': continue
        k=tuple(r[t] for t in KEY)
        p=saved[k]; g=ix[k]
        if p['actual'] != g['actual'] or p['grade']!=g['grade']:
            raise ValueError('Fitted point and original grade mismatch')
        points={m:r[m] if r[m] is not None else r['none'] for m in original.POINT_CONTROLS}
        rows.append(dict(athlete=r['gsis'],game=r['game'],week=r['week'],supported=not p['fallback'],
                         actual=g['actual'],grade=g['grade'],points=points|{FIT:p['full_precision_point']},
                         identity=list(k)))
    panels=[]; effects=[]
    for period in PERIODS:
        eligible=[r for r in rows if original.phase(r['week'])==period]
        for mask in ('supported','full-policy-raw-fallback'):
            pool=[r for r in eligible if mask!='supported' or r['supported']]
            good=[r for r in pool if r['grade']=='numeric']
            census=dict(period=period,mask=mask,eligible=len(eligible),available=len(pool),
                        fallback=sum(not r['supported'] for r in pool),
                        dnp=sum(r['grade']=='dnp' for r in pool),unknown=sum(r['grade']=='unknown' for r in pool))
            for method in (FIT,*original.POINT_CONTROLS):
                panels.append(census|point_score(good,method))
            for ref in original.POINT_CONTROLS:
                delta=[abs(r['points'][FIT]-r['actual'])-abs(r['points'][ref]-r['actual']) for r in good]
                effects.append(dict(**census,reference=ref,method=FIT,metric='MAE',primary=ref=='none',
                                    delta=float(np.mean(delta)),**scopes(good),**interval(good,delta)))
    return rows,panels,effects


def probabilities(records,labels,predictions,saved):
    grades={r['case_id']:r for r in labels}
    fit={r['case_id']:r for r in predictions}
    others={r['case_id']:r for r in saved if r['category']=='rec'}
    rows=[]
    for r in records:
        if r['category']!='rec':continue
        g=grades[r['case_id']];p=fit[r['case_id']]
        if p['line']!=r['line'] or p['source_revision']!=r['source_revision'] or p['statistical_side']!=g['statistical_side']:
            raise ValueError('Calibration exact offer or label mismatch')
        laws={m:float(Fraction(*v[:2])) for m,v in r['laws'].items() if v[0] is not None}
        if p['probability_over'] is not None:laws[FIT]=p['probability_over']
        if r['case_id'] in others:
            s=others[r['case_id']]
            if s['revision']!=r['source_revision'] or s['line']!=r['line'] or s['game']!=r['game']:
                raise ValueError('Saved C/other law origin mismatch')
            for m,v in s['values'].items():
                if v['p'] is not None:laws[m]=float(Fraction(*v['p']))
        fallback=next((m for m in (original.CONTRACTED,'earlier-category-prevalence','neutral-050') if m in laws),None)
        if fallback is None:raise ValueError('Missing full-policy fallback')
        row=dict(case_id=r['case_id'],athlete=r['person'],game=r['game'],week=r['week'],line=r['line'],
                 period=original.phase(r['week']),state=g['source_state'],side=g['statistical_side'],
                 qualified=g['source_state']=='qualified offensive appearance' and g['statistical_side'] in ('over','under'),
                 probabilities=laws,supported=FIT in laws,fallback=fallback)
        row['probabilities']['fit-with-fallback']=laws.get(FIT,laws[fallback])
        rows.append(row)
    return rows


def probability_score(rows,method,weighted=False):
    known=[r for r in rows if r['qualified'] and method in r['probabilities']]
    support=[r for r in rows if method in r['probabilities']]
    if not known:return dict(method=method,eligible=len(rows),issued=len(support),graded=0)
    p=np.array([r['probabilities'][method] for r in known]);y=np.array([r['side']=='over' for r in known],dtype=float)
    counts=Counter((r['athlete'],r['game']) for r in known)
    w=np.array([1/counts[r['athlete'],r['game']] if weighted else 1 for r in known],dtype=float);w/=w.sum()
    mass=np.where(y==1,p,1-p)
    bins=[]
    for k in range(10):
        members=np.flatnonzero(np.minimum(9,np.floor(p*10))==k)
        if len(members):
            sw=w[members]/w[members].sum()
            bins.append(dict(bin=k,cases=len(members),mean_probability=float(sum(p[members]*sw)),
                             observed_over=float(sum(y[members]*sw))))
    correct=np.where(p>.5,y==1,y==0)
    conf=[]
    for threshold in (.6,.7,.8,.85,.9,.95):
        take=np.flatnonzero((np.maximum(p,1-p)>=threshold)&(p!=.5))
        conf.append(dict(threshold=threshold,issued=sum(max(r['probabilities'][method],1-r['probabilities'][method])>=threshold for r in support),
                         graded=len(take),wins=int(correct[take].sum()),
                         accuracy=float(correct[take].mean()) if len(take) else None,
                         predicted=float(np.maximum(p[take],1-p[take]).mean()) if len(take) else None,
                         games=len({known[i]['game'] for i in take}),athletes=len({known[i]['athlete'] for i in take}),
                         weeks=sorted({known[i]['week'] for i in take})))
    brier=float(sum(w*(p-y)**2));zero=int(sum(mass==0))
    return dict(method=method,weighting='one athlete-game' if weighted else 'one original offer',eligible=len(rows),issued=len(support),
                abstentions=len(rows)-len(support),graded=len(known),dnp=sum(r['side']=='dnp' for r in support),
                unknown=sum(r['side']=='unknown' for r in support),unconfirmed=sum(not r['qualified'] and r['side'] not in ('dnp','unknown') for r in support),
                binary_brier=brier,multiclass_sum_brier=2*brier,
                log_loss=None if zero else float(sum(w*-np.log(mass))),log_loss_infinite=zero>0,zero_mass=zero,
                auc=original.auc([(r['probabilities'][method],int(r['side']=='over')) for r in known]),
                mean_over=float(sum(w*p)),observed_over=float(sum(w*y)),bias=float(sum(w*(p-y))),
                athlete_game_units=len(counts),reliability=bins,confidence=conf,**{k:v for k,v in scopes(known).items() if k!='cases'})


def probability_analysis(rows):
    panels=[];effects=[]
    control_names=(original.LOCAL,original.CONTRACTED,'earlier-category-prevalence','neutral-050',
                   'all-p100','all-p050','all-p075','receptions-current','receptions-prior','C-0_raw','C-0_cal','C-direct')
    for period in PERIODS:
        target=[r for r in rows if r['period']==period]
        for mask in ('supported','full-policy-fallback'):
            pool=[r for r in target if r['supported']] if mask=='supported' else target
            candidate=FIT if mask=='supported' else 'fit-with-fallback'
            for weighted in (False,True):
                for method in (candidate,*control_names):
                    if any(method in r['probabilities'] for r in pool):
                        panels.append(dict(period=period,mask=mask,**probability_score(pool,method,weighted)))
            for reference in control_names:
                good=[r for r in pool if r['qualified'] and reference in r['probabilities'] and candidate in r['probabilities']]
                if not good:continue
                primary=reference in (original.CONTRACTED,'earlier-category-prevalence','neutral-050')
                for weighted in (False,True):
                    count=Counter((r['athlete'],r['game']) for r in good)
                    weights=[1/count[r['athlete'],r['game']] if weighted else 1 for r in good]
                    d=[(r['probabilities'][candidate]-(r['side']=='over'))**2-(r['probabilities'][reference]-(r['side']=='over'))**2 for r in good]
                    effects.append(dict(period=period,mask=mask,weighting='one athlete-game' if weighted else 'one original offer',
                                        method=candidate,reference=reference,metric='binary Brier',primary=primary,multiplicity=3 if primary else 1,
                                        delta=float(np.average(d,weights=weights)),challenger_brier=float(np.average([(r['probabilities'][candidate]-(r['side']=='over'))**2 for r in good],weights=weights)),reference_brier=float(np.average([(r['probabilities'][reference]-(r['side']=='over'))**2 for r in good],weights=weights)),**scopes(good),**interval(good,d,weights,multiple=3 if primary else 1)))
    return panels,effects


def selection_analysis(evidence,point_rows,prob_rows):
    """Use the pre-existing qualified historical board and its exact ranking and tie machinery."""
    frame,values=selection.load(evidence,statistical_sensitivity=True)
    point_map={tuple(r['identity']):r for r in point_rows}
    probs={r['case_id']:r for r in prob_rows}
    outcomes={r['case_id']:r for r in read_lines(selection.locked(evidence,'grades'))}
    all_boards=[r for w in sorted(frame) for r in frame[w] if 9<=w<=12 and r['category'] in ('rec','rec_yd')]
    results=[];all_orders=[];effects=[];ordinary=[]
    strict_ids={r['case_id'] for r in read_lines(selection.locked(evidence,'offers')) if r['edition']=='original_preslate' and r['price_type']=='Source multiplier'}
    for category,period,frame_name in ((c,p,f) for c in ('rec','rec_yd') for p in ('diagnostic','historical_replication') for f in ('broad-statistical','strict-two-sided')):
        board=[r for r in all_boards if r['category']==category and original.phase(r['week'])==period and (frame_name=='broad-statistical' or r['case_id'] in strict_ids)]
        refs=('website','raw-provider','half-classic','local-residual','contracted-residual')
        local_values={m:dict(values[m]) for m in refs}
        local_values[FIT]={}
        labels={}
        for r in board:
            i=r['case_id'];g=outcomes[i]
            labels[i]=g['statistical_side'] if g['source_state']=='qualified offensive appearance' else 'dnp' if g['statistical_side']=='dnp' else 'unknown'
            if category=='rec':
                p=probs.get(i)
                if p and FIT in p['probabilities']:
                    local_values[FIT][i]=selection.Value(probability=Fraction(p['probabilities'][FIT]))
            else:
                p=point_map.get((2026,r['week'],r['event'],r['player'],category))
                if p:
                    if abs(p['points']['none']-r['literal'])>1e-8:
                        raise ValueError('Ridge point source differs from original offered-line board')
                    local_values[FIT][i]=selection.Value(point=Fraction(p['points'][FIT]))
        methods=(FIT,*refs)
        pool=[r for r in board if all(r['case_id'] in local_values[m] for m in methods)]
        lookup={r['case_id']:dict(r,athlete=r['athlete']) for r in pool}
        def side(m,r):
            v=local_values[m][r['case_id']]
            if category=='rec_yd' and m==FIT:
                return selection.native_side(float(v.point),r)
            return selection.own(m,v,r)
        for scope in ('ranking-only','complete-policy'):
            for m in methods:
                for s in ('over','under','mixed'):
                    weekly=[]
                    weeks=[9] if period=='diagnostic' else [10,11,12]
                    for week in weeks:
                        eligible=[]
                        for r in pool:
                            if r['week']!=week:continue
                            chosen=side('website',r) if scope=='ranking-only' else side(m,r)
                            if chosen and (s=='mixed' or chosen==s):eligible.append((r,chosen))
                        rank_method='support-aware' if category=='rec_yd' and m==FIT else m
                        ranked=selection.ranking(rank_method,eligible,local_values[m],scope)
                        order=[(r['case_id'],chosen) for r,chosen in ranked]
                        weekly.append(order)
                        all_orders.append(dict(category=category,period=period,frame=frame_name,comparison=scope,method=m,side=s,week=week,members=order))
                    summary=list_summary(weekly,6,labels,lookup)
                    results.append(dict(category=category,period=period,frame=frame_name,comparison=scope,method=m,side=s,capacity=6,
                                        eligible=len(pool),parent_eligible=len(board),supported=sum(r['case_id'] in local_values[m] for r in board),**summary))
        for m in methods:
            counts=Counter()
            for r in pool:
                chosen=side(m,r)
                counts[chosen or 'abstain']+=1
                if chosen:
                    state=labels[r['case_id']]
                    counts['wins' if state==chosen else 'losses' if state in ('over','under') else state]+=1
            ordinary.append(dict(category=category,period=period,frame=frame_name,method=m,eligible=len(pool),**dict(counts)))
        order_lookup={(r['comparison'],r['method'],r['side'],r['week']):r['members'] for r in all_orders if r['category']==category and r['period']==period and r['frame']==frame_name}
        for scope in ('ranking-only','complete-policy'):
            for s in ('over','under','mixed'):
                for reference in ('website','raw-provider','contracted-residual'):
                    weeks=[9] if period=='diagnostic' else [10,11,12]
                    union=[];contributions=[];same=0;exclusive=0;changed_order=0
                    for week in weeks:
                        a=order_lookup[scope,FIT,s,week][:6];b=order_lookup[scope,reference,s,week][:6]
                        same+=len(set(a)&set(b));exclusive+=len(set(a)-set(b));changed_order+=a!=b
                        for i,chosen in set(a)|set(b):
                            r=lookup[i]
                            win=int(labels[i]==chosen)
                            union.append(dict(game=r['game'],week=week,athlete=r['athlete']))
                            contributions.append(win*(int((i,chosen) in a)-int((i,chosen) in b)))
                    requested=6*len(weeks)
                    effects.append(dict(category=category,period=period,frame=frame_name,comparison=scope,side=s,method=FIT,reference=reference,
                                        requested=requested,shared=same,exclusive=exclusive,changed_order_lists=changed_order,
                                        delta=sum(contributions)/requested,net_wins=sum(contributions),multiplicity=1,
                                        **interval(union,contributions,normalization=requested)))
    return results,ordinary,effects,all_orders


def execute(evidence,out,private):
    proposals=[json.loads(p.read_bytes()) for p in (original.RIDGE,original.CALIBRATION)]
    if tuple(digest(p) for p in (original.RIDGE,original.CALIBRATION))!=original.PROPOSAL_SHA:
        raise ValueError('Changed original protocols')
    rp,cp=proposals
    paths={
        'predictors':evidence/'audit5/advanced/strong-provider-predictors.jsonl.gz',
        'outcomes':evidence/'audit5/advanced/strong-provider-outcomes.jsonl.gz',
        'residuals':evidence/'section79/residual/residual-forecasts.ndjson.gz',
        'grades':evidence/'section78/mixtures/grade-join.ndjson.gz',
        'saved_controls':evidence/'section81/saved/saved-native-values.ndjson.gz'}
    x=original.load_archive(paths['predictors'],rp['data']['training_predictors_canonical_sha256'],True)
    y=original.load_archive(paths['outcomes'],rp['data']['separate_outcomes_canonical_sha256'],True)
    q=original.load_archive(paths['residuals'],cp['exact_inputs']['residual_forecasts_sha256'])
    g=original.load_archive(paths['grades'],cp['exact_inputs']['labels_sha256'])
    if digest(paths['saved_controls'])!='75201c3be4dffc64e543c7c167ca9982f1358eb938707181ab29cda144c1d8f6':
        raise ValueError('Saved control body differs from Section81 binding')
    original.ridge_profile(x,y,rp);original.reception_profile(q,g,cp)
    ridge,rr=fitted(evidence,RIDGE);cal,cr=fitted(evidence,CALIBRATION)
    pts,ps,pe=point_analysis(x,y,ridge)
    prs=probabilities(q,g,cal,read_lines(paths['saved_controls']))
    qs,qe=probability_analysis(prs)
    ss,ordinary,se,orders=selection_analysis(evidence,pts,prs)
    result=dict(schema='s84-authorized-fit-comparisons/1',data_and_artifact_hashes={k:digest(p) for k,p in paths.items()},
                scope='Original frozen numerical and binary statistical targets. Historical replication was development-exposed. No new fit or prospective issue.',
                uncertainty=dict(draws=DRAWS,seed=SEED,paired_blocks=['whole NFL game','whole NFL week'],
                                 ridge_primary='Raw-provider paired MAE, 95% intervals',calibration_primary='Three offer-weighted binary Brier contrasts, Bonferroni 98.333% intervals',
                                 secondary='Remaining masks, controls and selections are descriptive nominal95. Athlete-game score weighting is a sensitivity.'),
                consumption={RIDGE:rr,CALIBRATION:cr},ridge_scores=ps,ridge_effects=pe,
                probability_scores=qs,probability_effects=qe,selection=ss,ordinary=ordinary,selection_effects=se,
                orders_sha256=hashlib.sha256((json.dumps(orders,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest())
    write(private/'orders.json',orders)
    write(private/'evaluation.json',result)
    order_index={(r['category'],r['period'],r['frame'],r['comparison'],r['side'],r['week'],r['method']):r['members'] for r in orders}
    fixed_rec_orders=[r for r in orders if r['category']=='rec' and r['method']==FIT and r['comparison']=='ranking-only' and r['side'] in ('over','under')]
    if any(r['members']!=order_index[r['category'],r['period'],r['frame'],r['comparison'],r['side'],r['week'],'local-residual'] for r in fixed_rec_orders):
        raise ValueError('Positive monotone calibration changed within-side exact ordering')
    result['calibration_direction_changes']=[dict(period=period,eligible=sum(r['period']==period for r in prs),supported=sum(r['period']==period and r['supported'] for r in prs),changed_direction=sum((r['probabilities'][FIT]>.5)!=(r['probabilities'][original.LOCAL]>.5) for r in prs if r['period']==period and r['supported']),fixed_side_order_preserved=True) for period in PERIODS]
    write(out/'fit-results.json',result)
    write(out/'fit-site.json',dict(reliability=[dict(period=r['period'],mask=r['mask'],method=r['method'],weighting=r.get('weighting'),**b) for r in qs for b in r.get('reliability',[])],numerical=ps,effects=pe+qe,probability=[{k:v for k,v in r.items() if k not in ('reliability','confidence')} for r in qs],selection=ss))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('evidence','reports','private'):parser.add_argument(name,type=Path)
    args=parser.parse_args()
    result=execute(args.evidence,args.reports,args.private)
    print('Recomputed frozen-fit comparisons without fitting.',len(result['ridge_scores']),len(result['probability_scores']))
