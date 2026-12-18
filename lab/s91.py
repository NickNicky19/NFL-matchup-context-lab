"""First-six attribution on locked panels. No policy or forecast generation."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from .s89_panel import require, digest


def groups(ids, rows):
    by = defaultdict(list)
    for i in ids:
        by[rows[i]['athlete']].append(i)
    return by


def weights(by, slots, best=False):
    require(0 <= slots <= len(by), 'Overfilled draw')
    out = {}
    for group in by.values():
        terms = group[:1] if best else group
        for i in terms:
            out[i] = F(slots, len(by)*len(terms))
    return out


def plan(common, ranked, rows):
    require(len(set(common)) == len(common) and len(set(ranked)) == len(ranked)
            and set(ranked) <= set(common), 'Repeated or foreign identity')
    board = groups(common, rows)
    pool = groups(ranked, rows)
    ids = [group[0] for group in pool.values()][:6]
    n = len(ids)
    return dict(B=weights(board, min(6,len(board))), C=weights(board,n),
                P=weights(pool,n), T=weights(pool,n,True), W={i:F(1) for i in ids})


def value(w, grades):
    return sum((v for i,v in w.items() if grades[i]=='win'), F())


def paired(actual, comparator, rows, grades):
    # An unresolved grade must take the same value wherever its term recurs.
    games, weeks = Counter(), Counter()
    low = high = F()
    for i in set(actual) | set(comparator):
        z = actual.get(i,0)-comparator.get(i,0)
        gain = z * (grades[i]=='win')
        games[rows[i]['event']] += gain
        weeks[rows[i]['week']] += gain
        if grades[i]=='unknown':
            low += min(z,0)
            high += max(z,0)
    total = sum(games.values(), F())
    def bounds(blocks):
        return [float(total-max(blocks.values())), float(total-min(blocks.values()))] if len(blocks)>1 else None
    return dict(delta=float(total), unknown_bounds=[float(total+low),float(total+high)],
                games=len(games), weeks=len(weeks), omit_game=bounds(games),omit_week=bounds(weeks))


def aggregate(records, rows, grades):
    all_weights = {k:{} for k in 'BCPTW'}
    choice = plus = minus = tied = 0
    for week,p in records.items():
        for key,w in p.items():
            require(not (all_weights[key].keys() & w.keys()) and all(rows[i]['week']==week for i in w),
                    'Wrong week')
            all_weights[key].update(w)
        if len(p['T'])>len(p['W']):
            choice += 1
            diff = value(p['W'],grades)-value(p['T'],grades)
            plus += diff>0
            minus += diff<0
            tied += diff==0
    b,c,p,t,w = (value(a,grades) for a in all_weights.values())
    selected=all_weights['W']
    f=len(selected)
    n=6*len(records)
    states=Counter(grades[i] for i in selected)
    require(sum(states.values())==f and w==states['win'] and
            set(states) <= {'win','loss','dnp','unknown','push'},'Invalid grade')
    return dict(requested=n,filled=f,unfilled=n-f,**{k:states[k] for k in ('win','loss','dnp','unknown','push')},
                athletes=len(groups(selected,rows)),games=len({rows[i]['event'] for i in selected}),
                choice_weeks=choice,positive=plus,negative=minus,tied=tied,
                board=float(b),same_fill=float(c),pool=float(p),top_term=float(t),
                capacity=float(c-b),direction=float(p-c),term=float(t-p),order=float(w-t),
                per_six=float(w/len(records)),order_per_six=float((w-t)/len(records)),
                total_per_six=float((w-b)/len(records)),
                versus_pool=paired(selected,all_weights['T'],rows,grades),
                versus_board=paired(selected,all_weights['B'],rows,grades))


def panel(rows, grades, cases, ranked, check, cuts):
    out = {}
    for key,by_week in ranked.items():
        cat,side,arm=key.split('/')
        records = {}
        weekly = {}
        for week,ids in by_week.items():
            common=cases[cat,week]
            require(all(rows[i]['category']==cat for i in common),'Wrong category')
            p=records[week]=plan(common,ids,rows)
            item=weekly[str(week)]=aggregate({week:p},rows,grades[side])
            item['ordered']=digest(list(p['W']))
            check(key,week,list(p['W']),item)
        out[key]=dict(weekly=weekly,total=aggregate(records,rows,grades[side]),
                      periods={name:aggregate({w:records[w] for w in weeks},rows,grades[side])
                               for name,weeks in cuts.items()})
    return out
