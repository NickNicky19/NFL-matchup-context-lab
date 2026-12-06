"""Owner-offline, single-use execution for the two original registrations after C clearance."""
import argparse
from collections import Counter
from decimal import Decimal as D, localcontext
from fractions import Fraction
import gzip
import json
import math
import os
from pathlib import Path
import resource
import signal
import sys
from time import process_time, monotonic
from datetime import datetime, timezone

from . import s81_fits as frozen

CURRENT_AUTHORITY = frozen.ROOT/'reports/section84/fit-authority.json'
AUTHORITY = CURRENT_AUTHORITY if CURRENT_AUTHORITY.is_file() else frozen.ROOT/'reports/section81/fit-authority.json'
MODELS = {'ridge': frozen.RIDGE, 'calibration': frozen.CALIBRATION}
MAX_OUTPUT = 32*1024**2


def canonical(data):
    return (json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def require_clearance(gate, receipt, proposal_sha):
    if not gate.get('owner_authorized') or gate['proposal_sha256'] != proposal_sha:
        raise ValueError('Different owner authorization or proposal')
    if gate.get('equivalent_saved_artifact'):
        raise ValueError('Reuse and verify the existing equivalent instead of fitting')
    binding=gate.get('c_clearance')
    if not binding:
        raise ValueError('C-owned private nonduplication disposition pending')
    if binding.get('decision')!='cleared_one_fit' or binding.get('proposal_sha256')!=proposal_sha:
        raise ValueError('C disposition does not clear this precise fit')
    # The accepted receipt SHA is integrated by the release writer after authenticating
    # the actual recipient's reply. A locally created status or command-line override
    # has no standing. The fitter never requests credentials or a network connection.
    if not receipt or frozen.digest(receipt)!=binding.get('receipt_sha256'):
        raise ValueError('Missing authenticated C disposition bytes')


def ridge_solution(rows):
    n=len(rows)
    sx=[max(1.,math.sqrt(math.fsum(r[i]*r[i] for r in rows)/n)) for i in (0,1)]
    z=[(u/sx[0],v/sx[1],target) for u,v,target in rows]
    aa=math.fsum(a*a for a,b,y in z)/n
    bb=math.fsum(b*b for a,b,y in z)/n
    ab=math.fsum(a*b for a,b,y in z)/n
    if not aa*bb-ab*ab > 1e-12*aa*bb:
        raise ValueError('Rank-deficient two-feature training design')
    ay=math.fsum(a*y for a,b,y in z)/n
    by=math.fsum(b*y for a,b,y in z)/n
    det=(aa+1)*(bb+1)-ab*ab
    c=[((bb+1)*ay-ab*by)/det,((aa+1)*by-ab*ay)/det]
    # An independent high-precision stationarity certificate on frozen coefficients
    # uses raw rows. Strict convexity guarantees uniqueness, without a second fit.
    with localcontext() as ctx:
        ctx.prec=42
        ds=list(map(D.from_float,sx)); dc=list(map(D.from_float,c))
        gradients=[D(0),D(0)]
        for u,v,y in rows:
            a,b=D.from_float(float(u))/ds[0],D.from_float(float(v))/ds[1]
            err=a*dc[0]+b*dc[1]-D.from_float(float(y))
            gradients[0]+=a*err
            gradients[1]+=b*err
        certificate=max(abs(float(g/n+d)) for g,d in zip(gradients,dc))
    if not math.isfinite(certificate) or certificate>1e-9:
        raise ValueError('Ridge normal-equation stationarity failed')
    return dict(coefficients=c,rms=sx,gradient_certificate=certificate)


def sigmoid(logit):
    e=math.exp(-abs(logit))
    return 1/(1+e) if logit>=0 else e/(1+e)


def calibration_solution(observations):
    """One convex solve using safeguarded projected Newton; independent decimal KKT check."""
    group_count=Counter(group for _,_,group in observations)
    groups=len(group_count)
    data=[(math.log(q.numerator) - math.log(q.denominator-q.numerator),y,
           1/(groups*group_count[group])) for q,y,group in observations]
    def evaluate(a,b):
        loss=.05*(a*a+(b-.5)**2)
        da,db=.1*a,.1*(b-.5)
        haa,hab,hbb=.1,0.,.1
        for x,y,w in data:
            z=a+b*x
            p=sigmoid(z)
            loss+=w*(max(z,0)-y*z+math.log1p(math.exp(-abs(z))))
            err=w*(p-y)
            curv=w*p*(1-p)
            da+=err; db+=err*x
            haa+=curv; hab+=curv*x; hbb+=curv*x*x
        return loss,da,db,haa,hab,hbb
    a,b=0.,.5
    for iteration in range(80):
        loss,ga,gb,aa,ab,bb=evaluate(a,b)
        free=0<b<1 or (b==0 and gb<0) or (b==1 and gb>0)
        if max(abs(ga),abs(gb) if free else 0)<2e-10:
            break
        if free:
            det=aa*bb-ab*ab
            db=max(-b,min(1-b,(-aa*gb+ab*ga)/det))
        else:
            db=0.
        da=-(ga+ab*db)/aa
        slope=ga*da+gb*db
        step=1.
        while step>1e-12:
            a1,b1=a+step*da,min(1.,max(0.,b+step*db))
            if evaluate(a1,b1)[0] <= loss+1e-4*step*slope+1e-15:
                break
            step/=2
        else:
            raise ValueError('Calibration line search failed')
        a,b=a1,b1
    else:
        raise ValueError('Constrained calibration did not converge')
    with localcontext() as ctx:
        ctx.prec=42
        ad,bd=D.from_float(a),D.from_float(b)
        da,db=D('.1')*ad,D('.1')*(bd-D('.5'))
        for q,y,group in observations:
            x=(D(q.numerator)/D(q.denominator-q.numerator)).ln()
            prob=1/(1+(-ad-bd*x).exp())
            err=(prob-y)/(groups*group_count[group])
            da+=err
            db+=err*x
        cert=max(abs(da),abs(db) if 0<b<1 else max(D(0),-db if b==0 else db))
    if not math.isfinite(float(cert)) or cert>D('1e-8'):
        raise ValueError('Independent convex KKT check failed')
    return dict(intercept=a,slope=b,athlete_game_weight_units=groups,iterations=iteration+1,
                projected_gradient_certificate=float(cert))


def run_ridge(features,labels):
    key=('season','week','event','player_id','category')
    label_index=frozen.unique(labels,key)
    rec=[r for r in features if r['category']=='rec_yd']
    train=[]
    for r in rec:
        grade=label_index[tuple(r[k] for k in key)]
        if r['week']<=8 and r['equal_game'] is not None and r['tactical'] is not None and grade['grade']=='numeric':
            train.append((r['tactical']-r['none'],r['equal_game']-r['none'],grade['actual']-r['none']))
    if len(train)!=413:
        raise ValueError('Wrong ridge training count')
    solution=ridge_solution(train)
    output=[]
    for r in rec:
        raw=r['none']
        supported=r['tactical'] is not None and r['equal_game'] is not None
        y=raw
        if supported:
            y+=math.fsum(c*(r[k]-raw)/s for c,s,k in zip(solution['coefficients'],solution['rms'],('tactical','equal_game')))
        if not math.isfinite(y):
            raise ValueError('Nonfinite receiving-yard prediction')
        identity=[r[k] for k in key]
        output.append(dict(identity=identity,full_precision_point=y,display_point=round(y,2),raw=raw,
            fallback=not supported,game=r['game'],team=r['team'],opponent=r['opponent'],role=r['position'],
            grade=label_index[tuple(identity)]['grade'],actual=label_index[tuple(identity)]['actual']))
    return solution,output


def run_calibration(records,labels):
    grade={r['case_id']:r for r in labels}
    rec=[r for r in records if r['category']=='rec']
    train=[]
    for r in rec:
        g=grade[r['case_id']]
        if r['week']<=8 and frozen.LOCAL in r['laws'] and g['source_state']=='qualified offensive appearance' and g['statistical_side'] in ('over','under'):
            train.append((Fraction(*r['laws'][frozen.LOCAL][:2]),int(g['statistical_side']=='over'),(r['person'],r['game'])))
    if len(train)!=708:
        raise ValueError('Wrong calibration training count')
    solution=calibration_solution(train)
    output=[]
    for r in rec:
        point=r['laws'].get(frozen.LOCAL)
        q=Fraction(*point[:2]) if point else None
        p=sigmoid(solution['intercept']+solution['slope']*(math.log(q.numerator)-math.log(q.denominator-q.numerator))) if q is not None else None
        output.append(dict(case_id=r['case_id'],source_revision=r['source_revision'],athlete=r['person'],
            week=r['week'],game=r['game'],line=r['line'],model_input=[q.numerator,q.denominator] if q is not None else None,
            probability_over=p,probability_under=1-p if p is not None else None,
            statistical_side=grade[r['case_id']]['statistical_side'],source_state=grade[r['case_id']]['source_state']))
    return solution,output


def apply_limits(model,evidence):
    def deny(event,args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn'):
            raise RuntimeError('Offline fit cannot use network or child processes')
    sys.addaudithook(deny)
    resource.setrlimit(resource.RLIMIT_CPU,(60,60))
    resource.setrlimit(resource.RLIMIT_AS,(256*1024**2,256*1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_OUTPUT,MAX_OUTPUT))
    if model=='calibration':
        signal.alarm(120)
    if len(os.sched_getaffinity(0))>1:
        os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
    if evidence.resolve().is_relative_to(frozen.ROOT) or len(os.listdir('/proc/self/task'))!=1:
        raise RuntimeError('Single-threaded private fit required')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',choices=MODELS)
    parser.add_argument('evidence',type=Path,help='Canonical owner evidence root, including prior source editions')
    parser.add_argument('--c-receipt',type=Path,help='Exact C bytes reviewed by the integration writer')
    args=parser.parse_args()
    proposal_path=MODELS[args.model]
    sha=frozen.digest(proposal_path.read_bytes())
    if sha!=frozen.PROPOSAL_SHA[0 if args.model=='ridge' else 1]:
        raise ValueError('Original fit proposal changed')
    prop=json.loads(proposal_path.read_bytes())
    model_id=prop['id']
    gate=json.loads(AUTHORITY.read_bytes())['fits'][model_id]
    require_clearance(gate,args.c_receipt.read_bytes() if args.c_receipt else None,sha)
    apply_limits(args.model,args.evidence)
    root=args.evidence
    out=root/'section81/fits'/model_id
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    receipt=out/'fit-receipt.json'
    if receipt.exists():
        current=json.loads(receipt.read_bytes())
        if current.get('proposal_sha256')!=sha or current.get('model_id')!=model_id or current.get('c_receipt_sha256')!=gate['c_clearance']['receipt_sha256'] or any(
            frozen.digest((out/k).read_bytes())!=current['files'][k] for k in ('solution.json','predictions.ndjson.gz')):
            raise ValueError('Existing canonical artifact failed readback')
        print('Verified existing canonical fit; no new fit charged.')
        return
    if args.model=='ridge':
        specs=prop['data']
        folder=root/'audit5/advanced'
        x=frozen.load_archive(folder/'strong-provider-predictors.jsonl.gz',specs['training_predictors_canonical_sha256'],True)
        y=frozen.load_archive(folder/'strong-provider-outcomes.jsonl.gz',specs['separate_outcomes_canonical_sha256'],True)
        frozen.ridge_profile(x,y,prop)
        fn=run_ridge
    else:
        specs=prop['exact_inputs']
        x=frozen.load_archive(root/'section79/residual/residual-forecasts.ndjson.gz',specs['residual_forecasts_sha256'])
        y=frozen.load_archive(root/'section78/mixtures/grade-join.ndjson.gz',specs['labels_sha256'])
        frozen.reception_profile(x,y,prop)
        fn=run_calibration
    t0,c0=monotonic(),process_time()
    start={'started_utc':datetime.now(timezone.utc).isoformat(),'model_id':model_id,'proposal_sha256':sha,
           'c_receipt_sha256':gate['c_clearance']['receipt_sha256'],'charged_fits':1}
    # Exclusive creation before entering the solver. An interrupted fit retains its consumed budget.
    with (out/'consumed.json').open('xb') as f:
        f.write(canonical(start));f.flush();os.fsync(f.fileno())
    solution,rows=fn(x,y)
    targets={'solution.json':canonical(solution),
             'predictions.ndjson.gz':gzip.compress(b''.join(canonical(r) for r in rows),mtime=0)}
    if sum(map(len,targets.values()))+65536>MAX_OUTPUT:
        raise ValueError('Fit output cap exceeded')
    for name,body in targets.items():
        with (out/name).open('xb') as f:
            f.write(body)
    result=dict(start,completed_utc=datetime.now(timezone.utc).isoformat(),
        cpu_seconds=process_time()-c0,wall_seconds=monotonic()-t0,
        process_peak_rss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        threads=1,network_used=False,files={k:frozen.digest(v) for k,v in targets.items()})
    with receipt.open('xb') as f:
        f.write(canonical(result))
    print('Canonical owner-private fit and receipt persisted.')


if __name__=='__main__':
    main()
