"""Score registered Section 88 contrasts only. Each input panel is one week."""
from collections import Counter
from statistics import fmean
import gzip
import json
from .s88_receptions import D, SIDES, design, direction, margin, require, keep, digest

DNP = {'dnp','statistical DNP','did not play'}


def mean(values):
    return fmean(values) if values else None


def grade(row, credit, side):
    value = credit['y']
    if value is None:
        return 'dnp' if credit['state'] in DNP else 'unknown'
    require(credit['state'] in ('known','qualified offensive appearance'), 'Unknown participation')
    if D(value)==D(row['line']):
        return 'push'
    return 'win' if (D(value)>D(row['line']))==(side=='over') else 'loss'


def count(ids, labels, slots):
    c = Counter(labels[i] for i in ids)
    n = c['win']+c['loss']
    require(len(ids)==len(set(ids))<=slots, 'Repeated pick or overfill')
    return dict(requested=slots,filled=len(ids),empty=slots-len(ids),
                **{k:c[k] for k in ('win','loss','unknown','dnp','push')},
                accuracy=c['win']/n if n else None,confirmed=c['win']/slots if slots else None)


def compare(rows, labels, pairs):
    """Unmatched positions remain visible. Repeated controls are averaged within pick."""
    import numpy as np
    def effect(pick, peers):
        return (labels[pick]=='win')-fmean(labels[i]=='win' for i in peers)
    valid = {k:v for k,v in pairs.items() if v}
    decided = {k:[i for i in v if labels[i] in ('win','loss')] for k,v in valid.items()
               if labels[k] in ('win','loss')}
    decided = {k:v for k,v in decided.items() if v}
    diffs = [effect(k,v) for k,v in valid.items()]
    refs = [i for v in valid.values() for i in v]
    ans = dict(originals=len(pairs),without_match=len(pairs)-len(valid),
               matched=count(list(valid),labels,len(valid)),controls=len(refs),
               distinct_controls=len(set(refs)),control_grades=dict(Counter(labels[i] for i in refs)),
               difference=mean(diffs),complete_case_n=len(decided),
               complete_case_difference=mean([effect(k,v) for k,v in decided.items()]))
    if not valid:
        return ans
    ans['reference']=fmean(fmean(labels[i]=='win' for i in v) for v in valid.values())
    ans['unresolved_bounds']=[
        ans['difference']-fmean(fmean(labels[i]=='unknown' for i in v) for v in valid.values()),
        ans['difference']+fmean(labels[k]=='unknown' for k in valid)]
    ids=set(valid)|set(refs)
    for group in ('event','week'):
        blocks=sorted(set(rows[i][group] for i in ids))
        ans[group+'_blocks']=len(blocks)
        jack=[]
        for j in blocks:
            a=[]
            for k,v in valid.items():
                if rows[k][group]==j:
                    continue
                pool=[i for i in v if rows[i][group]!=j]
                if pool:
                    a.append(effect(k,pool))
            if a:
                jack.append(mean(a))
        ans[group+'_delete_range']=[min(jack),max(jack)] if jack else None
    if len(blocks)>1:
        groups=[[effect(k,v) for k,v in valid.items() if rows[k]['week']==j] for j in blocks]
        parts=np.array([[sum(g),len(g)] for g in groups])
        draws=np.random.default_rng(8801).integers(len(parts),size=(20000,len(parts)))
        sums=parts[draws].sum(axis=1)
        ans['week_interval']=np.quantile(sums[:,0]/sums[:,1],[.025,.975]).tolist()
    return ans


def breakdown(items):
    def summary(a):
        return dict(n=len(a),mean=mean(a))
    return dict(n=len(items),line=summary([r['line'] for r in items]),
        raw_gap=summary([float(margin(r,'raw',r['side'])) for r in items if r['raw'] is not None]),
        adjustment=summary([float(D(r['full'])-D(r['raw'])) for r in items if r['raw'] is not None]),
        targets=summary([r['targets'] for r in items if r['targets'] is not None]),
        target_change=summary([r['targets']-r['prior_sum']/3 for r in items if r['prior_sum'] is not None]))


def score(panels, groups, credit):
    require(set(panels)==set(groups) and all(design(p)==groups[k] for k,p in panels.items()),
            'Frozen comparison changed')
    rows={r['id']:r for p in panels.values() for r in p}
    require(len(rows)==sum(map(len,panels.values())) and set(rows)==set(credit),
            'Repeated identity or missing explicit label')
    require(all(str(r['week'])==str(k) for k,p in panels.items() for r in p),'Wrong weekly join')
    result=dict(weeks=sorted(map(int,panels)),n=len(rows),states=dict(Counter(v['state'] for v in credit.values())),
                panel_hash=digest(panels),control_hash=digest(groups),label_hash=digest(credit))
    for side in SIDES:
        labels={k:grade(r,credit[k],side) for k,r in rows.items()}
        records=[g[side] for g in groups.values()]
        selected=[k for r in records for k in r['originals']]
        report=dict(match={},prefix={},means={},weekly={})
        result[side]=report
        for name in ('broad','exact','position'):
            pairs={k:a[name] for r in records for k,a in r['peers'].items()}
            report['match'][name]=compare(rows,labels,pairs)
            report.setdefault('first_six_match',{})[name]=compare(rows,labels,{k:v for k,v in pairs.items() if rows[k]['rank']<=6})
        for outcome in ('win','loss','unknown','dnp'):
            report['means'][outcome]=breakdown([rows[k] for k in selected if labels[k]==outcome])
        for w,g in groups.items():
            a=g[side]
            targets=[k for k in a['retained'] if k]
            report['weekly'][w]=dict(original=count(a['originals'],labels,len(a['originals'])),
                                     workload=count(targets,labels,len(a['originals'])))
        for cap in (6,12):
            ids=[k for k in selected if rows[k]['rank']<=cap]
            slots=len(ids)
            retained=[k for k in ids if keep(rows[k])]
            valid=[k for k in ids if rows[k]['prior_sum'] is not None]
            base=dict(original=count(ids,labels,slots),workload=count(retained,labels,slots),
                      supported=count(valid,labels,len(valid)),
                      skipped_with_history=count([i for i in valid if i not in retained],labels,len(valid)-len(retained)),
                      missing=count([i for i in ids if i not in valid],labels,slots-len(valid)))
            report['prefix'][str(cap)]=base
            for key in ('full_full','full_raw','raw_raw'):
                picks=[]
                expected=0
                for a in records:
                    k=sum(rows[i]['rank']<=cap for i in a['originals'])
                    pool=a['pools'][key]
                    picks.extend(pool[:k])
                    if pool:
                        expected+=min(k,len(pool))*fmean(labels[i]=='win' for i in pool)
                base[key]=dict(count(picks,labels,slots),expected_uniform_wins=expected,
                    shared=len(set(picks)&set(ids)),ordered_hash=digest(picks),
                    distinct_athletes=len({rows[i]['athlete'] for i in picks}),
                    distinct_games=len({rows[i]['event'] for i in picks}))
    return result


def historical(folder):
    data=json.loads(gzip.open(folder/'development.json.gz').read())
    credits=json.loads(gzip.open(folder/'labels.json.gz').read())
    return dict(score(data['panels'],data['groups'],credits),board_hashes=data['locks'])
