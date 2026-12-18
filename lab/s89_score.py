"""Score immutable category orders. Historical screens only."""
from collections import Counter
from statistics import fmean
from itertools import product
from math import sqrt
import gzip
import json
import numpy as np
from .s89_panel import REG, CATS, ARMS, SIDES, WEEKS, REPORT, require, sha, digest, orders, active, D, sidegap

def grade(row,label,side):
    state,y=label['state'],label['y']
    if state=='statistical DNP':
        require(y is None,'DNP with yardage')
        return 'dnp'
    if y is None:
        require(state in ('unresolved','known statistical outcome; offensive use unconfirmed'),'Unsupported blank')
        return 'unknown'
    require(state in ('known','qualified offensive appearance'),'Credit not supported')
    gap=D(y)-D(row['line'])
    if not gap:return 'push'
    return 'win' if (gap>0)==(side=='over') else 'loss'


def tally(picks,slots,rows,labels,grades):
    c=Counter(grades[i] for i in picks)
    require(len(set(picks))==len(picks)<=slots,'Repeated offer or overfill')
    decided=c['win']+c['loss']
    return dict(requested=slots,filled=len(picks),unfilled=slots-len(picks),decided=decided,
                **{g:c[g]for g in ('win','loss','push','unknown','dnp')},
                zero=sum(labels[i]['y']==0 for i in picks),athletes=len(set(rows[i]['athlete']for i in picks)),
                games=len(set(rows[i]['event']for i in picks)),weeks=len(set(rows[i]['week']for i in picks)),
                rate=c['win']/decided if decided else None,confirmed=c['win']/slots if slots else None,
                upper=(c['win']+c['unknown'])/slots if slots else None)


def contrast(a,b,rows,grades):
    x,y=set(a),set(b)
    obj=dict(shared=len(x&y),entered=len(x-y),left=len(y-x))
    def effect(i):
        return (int(i in x)-int(i in y))*(grades[i]=='win')
    d=sum(map(effect,x|y))
    obj.update(net=d,points=100*d/60,unknown_min=d-sum(grades[i]=='unknown'for i in y-x),
               unknown_max=d+sum(grades[i]=='unknown'for i in x-y))
    for group in ('week','event'):
        blocks=WEEKS if group=='week' else sorted({rows[i]['event']for i in x|y})
        delta=np.array([sum(effect(i)for i in x|y if rows[i][group]==k) for k in blocks],dtype=int)
        obj[group+'_n']=len(delta)
        if group=='week':
            swaps=np.array(list(product([-1,1],repeat=len(delta))))@delta
            obj['adjusted_p']=min(1,40*float(np.mean(abs(swaps)>=abs(d))))
        if len(delta)>1:
            sim=np.random.default_rng(8901).choice(delta,(20000,len(delta))).sum(axis=1)
            obj[group+'_95_pp']=np.quantile(sim*100/60,[.025,.975]).tolist()
    return obj


def score(folder):
    data=json.loads(gzip.open(folder/'frozen.gz').read())
    panel=data['panel']
    require(data['registration']==REG==sha((REPORT/'registration.json').read_bytes())
            and orders(panel)==data['orders'],'Changed protocol or ordering')
    labels=json.loads(gzip.open(folder/'labels.gz').read())
    rows={r['id']:r for r in panel}
    require(set(labels)==set(rows) and len(rows)==len(panel),'Missing or duplicate identities')
    out=dict(terms=len(panel),common=sum(map(active,panel)),states=dict(Counter(y['state'] for y in labels.values())),
             locks=data['locks'],panel=digest(panel),labels=digest(labels),orders=digest(data['orders']),
             books=dict(Counter(r['book']for r in panel)),categories={})
    for cat in CATS:
        native=[r for r in panel if r['category']==cat]
        common=[r for r in native if active(r)]
        keys=[r['id'] for r in common]
        rep=out['categories'][cat]=dict(terms=len(native),common=len(common),points={})
        for m in ARMS:
            errors=[float(D(r[m])-D(labels[r['id']]['y'])) for r in common if labels[r['id']]['y'] is not None]
            rep['points'][m]=dict(n=len(errors),mae=fmean(map(abs,errors)),rmse=sqrt(fmean(x*x for x in errors)),
                                  bias=fmean(errors),abstain=sum(sidegap(r,m,'over')==0 for r in common))
        for s in SIDES:
            grades={r['id']:grade(r,labels[r['id']],s) for r in native}
            def stats(ids,n):return tally(ids,n,rows,labels,grades)
            g=data['orders'][cat][s]
            a=rep[s]=dict(always=stats(keys,len(keys)),original={},all_calls={},six={},paired={})
            def ids(m,n=None):return [i for w in WEEKS for i in g[str(w)][m][:n]]
            for cap in (6,12):
                orig=ids(f'original{cap}')
                a['original'][str(cap)]=stats(orig,len(orig))
            for m in ARMS:
                calls=ids(m)
                a['all_calls'][m]=stats(calls,len(calls))
                for key in (m,'fixed_'+m):
                    picks=ids(key,6)
                    weekly={w:stats(g[str(w)][key][:6],6)for w in WEEKS}
                    a['six'][key]=dict(stats(picks,60),weekly=weekly,
                        ordered=digest([g[str(w)][key][:6]for w in WEEKS]),
                        complete=sum(v['decided']==6 for v in weekly.values()),
                        all_hit=sum(v['win']==6 for v in weekly.values()),
                        early_wins=sum(weekly[w]['win']for w in WEEKS[:8]),
                        late_wins=sum(weekly[w]['win']for w in (13,14)))
                if m!='full':
                    a['paired'][m]=dict(contrast(ids(m,6),ids('full',6),rows,grades),
                        fixed_order_net=a['six']['fixed_'+m]['win']-sum(grades[i]=='win'for i in ids('full',6)),
                        changed_direction=sum(sidegap(r,'full',s)<0 for r in common if sidegap(r,m,s)>0))
    return out
