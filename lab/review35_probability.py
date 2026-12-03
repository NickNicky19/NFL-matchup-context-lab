"""Independently replay the Session C reviewed H1 export with explicit native class labels."""
from collections import Counter, defaultdict
import gzip
import json
from statistics import mean

from .environment_io import sha
from .evaluate import HALF_SUM_ACTION, TERNARY_ACTION, c_action_law, probability_scores
from .probability_audit import CAPTURE, native, unpack, verify_scope
from .probability_audit_selectors import bind_outcomes, prepare_cases, verify_frozen_lists
from .probability_audit_scores import close, score_panel, verify_panel


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(cache, name):
    raw=(cache/name).read_bytes()
    return json.loads(gzip.decompress(raw) if name.endswith('.gz') else raw)


def index(rows, key):
    result={}
    for r in rows:
        identity=key(r)
        if identity in result:
            raise ValueError('Duplicate reviewed identity' if result[identity]==r else 'Conflicting reviewed identity')
        result[identity]=r
    return result


def bins(cases, method, side):
    buckets=[[] for _ in range(10)]
    for case in cases:
        law=c_action_law(case['probs'].get(method))
        if law is None:
            continue
        p=getattr(law,side)
        bucket=min(9,int(p*10))
        truth=None if case['y'] is None else int(case['verdict']==side.upper())
        buckets[bucket].append((p,truth,case['verdict'],case['g']))
    out=[]
    for group in buckets:
        known=[r for r in group if r[1] is not None]
        out.append(dict(total=len(group),decided=len(known),unknown=sum(r[2]=='UNKNOWN' for r in group),
                        void=sum(r[2]=='DNP' for r in group),games=len({r[3] for r in group}),
                        mean_p=mean(r[0] for r in known) if known else None,
                        observed=mean(r[1] for r in known) if known else None,
                        all_available_mean_p=mean(r[0] for r in group) if group else None))
    return out


def compare_bins(observed, saved, *, selected=False):
    require(len(saved)==10,'Missing source reliability bins')
    for i,(current, ref) in enumerate(zip(observed,saved)):
        if selected:
            close(ref['lower'],i/10)
            close(ref['upper'],(i+1)/10)
        for k in current:
            if selected and k=='all_available_mean_p':
                continue
            name='distinct_games' if selected and k=='games' else k
            close(current[k],ref[name])


def show_bin(item):
    return dict(available=item['total'],graded=item['decided'],unknown=item['unknown'],
                statistical_dnp=item['void'],distinct_games=item['games'],mean_on_graded=item['mean_p'],
                observed_hit_rate=item['observed'],mean_on_available=item['all_available_mean_p'])


