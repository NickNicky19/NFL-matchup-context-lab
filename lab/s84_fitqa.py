"""Independent certificates for two already consumed fits, without invoking a solver."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RIDGE_ID = 'receiving-yardage-residual-ridge-proposal-v1'
CAL_ID = 'proposed-reception-provider-error-calibration-v1'
LOCAL = 's79-local-residual-v1'
BINDINGS = {
    RIDGE_ID: ('ridge', '7f9fdc27030a941216230d619a683204fde47cf811668ae6d22947a96627b9e5',
               '0f87c4d35016b9e47ee1b6d3301a45bef49d3edd7fa57ca9287592ac527c3013', 9846),
    CAL_ID: ('calibration', '1e369e1cd3bc3cd163cefcc7b6fd5fd382f08256bb109f13e6752e3b5b166659',
             '67c561718a45247506b3587eee1936796695d03f67877e51ae8914d40ba47dea', 10624),
}



def sha(body):
    return hashlib.sha256(body).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    return [json.loads(line) for line in gzip.decompress(path.read_bytes()).splitlines()]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decimal(value):
    return Decimal.from_float(value) if type(value) is float else Decimal(value)


def ridge_certificate(training, solution):
    """Check the gradient and Hessian at supplied coefficients; never solve."""
    with localcontext() as context:
        context.prec = 50
        n = Decimal(len(training))
        scale = [max(Decimal(1), (sum(decimal(r[j]) ** 2 for r in training) / n).sqrt()) for j in (0, 1)]
        supplied_scale = list(map(decimal, solution['rms']))
        require(max(abs(a-b) for a,b in zip(scale, supplied_scale, strict=True)) < Decimal('1e-12'),
                'Training-only RMS mismatch')
        c = list(map(decimal, solution['coefficients']))
        gradient = [Decimal(0), Decimal(0)]
        hessian = [[Decimal(0), Decimal(0)], [Decimal(0), Decimal(0)]]
        for first, second, target in training:
            x = [decimal(first) / scale[0], decimal(second) / scale[1]]
            error = sum(a*b for a,b in zip(x,c,strict=True)) - decimal(target)
            for j in (0,1):
                gradient[j] += 2*x[j]*error/n
                for k in (0,1):
                    hessian[j][k] += 2*x[j]*x[k]/n
        for j in (0,1):
            gradient[j] += 2*c[j]
            hessian[j][j] += 2
        require(hessian[0][0] > 0 and hessian[0][0]*hessian[1][1] > hessian[0][1]**2,
                'Ridge objective is not strictly convex')
        error = float(max(map(abs,gradient)))
        require(error < 1e-9, 'Supplied ridge coefficients fail stationarity')
        return dict(training_rows=len(training), max_absolute_gradient=error,
                    strict_convexity=True, training_only_rms_verified=True)


def calibration_certificate(training, solution):
    """Check unique minimizer conditions at the supplied bounded solution."""
    with localcontext() as context:
        context.prec = 50
        sizes = Counter(group for q,y,group in training)
        a = decimal(solution['intercept'])
        b = decimal(solution['slope'])
        require(0 <= b <= 1, 'Calibration slope outside pinned domain')
        gradient = [Decimal('.1')*a, Decimal('.1')*(b-Decimal('.5'))]
        hessian = [[Decimal('.1'),Decimal(0)],[Decimal(0),Decimal('.1')]]
        loss = Decimal('.05')*(a*a+(b-Decimal('.5'))**2)
        for q,y,group in training:
            x = (Decimal(q.numerator)/Decimal(q.denominator-q.numerator)).ln()
            z = a+b*x
            p = 1/(1+(-z).exp())
            weight = Decimal(1)/Decimal(len(sizes)*sizes[group])
            loss -= weight*((p.ln() if y else (1-p).ln()))
            gradient[0] += weight*(p-y)
            gradient[1] += weight*(p-y)*x
            curvature = weight*p*(1-p)
            for j,v in enumerate((Decimal(1),x)):
                for k,u in enumerate((Decimal(1),x)):
                    hessian[j][k] += curvature*u*v
        require(hessian[0][0] > 0 and hessian[0][0]*hessian[1][1] > hessian[0][1]**2,
                'Calibration objective is not strictly convex')
        slope_error = abs(gradient[1]) if 0 < b < 1 else max(Decimal(0), -gradient[1] if b == 0 else gradient[1])
        error = float(max(abs(gradient[0]), slope_error))
        require(error < 1e-8, 'Supplied calibration parameters fail KKT')
        require(solution['athlete_game_weight_units'] == len(sizes), 'Training weight denominator changed')
        return dict(training_rows=len(training), athlete_game_weight_units=len(sizes),
                    projected_gradient_error=error, penalized_training_objective=float(loss),
                    strict_convexity=True, slope_zero=b==0, slope_positive=b>0,
                    equal_athlete_game_training_weights=True)


def certify_store(folder, model, proposal_sha):
    short, pinned_protocol, pinned_receipt, length = BINDINGS[model]
    require(proposal_sha == pinned_protocol, 'Pinned proposal changed')
    evidence = folder.parents[2]
    original = (evidence/'section84/authority'/(short+'.json')).read_bytes()
    private = json.loads(original)
    require(len(original) == length and sha(original) == pinned_receipt and private['proposal_id'] == model and
            private['proposal_sha256'] == pinned_protocol and private['decision'] == 'cleared_one_fit' and
            private['equivalent_saved_artifact'] is None, 'Private clearance mismatch')
    receipt = read(folder/'fit-receipt.json')
    consumed = read(folder/'consumed.json')
    require(receipt['model_id'] == model and receipt['proposal_sha256'] == proposal_sha and receipt['charged_fits'] == 1 and receipt['c_receipt_sha256'] == pinned_receipt,
            'Wrong canonical fit identity or consumption')
    require(all(consumed[k] == receipt[k] for k in consumed), 'Consumption record differs from completed receipt')
    for name,digest in receipt['files'].items():
        require(sha((folder/name).read_bytes()) == digest, 'Changed fitted output')
    require(receipt['cpu_seconds'] <= 60 and receipt['process_peak_rss_KiB'] <= 256*1024 and
            receipt['threads'] == 1 and receipt['network_used'] is False, 'Fit exceeded resource contract')
    if model == CAL_ID:
        require(receipt['wall_seconds'] <= 120, 'Calibration exceeded wall limit')
    require(sum(p.stat().st_size for p in folder.iterdir() if p.is_file()) <= 32*1024**2,
            'Output exceeds disk contract')
    return receipt, read(folder/'solution.json'), rows(folder/'predictions.ndjson.gz')


def verify_ridge(evidence):
    prop_bytes = (ROOT/'reports/audit5/advanced-fit-request.json').read_bytes()
    prop = json.loads(prop_bytes)
    features = rows(evidence/'audit5/advanced/strong-provider-predictors.jsonl.gz')
    labels = rows(evidence/'audit5/advanced/strong-provider-outcomes.jsonl.gz')
    require(sha(gzip.decompress((evidence/'audit5/advanced/strong-provider-predictors.jsonl.gz').read_bytes())) == prop['data']['training_predictors_canonical_sha256'], 'Ridge predictor source changed')
    require(sha(gzip.decompress((evidence/'audit5/advanced/strong-provider-outcomes.jsonl.gz').read_bytes())) == prop['data']['separate_outcomes_canonical_sha256'], 'Ridge labels changed')
    key = lambda r:tuple(r[k] for k in ('season','week','event','player_id','category'))
    grades = {key(r):r for r in labels}
    rec = [r for r in features if r['category']=='rec_yd']
    require(len(grades) == len(labels) == len(features) == 8664, 'Ridge source population changed')
    require(all(r['season']==2026 and r['week'] in range(6,13) for r in rec), 'Ridge source chronology changed')
    supported = [r for r in rec if r['tactical'] is not None and r['equal_game'] is not None]
    require(all(r['history_end_week'] < r['week'] for r in supported), 'Future ridge feature')
    training = [(r['tactical']-r['none'],r['equal_game']-r['none'],grades[key(r)]['actual']-r['none']) for r in supported if r['week']<=8 and grades[key(r)]['grade']=='numeric']
    require(len(training)==413, 'Ridge training population differs')
    folder = evidence/'section81/fits'/RIDGE_ID
    receipt, solution, output = certify_store(folder,RIDGE_ID,sha(prop_bytes))
    certificate = ridge_certificate(training,solution)
    by_id={tuple(r['identity']):r for r in output}
    require(len(by_id)==len(output)==len(rec), 'Ridge output identity changed')
    max_error = 0
    fallbacks = 0
    for r in rec:
        expected = r['none']
        supported = r['tactical'] is not None and r['equal_game'] is not None
        if supported:
            with localcontext() as context:
                context.prec=50
                expected = float(decimal(expected)+sum(decimal(c)*(decimal(r[f])-decimal(r['none']))/decimal(s)
                             for c,s,f in zip(solution['coefficients'],solution['rms'],('tactical','equal_game'),strict=True)))
        else:
            fallbacks += 1
        actual=by_id[key(r)]
        require(actual['fallback'] is (not supported) and actual['grade']==grades[key(r)]['grade'] and
                actual['actual']==grades[key(r)]['actual'] and actual['raw']==r['none'] and
                (actual['game'],actual['team'],actual['opponent'],actual['role'])==(r['game'],r['team'],r['opponent'],r['position']), 'Ridge identity, outcome or fallback changed')
        error=abs(expected-actual['full_precision_point'])
        max_error=max(max_error,error)
        require(actual['display_point']==round(actual['full_precision_point'],2), 'Ridge display precision altered')
    require(max_error<1e-10,'Ridge prediction formula mismatch')
    certificate.update(outputs_checked=len(output),fallbacks_checked=fallbacks,max_prediction_error=max_error,
                       receipt_sha256=sha((folder/'fit-receipt.json').read_bytes()),new_fit_calls=0)
    return certificate


def verify_calibration(evidence):
    prop_bytes=(ROOT/'reports/section79/fit-request.json').read_bytes()
    prop=json.loads(prop_bytes)
    forecast_file=evidence/'section79/residual/residual-forecasts.ndjson.gz'
    label_file=evidence/'section78/mixtures/grade-join.ndjson.gz'
    require(sha(forecast_file.read_bytes())==prop['exact_inputs']['residual_forecasts_sha256'] and
            sha(label_file.read_bytes())==prop['exact_inputs']['labels_sha256'],'Calibration input changed')
    records=rows(forecast_file)
    labels=rows(label_file)
    grades={r['case_id']:r for r in labels}
    require(len(grades)==len(records)==len(labels)==7653,'Calibration source population changed')
    rec=[r for r in records if r['category']=='rec']
    training=[(Fraction(*r['laws'][LOCAL][:2]),int(grades[r['case_id']]['statistical_side']=='over'),(r['person'],r['game']))
              for r in rec if r['week']<=8 and LOCAL in r['laws'] and grades[r['case_id']]['source_state']=='qualified offensive appearance' and grades[r['case_id']]['statistical_side'] in ('over','under')]
    require(len(training)==708,'Calibration training population differs')
    require(all(r['season']==2026 and 5<=r['week']<=12 for r in rec),'Calibration source chronology changed')
    folder=evidence/'section81/fits'/CAL_ID
    receipt,solution,output=certify_store(folder,CAL_ID,sha(prop_bytes))
    certificate=calibration_certificate(training,solution)
    index={r['case_id']:r for r in output}
    require(len(index)==len(output)==len(rec),'Calibration output identity changed')
    monotonic=defaultdict(list)
    max_error=0
    missing=0
    for r in rec:
        actual=index[r['case_id']]
        q=Fraction(*r['laws'][LOCAL][:2]) if LOCAL in r['laws'] else None
        require(actual['source_revision']==r['source_revision'] and actual['athlete']==r['person'] and
                actual['week']==r['week'] and actual['game']==r['game'] and actual['line']==r['line'] and
                actual['statistical_side']==grades[r['case_id']]['statistical_side'] and
                actual['source_state']==grades[r['case_id']]['source_state'],'Calibration output provenance changed')
        if q is None:
            missing+=1
            require(actual['probability_over'] is None and actual['probability_under'] is None and actual['model_input'] is None,'Missing probability fabricated')
            continue
        with localcontext() as context:
            context.prec=50
            x=(Decimal(q.numerator)/Decimal(q.denominator-q.numerator)).ln()
            expected=float(1/(1+(-decimal(solution['intercept'])-decimal(solution['slope'])*x).exp()))
        require(actual['model_input']==[q.numerator,q.denominator] and 0<actual['probability_over']<1,
                'Calibration input or probability bounds changed')
        require(actual['probability_over']+actual['probability_under']==1,'Incoherent complementary sides')
        max_error=max(max_error,abs(expected-actual['probability_over']))
        law=(r['season'],r['week'],r['game'],r['person'],r['role'],r['source_revision'],tuple(r['laws']['saved-raw'][2]))
        monotonic[law].append((Fraction(str(r['line'])),actual['probability_over']))
    groups=0
    for entries in monotonic.values():
        ordered=sorted(entries)
        groups+=len({line for line,_ in ordered})>1
        require(all(p>=q for (_,p),(_,q) in zip(ordered,ordered[1:])),'Over probabilities increase with threshold')
    require(max_error<1e-12,'Calibration prediction formula mismatch')
    certificate.update(outputs_checked=len(output),missing_inputs_preserved=missing,
                       multiple_threshold_law_groups=groups,max_prediction_error=max_error,
                       receipt_sha256=sha((folder/'fit-receipt.json').read_bytes()),new_fit_calls=0)
    return certificate


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    report=dict(schema='s84-independent-fixed-solution-certificates/1',
                scope='Independent high-precision gradient, strict convexity, input, output, identity, cutoff and probability checks at supplied canonical solutions. No solve, fit, search or model update.',
                ridge=verify_ridge(args.evidence),calibration=verify_calibration(args.evidence))
    args.output.write_text(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':
    main()
