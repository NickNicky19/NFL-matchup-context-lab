"""Reconstruct the prespecified primary historical contrasts from earlier owner sources."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
from itertools import product
import json
import math
from pathlib import Path

from .s80_qa_orders import alternative_order, native_order, point_side, primitives

C_LAWS = tuple(f'saved-c-{strength}_{kind}' for strength in ('0', '0.5', '1') for kind in ('raw', 'cal'))
CHALLENGER = 'saved-c-0_cal'
LOCAL = 's79-local-residual-v1'
CONTRACTED = 's79-local-residual-half-v1'
PREVALENCE = 'earlier-category-prevalence'
WEEKS = (9, 10, 11, 12)
STATES = ('win', 'loss', 'dnp', 'push', 'unknown', 'unconfirmed')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stream(path):
    with gzip.open(path, 'rt') as f:
        for line in f:
            yield json.loads(line)


def need(pe, message):
    if not pe:
        raise ValueError(message)


def fraction(value):
    return Fraction(str(value))


def unique(data, key):
    found = {}
    for r in data:
        k = key(r)
        need(k not in found, 'Duplicate original identity')
        found[k] = r
    return found


def saved_laws(s78, s79):
    original = unique((r for r in stream(s78/'input/section77/retained/windows/offer-index.ndjson.gz')
                       if r['edition']=='original_preslate'),lambda r:r['case_id'])
    masses = defaultdict(dict)
    for cid,method,_,over,under,push,side,_ in stream(s78/'evidence/mixtures/forecasts.ndjson.gz'):
        if method not in C_LAWS or over is None:
            continue
        p = fraction(over)
        need(cid in original and method not in masses[cid], 'C case is duplicated or foreign')
        need(0 <= p <= 1 and under is not None and 0 <= under <= 1 and abs(p + fraction(under) - 1) <= Fraction(1,10**12)
             and push in (None,0), 'Noncomplementary binary case')
        masses[cid][method] = p
    for r in stream(s79/'residual/residual-forecasts.ndjson.gz'):
        cid = r['case_id']
        o = original[cid]
        need(all(r[k] == o[k] for k in ('game','week','line','source_revision','category')), 'Earlier law binding differs')
        for method in (LOCAL,CONTRACTED,PREVALENCE):
            if method in r['laws']:
                numerator,denominator,_ = r['laws'][method]
                need(method not in masses[cid] and denominator > 0 and 0 <= numerator <= denominator, 'Duplicate or invalid earlier law')
                masses[cid][method] = Fraction(numerator,denominator)
        if LOCAL in masses[cid]:
            need(masses[cid][CONTRACTED] == Fraction(1,4)+masses[cid][LOCAL]/2, 'Frozen contraction changed')
    # S79's source-native precedence and its separately frozen residual prevalence use distinct laws.
    for candidate in stream(s79/'selection/candidate-rows.ndjson.gz'):
        if candidate['method'] == 'earlier-prevalence':
            cid = candidate['case_id']
            n,d = candidate['score']
            level = Fraction(n,d)
            p = 1 - level if candidate['side'] == 'under' else level
            need('earlier-prevalence' not in masses[cid] and math.isclose(float(p),candidate['p_over'],abs_tol=1e-12), 'Changed original precedence control')
            masses[cid]['earlier-prevalence'] = p
    return original,masses


def outcome(row,term):
    actual = row['actual']
    if actual is None:
        state = 'dnp' if row['source_state']=='statistical DNP' else 'unknown'
    else:
        state = 'over' if actual>term['line'] else 'under' if actual<term['line'] else 'push'
    need(state == row['statistical_side'], 'Incompatible outcome and frozen threshold')
    qualified = row['source_state'] == 'qualified offensive appearance' and row['offensive_appearance'] is True and state in ('over','under')
    if actual is not None and (row['source_state'] != 'qualified offensive appearance' or row['offensive_appearance'] is not True):
        return 'unconfirmed', False
    return state, qualified


def probability_metrics(data):
    n = len(data)
    if not n:
        return dict(decided=0,brier=None,log_loss=None,auc=None)
    sse = []
    logs = []
    scores = defaultdict(Counter)
    for p,over in data:
        need(type(over) is bool and 0 <= p <= 1, 'Illegal binary outcome/probability')
        sse.append((float(p)-over)**2)
        actual_mass = p if over else 1-p
        if actual_mass:
            logs.append(-math.log(float(actual_mass)))
        scores[p][over] += 1
    previous_n = pos = 0
    favourable_twice = 0
    for mass in sorted(scores):
        wins,losses = scores[mass][True],scores[mass][False]
        favourable_twice += (2*previous_n+losses)*wins
        previous_n += losses
        pos += wins
    return dict(decided=n,brier=math.fsum(sse)/n,log_loss=math.fsum(logs)/n if len(logs)==n else None,
                zero_mass=n-len(logs),auc=favourable_twice/(2*pos*previous_n) if previous_n and pos else None,
                bias=math.fsum(float(p)-over for p,over in data)/n)


def order(rows, probability, side, complete, method):
    eligible = []
    for r in rows:
        webside = point_side(r,r['issued'])
        direction = webside
        if complete and method != 'website':
            p = probability[r['case_id']]
            direction = 'over' if p>Fraction(1,2) else 'under' if p<Fraction(1,2) else None
        if direction==side:
            eligible.append((r,side))
    if method=='website':
        return native_order(eligible,'issued')
    return alternative_order(eligible,method,'complete-policy' if complete else 'ranking-only',probability)


def state_counts(ordering, outcomes):
    c=Counter()
    for i,d in ordering:
        s=outcomes[i][0]
        c[s if s in ('unknown','push','dnp','unconfirmed') else 'win' if d==s else 'loss']+=1
    return {k:c[k] for k in STATES}


def summarize_lists(frame, masses, states):
    probability = {r['case_id']:masses[r['case_id']][CHALLENGER] for r in frame}
    groups = defaultdict(list)
    for row in frame:
        groups[row['week']].append(row)
    output=[]
    for complete,side in product((False,True),('over','under')):
        ccounts,wcounts,overlap,sharedwins=Counter(),Counter(),0,0
        weeks=[]; game_sums=Counter()
        upper=lower=0
        order_log=[]
        for w in WEEKS:
            orig=order(groups[w],probability,side,complete,'website')[:6]
            alt=order(groups[w],probability,side,complete,CHALLENGER)[:6]
            c=state_counts(alt,states);b=state_counts(orig,states);ccounts.update(c);wcounts.update(b)
            overlap+=len(set(orig)&set(alt))
            sharedwins+=sum(states[i][0]==d for i,d in set(orig)&set(alt))
            upper+=sum(states[i][0] in ('unknown','unconfirmed') for i,d in set(alt)-set(orig))
            lower+=sum(states[i][0] in ('unknown','unconfirmed') for i,d in set(orig)-set(alt))
            game_of={r['case_id']:r['game'] for r in groups[w]}
            for i,d in set(alt)|set(orig):
                game_sums[game_of[i]] += int(states[i][0]==d)*(int((i,d) in alt)-int((i,d) in orig))
            weeks.append(c['win']-b['win'])
            order_log.append((w,orig,alt))
        delta=ccounts['win']-wcounts['win']
        need(delta==sum(weeks)==sum(game_sums.values()), 'Paired weekly/game totals disagree')
        # Enumerate every ordered four-week resample rather than depending on pseudorandom quantiles.
        distribution=sorted(sum(draw)/24 for draw in product(weeks,repeat=len(weeks)))
        output.append(dict(scope='complete-policy' if complete else 'ranking-only',side=side,requested=24,
            challenger=dict(ccounts),website=dict(wcounts),difference=delta,delta_per_requested_slot=delta/24,
            challenger_unfilled=24-sum(ccounts.values()),website_unfilled=24-sum(wcounts.values()),
            common_selections=overlap,shared_wins=sharedwins,unresolved_win_count_bounds=[delta-lower,delta+upper],
            weeks=list(WEEKS),distinct_games=len(game_sums),week_win_differences=weeks,
            exact_week_bootstrap_support=[distribution[0],distribution[-1]],
            membership_sha256=sha(json.dumps(order_log,sort_keys=True,separators=(',',':')).encode())))
    return output


def authenticate_c(native_file,terms,masses):
    if sha(native_file.read_bytes())!='bd595dcec4d68284dee91725e08b92c877f0cecc0d9e3109c7af3c589d11bc52':
        raise ValueError('Unrecognized C v1 owner body')
    keys=('source_revision','week','event','player','category','book','line','period')
    offers=unique([r for r in terms.values() if r['week'] in WEEKS],lambda r: tuple(r[k] for k in keys))
    joined,identities,counts,screen=set(),set(),Counter(),Counter()
    aliases={'JAC':'JAX','WSH':'WAS','LAR':'LA'}
    for c in json.loads(native_file.read_bytes()):
        screen['without_second_feature_clock']+=int('last_feature_week' not in c)
        need(c.get('last_feature_week',c['feature_week'])<c['week'] and c['feature_week']<c['week'],'Later C input reached earlier term')
        origin=c['origin'].split('/')
        need(origin[1]=='COMMON' and origin[3]=='ORIGINAL_INPUT','Incorrect H1 horizon')
        key=(origin[2],c['week'],c['g'],c['p'],c['k'],c['book'],c['line'],c['period'])
        need(key not in identities,'Duplicate original H1 forecast')
        identities.add(key)
        if key not in offers:
            screen['no_exact_source_key']+=1
            continue
        r=offers[key]
        screen['without_native_gsis']+=int(not c.get('gsis'))
        if (not r['gsis'] or (c.get('gsis') and r['gsis']!=c['gsis']) or r['role']!=c['pos'] or
            (aliases.get(c['team'],c['team']),aliases.get(c['opp'],c['opp']))!=(r['team'],r['opponent'])):
            screen['unqualified_identity']+=1
            continue
        cid=r['case_id']
        joined.add(cid)
        for name,vec in c['probs'].items():
            if vec is None or name=='neutral':
                continue
            # C class order is explicitly UNDER, PUSH, OVER on these v1 laws.
            under,push,over=map(fraction,vec)
            need(push==0 and abs(under+over-1)<=fraction(1e-12),'H1 native probability mass error')
            m='saved-c-'+name
            if m in C_LAWS:
                need(over==masses[cid][m],'Immutable v1 law disagrees with earlier retained forecast')
            else:
                masses[cid][m]=over
            counts[name]+=1
    for cid,rec in masses.items():
        if cid not in joined:
            for law in C_LAWS:
                rec.pop(law,None)
    return dict(source_rows=len(identities),joined=len(joined),screened=dict(screen),class_triples_checked=dict(counts))


def fit_designs(audit5, forecasts, grades):
    identity=('season','week','event','player_id','category')
    k=lambda r:tuple(r[j] for j in identity)
    xs=unique(stream(audit5/'strong-provider-predictors.jsonl.gz'),k)
    finals=unique(stream(audit5/'strong-provider-outcomes.jsonl.gz'),k)
    need(xs.keys()==finals.keys() and len(xs)==8664,'Changed point-model input population')
    group=lambda w:'train' if w<=8 else 'diagnostic' if w==9 else 'replication'
    counted=Counter(); values=[[],[]]
    for i,r in xs.items():
        if r['category']!='rec_yd' or any(r[f] is None for f in ('equal_game','tactical')):
            continue
        need(isinstance(r['history_end_week'],int) and r['history_end_week']<r['week'],'Same-week ridge input')
        if finals[i]['actual'] is None:
            continue
        phase=group(r['week']);counted[phase]+=1
        if phase=='train':
            for arr,feature in zip(values,('tactical','equal_game')):
                arr.append((r[feature]-r['none'])**2)
    rms=[max(1,math.sqrt(math.fsum(v)/len(v))) for v in values]
    sizes=defaultdict(Counter)
    for r in stream(forecasts):
        g=grades[r['case_id']]
        if (r['category']=='rec' and LOCAL in r['laws'] and g['source_state']=='qualified offensive appearance'
            and g['offensive_appearance'] is True and g['statistical_side'] in ('over','under')):
            sizes[group(r['week'])][r['person'],r['game']]+=1
    return dict(ridge_matched=dict(counted),training_scale_sha256=sha(json.dumps([v.hex() for v in rms]).encode()),
        reception={stage:dict(decisions=sum(v.values()),athlete_game_weight=sum(Fraction(n,n) for n in v.values()).numerator,
                unique_game_count=len({game for _,game in v})) for stage,v in sizes.items()},fits_called=0)


def compute(s78,s79,h1,audit5):
    original,laws=saved_laws(s78,s79)
    c_source=authenticate_c(h1,original,laws)
    grades=unique(stream(s78/'evidence/mixtures/grade-join.ndjson.gz'),lambda r:r['case_id'])
    need(set(grades)==set(original),'Forecast/actual identity population differs')
    states={cid:outcome(grades[cid],term) for cid,term in original.items()}
    result={}
    for mask,strict in [('strict',True),('broad',False)]:
        byweek,_,original_lists=primitives(s78,s79,strict)
        all_rows=[r for w in WEEKS for r in byweek[w]]
        common=[r for r in all_rows if r['literal'] is not None and r['issued'] is not None and
                all(m in laws[r['case_id']] for m in (*C_LAWS,LOCAL,CONTRACTED,PREVALENCE))]
        complete=Counter(states[r['case_id']][0] for r in common)
        good=[r for r in common if states[r['case_id']][1]]
        scores={m:probability_metrics([(laws[r['case_id']][m],states[r['case_id']][0]=='over') for r in good])
                for m in (*C_LAWS,LOCAL,CONTRACTED,PREVALENCE,'earlier-prevalence')}
        direct=[r for r in good if 'saved-c-direct' in laws[r['case_id']]]
        direct_metrics={m:probability_metrics([(laws[r['case_id']][m],states[r['case_id']][0]=='over') for r in direct])
                        for m in ('saved-c-direct',CONTRACTED)}
        delta=scores[CHALLENGER]['brier']-scores[CONTRACTED]['brier'] if good else None
        result[mask]=dict(source_structural=len(all_rows),joint_available=len(common),decided_positive_use=len(good),
            protected_original_top12=original_lists,distinct_graded_games=len({r['game'] for r in good}),
            distinct_graded_athletes=len({r['athlete'] for r in good}),common_states=dict(complete),
            scores=scores,direct_reception=direct_metrics,delta_brier=delta,order_checks=summarize_lists(common,laws,states))
    return dict(schema='s81-independent-saved-reference/1',all_original_grade_joins=len(grades),frames=result,
                native_c_validation=c_source,pre_fit_masks=fit_designs(audit5,s79/'residual/residual-forecasts.ndjson.gz',grades),
                scope='Independent reconstruction using a previously separate native comparator. C H1 v1 is a retained scenario; private v2, future performance, medical causes and venue settlement are outside these checks.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('s78','s79','h1','audit5','output'):
        p.add_argument(arg,type=Path)
    args=p.parse_args()
    args.output.write_text(json.dumps(compute(args.s78,args.s79,args.h1,args.audit5),sort_keys=True,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':
    main()
