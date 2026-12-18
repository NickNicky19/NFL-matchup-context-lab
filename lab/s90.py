"""Same-origin category comparisons of existing Section 78 forecasts."""
from collections import Counter
from fractions import Fraction
from pathlib import Path
from hashlib import sha256
from email.utils import parsedate_to_datetime
import gzip
import json
import math
from . import s78_forward as base
from .selection_policy import digest, encoded, PICK_LIMITS
from .sources import immutable_write, git_blob
from .evaluate import instant

ROOT=base.ROOT
REG='53f65c97239ed5d63f4955c4d8912a52c8714c3b7445243f9c23b16a31774964'
ARMS=('player','defense','p50d50','p75d25','raw','fixed')
SIDES=('over','under')


def check(ok,message):
    if not ok:
        raise ValueError(message)


def forecast(row):
    comp=row['components']
    pred=row['methods']
    raw=pred['raw']
    if raw is None or any(comp[k] is None for k in ('player','defense')):
        return None
    p,d=(Fraction(*comp[k]) for k in ('player','defense'))
    check(0<=p<=1 and 0<=d<=1,'Corrupt components')
    values=dict(player=p,defense=d,p50d50=(p+d)/2,p75d25=(3*p+d)/4)
    for name in ('player','p50d50','p75d25'):
        check(Fraction(*pred[name]['over'])==values[name] and
              pred[name]['side']==base.side(values[name]-base.HALF),'Changed forecast')
    check(math.isfinite(raw['point']) and math.isfinite(raw['rank_score']) and raw['rank_score']>=0
          and raw['side']==base.side(raw['point']-row['line']),'Raw direction or strength')
    return {k:v-base.HALF for k,v in values.items()}


def build(packet):
    check(sha256((ROOT/'reports/section90/registration.json').read_bytes()).hexdigest()==REG,'Protocol changed')
    week=packet['week']
    cases=packet['cases']
    seen=set()
    by_cat={k:[] for k in PICK_LIMITS}
    for r in cases:
        key=[r[k] for k in ('season','week','game','gsis','category','period','book','line')]
        check(key[:2]==[2026,week] and key[5:7]==['FULL','sleeper'] and r['category'] in by_cat
              and r['line']%1==.5 and digest(key)==r['offer_id'] and r['offer_id'] not in seen
              and instant(packet['issued_at'])<instant(r['kickoff']),'Term, clock or identity conflict')
        seen.add(r['offer_id'])
        v=forecast(r)
        if v is not None:
            by_cat[r['category']].append((r,v))
    order={}
    for cat,group in by_cat.items():
        choices={}
        for side in SIDES:
            for arm in ARMS:
                tmp=[]
                for row,values in group:
                    raw=row['methods']['raw']
                    if arm in ('fixed','raw'):
                        if raw['side']!=side:continue
                        strength=raw['rank_score'] if arm=='raw' else values['p50d50']*(1 if side=='over' else -1)
                    else:
                        if base.side(values[arm])!=side:continue
                        strength=abs(values[arm])
                    tmp.append((-strength,row['offer_id'],row['gsis']))
                ids=[]
                used=set()
                for _,oid,pid in sorted(tmp):
                    if pid not in used:
                        ids.append(oid)
                        used.add(pid)
                choices[side+'/'+arm]=ids
        order[cat]=dict(common=[r['offer_id']for r,_ in group],lists=choices)
    return dict(protocol=REG,parent=digest(packet),week=week,order=order)


def grade(ids,side,labels,rows,slots):
    check(len(set(ids))==len(ids)<=slots,'Duplicate or overfilled')
    counts=Counter()
    for i in ids:
        state,y=labels[i]
        if state in SIDES or state=='push':
            check(type(y) is int and state==(base.side(y-rows[i]['line']) or 'push'),'Invalid final')
            counts['push' if state=='push' else 'win' if side==state else 'loss']+=1
            counts['zero']+=int(y==0)
        else:
            check(y is None and state in ('statistical DNP','dnp','unknown','unresolved'),'Missing state')
            counts['dnp' if state in ('statistical DNP','dnp') else 'unknown']+=1
    n=counts['win']+counts['loss']
    return dict(requested=slots,filled=len(ids),empty=slots-len(ids),
                **{k:counts[k] for k in ('win','loss','zero','unknown','dnp','push')},
                decided=n,rate=counts['win']/n if n else None,confirmed=counts['win']/slots if slots else None,
                games=len(set(rows[i]['game'] for i in ids)),players=len(set(rows[i]['gsis']for i in ids)))


def compare(a,b,side,labels,rows):
    x,y=set(a),set(b)
    ids=x|y
    wins={i for i in ids if labels[i][0]==side}
    unknown={i for i in ids if labels[i][0] in ('unknown','unresolved')}
    delta=len(x&wins)-len(y&wins)
    by_game={g:sum((int(i in x)-int(i in y))for i in wins if rows[i]['game']==g)
             for g in {rows[i]['game']for i in ids}}
    return dict(net=delta,shared=len(x&y),shared_wins=len(x&y&wins),games=len(by_game),
                gained=len((x-y)&wins),forgone=len((y-x)&wins),
                unknown_bounds=[delta-len((y-x)&unknown),delta+len((x-y)&unknown)],
                leave_game=sorted(delta-v for v in by_game.values())[::max(1,len(by_game)-1)] if len(by_game)>1 else None)


def summarize(packet,plan,labels=None):
    check(build(packet)==plan,'Reordered or altered inputs')
    rows={r['offer_id']:r for r in packet['cases']}
    if labels is not None:
        check(set(labels)==set(rows),'Grade coverage differs')
    result={}
    for cat,group in plan['order'].items():
        common=group['common']
        total=sum(r['category']==cat for r in rows.values())
        report=result[cat]=dict(terms=total,common=len(common),unsupported=total-len(common))
        for side in SIDES:
            ranks={a:group['lists'][side+'/'+a] for a in ARMS}
            record=report[side]={}
            if labels is not None:
                record['always']=grade(common,side,labels,rows,len(common))
            for arm,ids in ranks.items():
                picked=ids[:6]
                other=group['lists'][('over' if side=='under' else 'under')+'/'+arm]
                s=record[arm]=dict(calls=len(ids),abstain=len(common)-len(ids)-len(other),
                                   positions=len(picked),order=digest(picked))
                if labels is None:continue
                six=grade(picked,side,labels,rows,6)
                s.update(all_calls=grade(ids,side,labels,rows,len(ids)),six=six,
                         complete=six['decided']==6,all_hit=six['win']==6,
                         vs_raw=compare(picked,ranks['raw'][:6],side,labels,rows))
                if arm=='p50d50':
                    s['vs_defense']=compare(picked,ranks['defense'][:6],side,labels,rows)
    return dict(parent=plan['parent'],week=plan['week'],terms=len(rows),common=sum(r['common']for r in result.values()),
                orders=digest(plan['order']),credits=digest(labels) if labels is not None else None,categories=result)