def analyze(cache, previous):
    hand=read(cache,'LAB_HANDOFF.json')
    require(hand['historical_revision']=='ca000fdbb69e9bc2b8480c396b0c92b7d5030848','Wrong historical review version')
    source_records={**hand['reviewed_public_result_bodies'], 'H1-scores.json.gz':hand['H1']['source_scores'],
                    hand['H1']['panels_file']:hand['H1']}
    for filename,record in source_records.items():
        body=(cache/filename).read_bytes()
        require(len(body)==record['bytes'] and sha(body)==record['sha256'], 'C manifest body mismatch: '+filename)
    registered={r['id'] for r in previous.json('CANDIDATES.json')['candidate_roster']}
    # Smoothed-only diagnostic products are supplied separately from C's registered admission candidates.
    # Previous cases and matched B/Website controls keep their own immutable refs.
    verify_scope(previous)
    for filename in [*hand['reviewed_public_result_bodies'], 'H1-scores.json.gz']:
        if filename in previous.records:
            require((cache/filename).read_bytes()==previous.read(filename),'Revision changed the original comparison: '+filename)
    cases=read(cache,CAPTURE)
    reference=unpack(previous,'H1_WEBSITE_REFERENCE.json.gz')
    orders=read(cache,'ordered-lists.json.gz')
    verify_frozen_lists(cases,orders,reference,prepare_cases(cases,reference))
    bind_outcomes(cases,read(cache,'outcomes.json.gz'))
    originals=index(read(cache,'H1-scores.json.gz'),lambda r:(r['category'],r['method'],str(r['week'])))
    delivered=index(read(cache,'LAB_H1_PANELS.json.gz'),lambda r:(r['category'],r['source_method'],str(r['week'])))
    require(delivered.keys()==originals.keys() and len(delivered)==hand['H1']['panels'],'H1 score identity frame differs')
    panels, reliability, selected_bins=[],[],[]
    by_model={}
    for key,r in delivered.items():
        category,method,week=key
        sample=[c for c in cases if c['k']==category and (week=='all' or str(c['week'])==week)]
        original=originals[key]
        calc=score_panel(sample,method)
        verify_panel(calc,original)
        meta=dict(season=r['season'], week=week, category=category,model=r['model'],source_method=method)
        require(r['panel']=='H1' and r['season']==2026 and {c['model'] for c in sample}=={r['model_family_at_test']},
                'Category, season or original model family differs')
        require(by_model.setdefault(method,r['model'])==r['model'],'Method has a conflicting product identifier')
        require(r['model'] in registered or (method.endswith('_smooth') and r['model'].endswith('::SMOOTHED-ONLY-DIAGNOSTIC')
                and r['model'].split('::')[0]+'::RAW' in registered),'Unknown reviewed product identity')
        scored=[(c['id'],c['verdict'],c_action_law(c['probs'].get(method))) for c in sample]
        # Both three-class scores are evaluated on precisely these same native cases and weights.
        half=probability_scores(scored,convention=HALF_SUM_ACTION)
        full=probability_scores(scored,convention=TERNARY_ACTION)
        require(half['graded']==full['graded']==calc['scored'],'Changed matched scoring mask')
        avail=[c for c in sample if c['probs'].get(method) is not None]
        selected=sum(c_action_law(c['probs'][method]).over!=.5 for c in avail)
        counts=dict(eligible=len(sample),available=len(avail),technically_unavailable=len(sample)-len(avail),
                    graded=calc['scored'],selected=selected,intentional_ties=len(avail)-selected,
                    eligible_unknown=sum(c['verdict']=='UNKNOWN' for c in sample),
                    available_unknown=sum(c['verdict']=='UNKNOWN' for c in avail),
                    statistical_dnp_available=sum(c['verdict']=='DNP' for c in avail))
        require(all(r[k]==v for k,v in counts.items()),'Reviewed panel selection or outcome mask differs')
        require(r['verified_market_void'] is None and r['source_contribution']==original['contribution'],'Void or calibration attribution differs')
        for a,b in ((calc['brier_binary'],r['brier_binary_over']), (calc['log_loss'],r['log_loss']),
                    (original['bias'],r['mean_forecast_minus_observed'])):close(a,b)
        close(calc['mean_over']-calc['observed_over'] if calc['scored'] else None,r['mean_forecast_minus_observed'])
        out=bins(sample,method,'over')
        compare_bins(out,r['reliability_bins'])
        compare_bins(out,original['reliability'])
        reliability.extend({**meta,'side':'over','lower':i/10,'upper':(i+1)/10,**show_bin(b)} for i,b in enumerate(out))
        denom=counts['eligible']
        panels.append({**meta, 'base_model':r['model_family_at_test'],**counts,
                       'native_binary_brier':r['brier_binary_over'],'lab_half_sum':half['brier'],'lab_multiclass_sum':full['brier'],
                       'natural_log_loss':calc['log_loss'],'log_state':calc['log_state'],'native_bias':r['mean_forecast_minus_observed'],
                       'availability_rate':len(avail)/denom if denom else None,'selection_rate':selected/denom if denom else None,
                       'graded_per_eligible':counts['graded']/denom if denom else None,
                       'graded_per_available':counts['graded']/len(avail) if avail else None,
                       'venue_void':None,'scope':'W9–12 exposed, played decisive half-points'})
    selected_frame=read(cache,'SELECTED_RELIABILITY.json')
    covered=index(selected_frame,lambda r:(r['method'],r['side']))
    for (method,side),group in covered.items():
        pool=[cases[i] for o in orders if o['method']==method and o['side']==side for i in o['ids']]
        require(len(pool)==48,'Selected reliability expected four full Top 12 orders')
        strength=method.split('_')[0]
        out=bins(pool,strength+'_cal',side)
        compare_bins(out,group['bins'],selected=True)
        for i,b in enumerate(out):
            selected_bins.append(dict(season=2026,model=method,source_model=by_model[strength+'_cal'],side=side,
                lower=i/10,upper=(i+1)/10,**show_bin(b),scope='W9–12 exposed Top 12'))
    dnp=[c for c in cases if c['verdict']=='DNP']
    recorded=hand['reporting_corrections']['H1_statistical_disposition']
    require(len(dnp)==recorded['category_views'] and len({(c['g'],c['p']) for c in dnp})==recorded['unique_player_games']
            and {c['k'] for c in dnp}==set(recorded['categories']) and {c['week'] for c in dnp}=={12},'DNP population differs')
    result=dict(score_panels=len(panels),h1_reliability_bins=len(reliability),selected_reliability_groups=len(covered),
                selected_reliability_bins=len(selected_bins),external_half_point_cases=len(cases),
                unique_games=len({c['g'] for c in cases}),weeks=sorted({c['week'] for c in cases}),
                unique_native_products=sorted(by_model.values()),decided=sum(c['y'] is not None for c in cases),
                dnp_category_views=len(dnp),dnp_unique_player_games=len({(c['g'],c['p']) for c in dnp}),
                unknown=sum(c['verdict']=='UNKNOWN' for c in cases),verified_bookmaker_void_count=None,
                duplicate_panel_keys=0,conflicting_panel_keys=0,missing_source_panels=0,
                selected_memberships=sum(len(o['ids']) for o in orders),ordered_lists=len(orders),new_fits=0,
                calibrated_current_offers=0,h2_corrected_scope=hand['reporting_corrections']['B_H2_pass_cmp'])
    h2=native(previous)
    corrections=hand['reporting_corrections']['B_H2_pass_cmp']
    h2_rows=index(read(cache,'H2-saved-comparisons.json.gz')['saved_H2'],lambda r:(r['method'],str(r['week']),r['category']))
    require({r['model'] for r in h2}==set(hand['H2_product_ids']),'H2 product identifiers differ')
    for r in h2:
        name=r['model']; row=h2_rows[name,r['week'],r['category']]
        r['decisive_scored']=row['conditional_decisive']['known']
        r['h2_native_half_sum']=row['three_state_Brier']
        r['h2_native_conditional_decisive_binary']=row['conditional_decisive']['Brier']
        r['lab_sum_on_same_settled_cases']=r['brier_ternary_sum']
        r['conversion_scope']='Same product, week, settled mask, unit weights and three classes'
        if name.startswith('B::'):
            meta=corrections[name.split('::')[1]]
            require((r['h1_nominal_overlap_all_weeks'],r['h1_qualified'])==(meta['nominal_H1_overlap'],meta['qualified_H1_overlap']),
                    'B pre-slate overlap changed')
            r['horizon']='Native kickoff-left-limit'
            r['procedure']=meta['procedure']
        else:
            r['procedure']=name
    result.update(h2_panels=len(h2),h1_source_strata=len(read(cache,'H1-strata.json.gz')),
                  h1_paired_contrasts=len(read(cache,'H1-paired.json.gz')),h2_paired_contrasts=len(read(cache,'H2-saved-comparisons.json.gz')['paired_decisive']))
    return {'reviewed_h2_scales':h2,'reviewed_h1_panels':panels,'reviewed_h1_reliability':reliability,
            'reviewed_selected_reliability':selected_bins},result
