"""Independent reconstruction of the registered archived weekly two-sided statistical board."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from fractions import Fraction
import gzip,json,math
from pathlib import Path
from zoneinfo import ZoneInfo

ET=ZoneInfo('America/New_York')


def board(terms):
    openings=defaultdict(set)
    for r in terms:
        d=datetime.fromisoformat(r['scheduled_kickoff']).astimezone(ET)
        if d.isoweekday()==7:openings[r['week']].add(d.date())
    weeks={}
    for w,dates in openings.items():
        if len(dates)!=1:raise ValueError('Multiple NFL Sundays for one week')
        weeks[w]=datetime.combine(next(iter(dates)),datetime.min.time(),tzinfo=ET).replace(hour=12,minute=30)
    candidates=defaultdict(lambda:defaultdict(list))
    for r in terms:
        cutoff=weeks[r['week']]
        quote=datetime.fromisoformat(r['quote_at'])
        if r['variant']!='standard' or cutoff>=datetime.fromisoformat(r['scheduled_kickoff']) or not cutoff-timedelta(hours=24)<=quote<=cutoff:
            continue
        candidates[r['week'],r['event'],r['athlete'],r['category']][r['side']].append(r)
    result={}
    for k,sides in candidates.items():
        if set(sides)!={'over','under'}:continue
        last={}
        for side,observations in sides.items():
            stamp=max(datetime.fromisoformat(x['quote_at']) for x in observations)
            recent=[r for r in observations if datetime.fromisoformat(r['quote_at'])==stamp]
            if len({Fraction(r['line']) for r in recent})==1:last[side]=recent[0]
        if len(last)!=2 or Fraction(last['over']['line'])!=Fraction(last['under']['line']):continue
        a,b=last['over'],last['under']
        if (a['actual'],a['position'])!=(b['actual'],b['position']):raise ValueError('Incompatible grade or position across sides')
        result[k+(Fraction(a['line']),)]=a
    return weeks,result


def probabilities(donors,cases):
    pop=defaultdict(list);people=defaultdict(list)
    for r in donors:
        if int(r['season'])!=2025:continue
        for cat in ('pass_yd','rush_yd','rec_yd','rec'):
            v=r['full'].get(cat)
            if v is not None:
                pop[r['role'],cat].append((r['event'],v))
                people[r['role'],r['player'],cat].append((r['event'],v))
    predicts={}
    for k,r in cases.items():
        week,game,player,cat,line=k
        role=r['position']
        previous=pop[role,cat]
        if len(previous)<20 or len({g for g,_ in previous})<4:continue
        personal=people[role,player,cat]
        classes=('over','under','push') if line.denominator==1 else ('over','under')
        def tally(samples):
            return Counter('under' if v<line else 'over' if v>line else 'push' for _,v in samples)
        nl=tally(previous);np=tally(personal)
        league={s:Fraction(2*nl[s]+1,2*len(previous)+len(classes)) for s in classes}
        shrunk={s:(np[s]+8*p)/(len(personal)+8) for s,p in league.items()} if len({g for g,_ in personal})>=4 else dict(league)
        actual=r['actual'];state='unknown' if actual is None else 'over' if actual>line else 'under' if actual<line else 'push'
        predicts[k]=(league,shrunk,state)
    return predicts


def study(terms,donors):
    weeks,cases=board(terms)
    predictions=probabilities(donors,cases)
    lists=[];stats=[]
    for week in sorted(weeks):
        slate={k:v for k,v in predictions.items() if k[0]==week}
        for model in (0,1):
            data=[(v[model]['over'],v[2]=='over') for k,v in slate.items() if k[-1].denominator!=1 and v[2]!='unknown']
            stats.append(dict(week=week,method=('league','player')[model],board=sum(k[0]==week for k in cases),laws=len(slate),
                              halfpoint_decisions=len(data),binary_brier=float(sum((p-y)**2 for p,y in data)/len(data)) if data else None))
            for fixed in (True,False):
                for side in ('over','under','mixed'):
                    candidates=[]
                    for k,v in slate.items():
                        choices=v[0 if fixed else model]
                        called='over' if choices['over']>choices['under'] else 'under' if choices['under']>choices['over'] else None
                        if called is None or (side!='mixed' and called!=side):continue
                        candidates.append((-v[model][called],k[2],k[1],k[3],k[4],called,k,v[2]))
                    picked=[];seen=set()
                    for _,player,_,_,_,s,k,st in sorted(candidates):
                        if player in seen:continue
                        seen.add(player);picked.append((k,s,st))
                        if len(picked)==6:break
                    lists.append(dict(week=week,method=('league','player')[model],scope='fixed' if fixed else 'complete',side=side,
                                      correct=sum(s==st for _,s,st in picked),incorrect=sum(st in ('under','over') and s!=st for _,s,st in picked),
                                      push=sum(st=='push' for _,_,st in picked),unknown=sum(st=='unknown' for _,_,st in picked),unfilled=6-len(picked),
                                      members=[(k,s) for k,s,_ in picked]))
    return weeks,cases,predictions,stats,lists


def stream(path):
    with gzip.open(path,'rt') as f:yield from map(json.loads,f)


def results(terms,donors):
    weeks,cases,preds,stats,lists=study(terms,donors)
    return dict(schema='s81a-independent-archived-board/1',stats=stats,
                selections=[{k:v for k,v in r.items() if k!='members'} for r in lists],
                scope='Weekly active standard two-sided research pairs. Grade is the canonical statistical actual. The original market was observed later in a third-party archive.')


def verify_all(terms,donor_path,private):
    donors=list(stream(donor_path))
    weeks,weekly,primary,stats,lists=study(terms,donors)
    identities={}
    for frame in ('weekly-standard','game-K30-side'):
        sides=defaultdict(dict)
        for r in terms:
            week=r['week'];kick=datetime.fromisoformat(r['scheduled_kickoff'])
            cutoff=weeks[week] if frame=='weekly-standard' else kick-timedelta(minutes=30)
            t=datetime.fromisoformat(r['quote_at'])
            if not(t<=cutoff<kick and cutoff-t<=timedelta(hours=24)):continue
            if frame=='weekly-standard' and r['variant']!='standard':continue
            k=(week,r['event'],r['athlete'],r['category'],r['variant']);s=r['side']
            item=sides[k]
            if s not in item or t>item[s][0]:item[s]=(t,{})
            if t==item[s][0]:item[s][1][Fraction(r['line'])]=r
        for k,available in sides.items():
            last={s:next(iter(v.values())) for s,(t,v) in available.items() if len(v)==1}
            lines={Fraction(r['line']) for r in last.values()}
            if frame=='weekly-standard' and (set(last)!={'under','over'} or len(lines)!=1):continue
            for line in lines:
                observations={s:r for s,r in last.items() if Fraction(r['line'])==line}
                identities[frame,*k,line]=observations
    predictions=list(stream(private/'predictions.ndjson.gz'))
    offers={}
    for r in predictions:
        k=r['week'],r['event'],r['athlete'],r['category'],Fraction(r['line'])
        offers[k]=dict(r,actual=None)
    laws=probabilities(donors,offers)
    all_values=defaultdict(list);person_values=defaultdict(list)
    for d in donors:
        if int(d['season'])!=2025:continue
        for cat in ('pass_yd','rush_yd','rec_yd','rec'):
            v=d['full'].get(cat)
            if v is not None:
                all_values[d['role'],cat].append(v)
                person_values[d['role'],d['player'],cat].append((d['event'],v))
    expected_states={}; key_to_case={}; all_scored=0
    for r in predictions:
        frame=r['frame'];week,event,athlete,cat,line=k=r['week'],r['event'],r['athlete'],r['category'],Fraction(r['line'])
        matches=identities.pop((frame,week,event,athlete,cat,r['variant'],line))
        need_sides=sorted(matches)
        if sorted(r['sides'])!=need_sides:raise ValueError('Different allowed sides')
        for s,a in matches.items():
            observed=r['quotes'][s]
            if observed['at']!=a['quote_at'] or sorted(observed['ids'])!=sorted(a['ids']):raise ValueError('Wrong quote vintage')
        league,player,_=laws[k]
        for n,prob in [('league-2025',league),('player-shrink8',player)]:
            if [Fraction(v) for v in r['laws'][n]]!=[prob.get(s,Fraction(0)) for s in ('under','push','over')]:
                raise ValueError('Different source-trained probability')
            all_scored+=1
        pop=all_values[r['position'],cat];person=person_values[r['position'],athlete,cat]
        lp=Fraction(sum(pop),len(pop))
        pp=(sum(v for _,v in person)+8*lp)/(len(person)+8) if len({g for g,_ in person})>=4 else lp
        if [Fraction(r['points'][name]) for name in ('league-2025','player-shrink8')]!=[lp,pp]:
            raise ValueError('History-only numerical points differ')
        if frame=='weekly-standard':key_to_case[k]=r['case']
        actuals={a['actual'] for a in matches.values()}
        if len(actuals)!=1:raise ValueError('Inconsistent target actual')
        value=actuals.pop()
        expected_states[r['case']]=(value,'unknown' if value is None else 'over' if value>line else 'under' if value<line else 'push')
    if identities:raise ValueError('Missing forecast from complete source board')
    orders=list(stream(private/'orders.ndjson.gz'))
    checked=0
    for row in lists:
        original=[r for r in orders if r['category']=='all' and r['week']==row['week'] and
                  r['comparison']==('fixed-side' if row['scope']=='fixed' else 'complete-policy')
                  and r['method']==('league-2025' if row['method']=='league' else 'player-shrink8') and r['side']==row['side']]
        expected=[[key_to_case[k],side] for k,side in row['members']]
        if len(original)!=1 or original[0]['members']!=expected:raise ValueError('First-six membership/order differs')
        checked+=1
    return dict(covered_views=len(predictions),verified_two_method_laws=all_scored,primary_weekly_sources_checked=len(key_to_case),
                independent_primary_weekly_metrics=stats,all_category_method_week_selection_lists=checked,
                original_labels_by_case=expected_states,ordered_primary_summary=[{k:v for k,v in r.items() if k!='members'} for r in lists])


def verify_score(rows_path,census,private,public,output):
    import hashlib
    terms=json.loads(gzip.decompress(rows_path.read_bytes()))
    result=verify_all(terms,census,private)
    states=result.pop('original_labels_by_case')
    labels=list(stream(private/'labels.ndjson.gz'))
    classifications=Counter()
    for r in labels:
        a,s=states.pop(r['case'])
        actual=None if r['actual'] is None else Fraction(r['actual'])
        if actual!=a or s!=r['state']:raise ValueError('Original statistical grade differs')
        classifications[s]+=1
    if states:raise ValueError('Missing outcome state')
    producer=json.loads(public.read_bytes())
    scores=result['independent_primary_weekly_metrics']
    def combined(name):
        vals=[r for r in scores if r['method']==name]
        n=sum(r['halfpoint_decisions'] for r in vals)
        return n,sum(r['binary_brier']*r['halfpoint_decisions'] for r in vals)/n
    n,player=combined('player');_,league=combined('league')
    recorded=producer['paired'][0]
    if recorded['matched']!=n or not math.isclose(recorded['delta'],player-league,abs_tol=1e-12,rel_tol=0):
        raise ValueError('Primary binary Brier denominator or paired difference differs')
    for side in ('over','under'):
        rows=[r for r in result['ordered_primary_summary'] if r['scope']=='complete' and r['side']==side]
        delta=sum(r['correct']*(1 if r['method']=='player' else -1) for r in rows)
        found=next(r for r in producer['paired'] if r['primary']=='complete first-six '+side)
        if not math.isclose(found['delta'],delta/12,abs_tol=1e-12,rel_tol=0) or found['requested']!=12:raise ValueError('Different complete-policy endpoint')
    curves=defaultdict(lambda:defaultdict(set))
    for r in stream(private/'predictions.ndjson.gz'):
        for arm,v in r['laws'].items():
            curves[r['frame'],r['athlete'],r['event'],r['category'],r['cutoff'],arm][Fraction(r['line'])].add(Fraction(v[2]))
    violations=0;adjacent=0
    for scope,curve in curves.items():
        xs=sorted(curve)
        for lo,hi in zip(xs,xs[1:]):
            adjacent+=1;violations+=max(curve[hi])>min(curve[lo])
    result.update(original_statistical_classifications=dict(classifications),primary_endpoint_checks=3,
                  adjacent_law_checks=adjacent,over_mass_increased_at_higher_threshold=violations,
                  recovered_registration_sha256=hashlib.sha256((Path(__file__).resolve().parents[1]/'reports/section81a/recovered-registration.json').read_bytes()).hexdigest(),
                  scope='Independent Codex reconstruction on the disclosed licensed archive. Source clocks and statistical grades were cross-checked. The hypothetical cutoffs were not witnessed at the time, and venue settlement was unavailable.')
    output.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('terms','census','private','public','output'):parser.add_argument(name,type=Path)
    args=parser.parse_args()
    verify_score(args.terms,args.census,args.private,args.public,args.output)
