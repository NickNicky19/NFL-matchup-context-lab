"""Matched retrospective sensitivity to component and participation adjudications."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from statistics import fmean
from math import sqrt

from .environment_io import encoded
from .reproduce import PRIMARY, SECONDARY
from .reproduce_inputs import BOARD_REF, ROOT
from .reproduce_rates import POSITION_CATEGORIES, RateDiagnostic, observations, verified_int_overlay, numeric
from .reproduce_evaluation import provider_panels, cluster_mae_interval


def evaluate_history(history,current,props,manifest):
    states = [RateDiagnostic(SECONDARY),RateDiagnostic(PRIMARY)]
    lookup = {}
    support = defaultdict(Counter)
    w13 = {}
    for week in range(1,14):
        if week==13:
            overlay,_ = verified_int_overlay(manifest,history,2026)
            states[1] = RateDiagnostic(PRIMARY)
            for w in range(1,13):
                states[1].learn_week(w,overlay[w])
        batch = current if week==13 else history[week]
        for r in batch:
            for cat in POSITION_CATEGORIES[r.position]:
                k = (week,r.event,r.player,cat)
                if week==13 and k[1:] not in props:
                    continue
                estimates = tuple(s.player(r,cat).factor for s in states)
                lookup[k] = estimates
                if week==13:
                    w13[k]=estimates
                    for model,factor in zip((SECONDARY,PRIMARY),estimates):
                        support[model,cat]['targets'] += 1
                        support[model,cat]['supported'] += int(factor is not None)
        if week<=12:
            for s in states:
                s.learn_week(week,batch)
    return lookup,w13,support


def side(point,line):
    if not numeric(point) or not numeric(line):
        return None
    return 'over' if point>line else 'under' if point<line else 'abstain'


def state(side_,actual,line):
    if side_ not in ('over','under') or not numeric(actual) or not numeric(line):
        return 'unresolved'
    return 'push' if actual==line else 'hit' if (actual>line)==(side_=='over') else 'miss'


def score(rows,arm):
    errors = [r[arm]-r['actual'] for r in rows if numeric(r['actual']) and numeric(r[arm])]
    return dict(known=len(errors),mae=round(fmean(map(abs,errors)),6) if errors else None,
                bias=round(fmean(errors),6) if errors else None,
                rmse=round(sqrt(fmean(x*x for x in errors)),6) if errors else None)


def impact(inputs,history,arms,board,verified,tickets,ev,credits,workbooks,private):
    current = observations(board,2026,13)
    props = {(str(p['game_id']),str(p['id']),q['key']) for p in board['players'] for q in p.get('props',[])
             if q['key'] in POSITION_CATEGORIES.get(p['pos'],()) and numeric(q.get('mf')) and numeric(q.get('adj'))}
    manifest = inputs.read(BOARD_REF,Path(board['history_admission']['feature_input']['path']).name)
    panels, w13, support = {},{},{}
    for name,hist in {'original':history,**arms}.items():
        lookup,w13[name],support[name] = evaluate_history(hist,current,props,manifest)
        rows,counts = provider_panels(inputs,lookup)
        panels[name] = {(r['week'],r['event'],r['player_id'],r['category']):r for r in rows}
        if len(rows)!=len(panels[name]):
            raise ValueError('Nonunique eligible offer')
    original = panels['original']
    if any(panel.keys()!=original.keys() for panel in panels.values()):
        raise ValueError('Counterfactual changed the offer population')
    comparisons = []
    audit = []
    control = Counter(counts)
    comparable_grade = {}
    for key,r in original.items():
        outcome = r['actual']
        candidate = verified.get(key)
        control['reviewed_dnp'] += int(r['grade']=='dnp')
        if r['grade']=='dnp':
            control['dnp_independent_numeric_conflict'] += int(candidate is not None)
        elif outcome is None and candidate is not None:
            outcome=candidate
            control['later_new_known'] += 1
            control['later_new_zero'] += int(candidate==0)
        elif outcome is not None and candidate is not None:
            control['existing_grade_numeric_conflict_preserved'] += int(candidate!=outcome)
        comparable_grade[key] = outcome
        control['before_known'] += int(r['actual'] is not None)
        control['after_known'] += int(outcome is not None)
    fixed = []
    for category in sorted({k[-1] for k in original}):
        keys = [k for k in original if k[-1]==category]
        for arm in ('none','half','full'):
            before=[];after=[]
            sc = Counter()
            for k in keys:
                r=original[k]
                a = comparable_grade[k]
                before.append({'actual':r['actual'],arm:r[arm]});after.append({'actual':a,arm:r[arm]})
                choice=side(r[arm],r['line'])
                if r['actual'] is None and a is not None:
                    sc[state(choice,a,r['line'])] += 1
            fixed.append(dict(category=category,arm=arm,total=len(keys),before=score(before,arm),after=score(after,arm),
                              newly_resolved_statistical_sides=dict(sc),
                              common_known_forecast_or_outcome_changes=0))
        for name in arms:
            for model,field in ((PRIMARY,'v0'),(SECONDARY,'pilot')):
                if model==SECONDARY and category!='pass_yd':
                    continue
                mix=[]
                counters=Counter()
                side_stats=defaultdict(Counter)
                for k in keys:
                    a,b = original[k],panels[name][k]
                    if any(a[f]!=b[f] for f in ('grade','actual','native','book','line','none','half','full')):
                        raise ValueError('Frozen provider target, controls or original outcome changed')
                    y = comparable_grade[k]
                    x,z = a[field],b[field]
                    sa,sb = side(x,a['line']),side(z,a['line'])
                    support_before = a['v0_supported'] if field=='v0' else numeric(x)
                    support_after = b['v0_supported'] if field=='v0' else numeric(z)
                    counters['supported_before'] += int(support_before)
                    counters['supported_after'] += int(support_after)
                    counters['newly_supported'] += int(not support_before and support_after)
                    counters['lost_support'] += int(support_before and not support_after)
                    if numeric(x) and numeric(z):
                        counters['common_points'] += 1
                        counters['changed_points'] += int(x!=z)
                        if sa is not None and sb is not None:
                            counters['paired_saved_lines'] += 1
                            counters['side_or_abstention_changed'] += int(sa!=sb)
                            counters['direct_side_reversals'] += int({sa,sb}=={'over','under'})
                        if numeric(y):
                            mix.append(dict(actual=y,before=x,after=z,event=k[1]))
                            for label,ss in [('before',sa),('after',sb)]:
                                side_stats[(label,str(ss))][state(ss,y,a['line'])] += 1
                    if x!=z or support_before!=support_after or comparable_grade[k]!=a['actual']:
                        audit.append(dict(method=model,arm=name,key=list(k),before=x,after=z,original_actual=a['actual'],
                                          later_actual=y,original_point_untouched=a['full']))
                idx = 0 if field=='pilot' else 1
                wc=[k for k in w13[name] if k[-1]==category]
                wbefore=sum(w13['original'][k][idx] is not None for k in wc)
                wafter=sum(w13[name][k][idx] is not None for k in wc)
                ci=cluster_mae_interval(mix,'after','before')
                comparisons.append(dict(category=category,model=model,arm=name,eligible=len(keys),**counters,
                    matched_known=len(mix),distinct_games=len({r['event'] for r in mix}),
                    before=score(mix,'before'),after=score(mix,'after'),
                    mae_delta=round(fmean(abs(r['after']-r['actual'])-abs(r['before']-r['actual']) for r in mix),6) if mix else None,
                    cluster_interval=ci,
                    statistical_sides={label+'_'+s:dict(v) for (label,s),v in side_stats.items()},
                    w13_targets=len(wc),w13_support_before=wbefore,w13_support_after=wafter,
                    w13_factor_changes=sum(w13['original'][k][idx]!=w13[name][k][idx] for k in wc)))
    weekly_support = {name:{model:sum(s['supported'] for (m,cat),s in summary.items() if m==model)
                                  for model in (SECONDARY,PRIMARY)} for name,summary in support.items()}
    from .outcome_repairs_checks import missing_grades
    exclusions=missing_grades(original,history,workbooks,ev,credits,verified)
    if sum(r['unresolved'] for r in exclusions)!=len(original)-control['after_known']-control['dnp']:
        raise ValueError('Unaccounted outcome coverage')
    from .outcome_repairs_checks import targeted_nonappearance,alternative_appearance
    from .environment_io import sealed
    dnp=targeted_nonappearance(ev)
    extra=alternative_appearance(original,history,ev,credits,verified)
    if any(k[:3] in dnp for k in extra) or any(k[:3] in dnp for k in verified):
        raise ValueError('Conflicting appearance revisions require adjudication')
    expanded={**verified,**{k:r['value'] for k,r in extra.items()}}
    sealed(private/'later-participation-grading.json',encoded({
        'numeric':[dict(key=list(k),**v) for k,v in sorted(extra.items())],
        'dnp':[dict(key=list(k),**v) for k,v in sorted(dnp.items())]}))
    dnp_legs=sum(k[:3] in dnp for k in original)
    expanded_lists=ticket_effects(inputs,tickets,expanded,dnp)
    extended_counts=dict(extra_numeric_outcomes=len(extra),extra_numeric_zeros=sum(r['value']==0 for r in extra.values()),
        additional_dnp_assertions=dnp_legs,by_appearance=dict(Counter(v['appearance'] for v in extra.values())),
        documented_dnp_player_games=len(dnp),known_statistical_outcomes=control['after_known']+len(extra),
        statistical_dnps=control['dnp']+dnp_legs,unresolved=sum(r['unresolved'] for r in exclusions)-len(extra)-dnp_legs)
    final_exclusions=missing_grades(original,history,workbooks,ev,credits,set(expanded)|{k for k in original if k[:3] in dnp})
    if sum(item['unresolved'] for item in final_exclusions)!=extended_counts['unresolved']:
        raise ValueError('Extended participation grading exclusions do not reconcile')
    expanded_controls=[]
    for comparison in fixed:
        category,arm=comparison['category'],comparison['arm']
        points=[]
        side_grades=Counter()
        for k,r in original.items():
            if k[-1]!=category:
                continue
            actual=extra[k]['value'] if k in extra else comparable_grade[k]
            status='dnp' if (r['grade']=='dnp' or k[:3] in dnp) else state(side(r[arm],r['line']),actual,r['line'])
            side_grades[status]+=1
            points.append({'actual':actual,arm:r[arm]})
        expanded_controls.append(dict(category=category,arm=arm,total=len(points),original=comparison['before'],
            positive_offense=comparison['after'],expanded=score(points,arm),statistical_sides=dict(side_grades)))
    return comparisons,dict(counts=control,extended_appearance=extended_counts,expanded_frozen_lists=expanded_lists,
                            unresolved_reasons=exclusions,extended_unresolved_reasons=final_exclusions,
                            fixed_arms=fixed,expanded_fixed_arms=expanded_controls,w13_support=weekly_support,
                            frozen_lists=ticket_effects(inputs,tickets,verified)),audit


def ticket_effects(inputs,path,verified,dnp=None):
    from .reproduce_evaluation import statistical_tickets
    import gzip
    from zipfile import ZipFile
    # Verify immutable source membership, ranks, exact lines and original grades before overlay scoring.
    statistical_tickets(inputs,path)
    result=[]
    with ZipFile(path) as z:
        lists=json.loads(gzip.decompress(z.read('graded-lists.json.gz')))
    for row in lists:
        if row['lane']!='COMMON' or row['tier']!='ORIGINAL_INPUT' or not 9<=row['week']<=12 or row['arm'] not in ('0','0.5','1'):
            continue
        updates=[]
        for p in row['picks']:
            key=row['week'],str(p['game_id']),str(p['player_id']),p['key']
            before=p['result']
            new=before
            if before=='unresolved' and dnp and key[:3] in dnp:
                new='dnp'
            elif before=='unresolved' and key in verified:
                new=state(p['direction'],verified[key],p['line'])
            updates.append((before,new))
        before,after=zip(*updates,strict=True)
        result.append(dict(week=row['week'],arm=row['arm'],side=row['side'],legs=len(updates),
                           original=dict(Counter(before)),reviewed=dict(Counter(after)),
                           original_first_six=dict(Counter(before[:6])),reviewed_first_six=dict(Counter(after[:6])),
                           newly_resolved=sum(a!=b for a,b in updates)))
    if len(result)!=24:
        raise ValueError('Incomplete exact saved W9–12 ticket cohorts')
    return result


def website(report,folder):
    folder.mkdir(parents=True,exist_ok=True)
    asof=max(v['collected_at'] for name in report['input_registry_sha256']
             for v in json.loads((ROOT/'registry'/name).read_bytes())['inputs'].values() if v.get('collected_at'))
    url='https://github.com/NickNicky19/NFL-matchup-context-lab/blob/main/reports/outcome-repairs.md'
    overview=[]
    def item(group,metric,value,scope):
        overview.append(dict(context_type=group,measure=metric,count=value,qualification=scope))
    for field in ['source_conflicts','corroborated_conflict_cells','six_player_game_witnesses']:
        item('Disputed historical outcomes',field.replace('_',' '),report['participation'][field],'Later final boxes and positive matched snap counts')
    for group,counts in report['peer_identities'].items():
        for field,value in counts.items():
            item('Peer identities · '+group.replace('_',' '),field.replace('_',' '),value,'Later source crosswalk')
    for field,value in report['anonymous_groups'].items():
        if type(value)==int:item('Missing GSIS IDs',field.replace('_',' '),value,'Weekly aggregate outside player attribution')
    panel=report['panel_controls']
    for field in ('literal','before_known','after_known','later_new_zero','reviewed_dnp'):
        item('Historical statistical coverage',field.replace('_',' '),panel['counts'][field],'Positive offensive participation')
    for field,value in panel['extended_appearance'].items():
        if type(value)==int:item('Historical statistical coverage',field.replace('_',' '),value,'Includes other proven appearances and documented DNPs')
    for name,counts in report['product_contracts'].items():
        if name in ('original','components'):
            for field,value in counts.items():
                item('Chart-PPR and scoring components',field.replace('_',' '),value,name)
    impact_rows=[]
    for r in report['paired_impact']:
        impact_rows.append(dict(category=r['category'],model=r['model'],qualification='Development exposed',context_type=r['arm'],
            eligible=r['eligible'],matched=r['matched_known'],games=r['distinct_games'],support_before=r['supported_before'],
            support_after=r['supported_after'],delta_mae=r['mae_delta'],interval_low=(r['cluster_interval'] or {}).get('low'),
            interval_high=(r['cluster_interval'] or {}).get('high'),side_changes=r['side_or_abstention_changed'],
            week13_before=r['w13_support_before'],week13_after=r['w13_support_after']))
    selections=[]
    for lane,cohort,prefix in [('Original reviewed','frozen_lists','original'),
                               ('Positive offense','frozen_lists','reviewed'),
                               ('Other appearance and DNP evidence','expanded_frozen_lists','reviewed')]:
        for row in panel[cohort]:
            grades=row[prefix]
            first_six=row[prefix+'_first_six']
            selections.append(dict(season=2026,week=row['week'],context_type=lane,model={'0':'No','0.5':'Half','1':'Full'}[row['arm']],
                side=row['side'],legs=row['legs'],wins=grades.get('hit',0),losses=grades.get('miss',0),pushes=grades.get('push',0),
                dnp=grades.get('dnp',0),unresolved=grades.get('unresolved',0),first_six_wins=first_six.get('hit',0),
                first_six_losses=first_six.get('miss',0),first_six_pushes=first_six.get('push',0),
                first_six_dnp=first_six.get('dnp',0),first_six_unresolved=first_six.get('unresolved',0),
                qualification='Statistical results only'))
    ix={'schema_version':1,'as_of':asof,'datasets':[]}
    for name,title,description,data in [
        ('outcome_repairs','Historical outcome and identity repairs','Later source adjudications preserve original assertions and source vintages.',overview),
        ('repair_impact','Effect of repaired outcomes and workload','W6–12 development replay on matched original lines. MAE differences use category units. Reruns of W13 report support only.',impact_rows),
        ('repair_tickets','Reviewed Top Picks with later outcome evidence','Original W9–12 selections and ranks are fixed across the three grading revisions. DNP identifies a documented nonappearance. Venue settlement remains unknown.',selections)]:
        path=name+'/summary.json';(folder/name).mkdir(exist_ok=True)
        payload=encoded(data);(folder/path).write_bytes(payload)
        ix['datasets'].append(dict(id=name,title=title,description=description,status='retrospective research',source_url=url,as_of=asof,
          columns=[{'key':k,'label':k.replace('_',' ').capitalize()} for k in data[0]],
          partitions=[dict(path=path,rows=len(data),bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest())],row_count=len(data)))
    (folder/'index.json').write_bytes(encoded(ix))
