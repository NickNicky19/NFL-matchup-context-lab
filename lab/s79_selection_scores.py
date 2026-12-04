"""Grade immutable orders, compare null rankings and retain bounded dependence diagnostics."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product
from math import log, sqrt
import hashlib

import numpy as np

from .s79_selection import CAPS, CATS, CARRY, NATIVE, RAW, SIDES, WEBSITE, WEEKS, digest, put, unique_order, write

GRADES = ("wins","losses","statistical_dnp","unknown","push")


def outcome(label, side):
    if label in ("over","under"):
        return "wins" if label == side else "losses"
    return {"dnp":"statistical_dnp","unknown":"unknown","push":"push"}[label]


def div(x,y):
    return x/y if y else None


def rates(record):
    w,l = record["wins"],record["losses"]
    return {**record, "accuracy":div(w,w+l),"wins_per_slot":div(w,record["scheduled_slots"]),
            "decision_coverage":div(record["issued"],record["eligible"]),
            "selected_grade_coverage":div(w+l, record["selected"])}


def mask_set(name, pool, masks, methods):
    if name.startswith("paired:"):
        arm = name.split(":",1)[1]
        return masks["common-all"] & methods[arm].keys() & methods[WEBSITE].keys()
    return masks[name]


def grade_lists(rows, labels, methods, masks, orders, destination):
    index = {r["case_id"]:i for i,r in enumerate(rows)}
    cache = {}
    pooled = defaultdict(Counter)
    people, games = defaultdict(set), defaultdict(set)
    list_n = defaultdict(int)
    by_key = {}
    def stream():
        for rec in orders:
            method, mask, week, cat, side = (rec[key] for key in ("method","mask","week","category","side"))
            arm = WEBSITE if method == "saved-website-frozen" else method
            preds = methods[arm]
            key = (method, mask)
            if key not in cache:
                counts = defaultdict(Counter)
                for i in mask_set(mask, method, masks, methods):
                    for category in ("all",rows[i]["category"]):
                        c = counts[rows[i]["week"],category]
                        c["eligible"] += 1
                        if i in preds:
                            c["supported"] += 1
                            c[preds[i].side] += 1
                cache[key] = counts
            stats = cache[key][week,cat]
            ranked = [index[x] for x in rec["members"]]
            by_key[method,mask,week,cat,side] = ranked
            for capacity in CAPS:
                selection = ranked[:capacity]
                if arm == NATIVE and cat == "all":
                    selection = [i for i in selection if rows[i]["website_rank"] <= capacity]
                if arm == NATIVE and capacity > 12:
                    # Top-20 is an explicitly partial extension of the Top-12 source order.
                    selection = selection[:12]
                marks = Counter(outcome(labels[rows[i]["case_id"]]["statistical_side"],preds[i].side) for i in selection)
                n = len(selection)
                games_seen = {rows[i]["game"] for i in selection}
                people_seen = {rows[i]["athlete"] for i in selection}
                issued = stats[side] if side != "mixed" else stats["under"]+stats["over"]
                counts = {**{g:marks[g] for g in GRADES}, "eligible":stats["eligible"],"supported":stats["supported"],
                          "issued":issued,"all_direction_abstentions":stats["eligible"]-stats["over"]-stats["under"],
                          "selected":n,"unfilled":capacity-n,"scheduled_slots":capacity,"lists":1,
                          "filled":int(n==capacity),"fully_graded":int(marks["wins"]+marks["losses"]==capacity),
                          "all_hit":int(marks["wins"]==capacity)}
                dims = dict(method=method, mask=mask, category=cat, side=side, capacity=capacity)
                yield rates(dict(**dims, week=week, **counts, players=len(people_seen), games=len(games_seen)))
                group = method,mask,cat,side,capacity
                pooled[group].update(counts)
                people[group].update(people_seen)
                games[group].update(games_seen)
                list_n[group] += 1
        for key,c in sorted(pooled.items()):
            method, mask, cat, side, cap = key
            yield rates(dict(method=method,mask=mask,category=cat,side=side,capacity=cap,week=0,
                             **c,players=len(people[key]),games=len(games[key])))
    put(destination, stream())
    return by_key


def ordinary(rows, labels, methods, masks):
    result = []
    for method in sorted(methods):
        pred = methods[method]
        for mask in ("own","common-all"):
            by_cat = defaultdict(list)
            for i in sorted(masks[mask]):
                by_cat[rows[i]["category"]].append(i)
            for cat in ("all",*CATS):
                group = sorted(masks[mask]) if cat == "all" else by_cat[cat]
                calls, marks = Counter(), defaultdict(Counter)
                points, losses, logs = [], [], []
                zero_mass = 0
                for i in group:
                    if i not in pred:
                        continue
                    v = pred[i]
                    y = labels[rows[i]["case_id"]]
                    s = y["statistical_side"]
                    calls[v.side] += 1
                    if v.side != "abstain":
                        marks[v.side][outcome(s,v.side)] += 1
                    if v.point is not None and y["actual"] is not None and s in ("over","under"):
                        points.append(v.point-y["actual"])
                    if v.p is not None and s in ("over","under") and y["offensive_appearance"]:
                        prob = v.p if s=="over" else 1-v.p
                        losses.append((1-prob)**2)
                        if prob:
                            logs.append(-log(prob))
                        else:
                            zero_mass += 1
                err = np.array(points)
                result.append(dict(method=method,mask=mask,category=cat,eligible=len(group),
                    supported=sum(calls.values()),issued=calls["over"]+calls["under"],over=calls["over"],under=calls["under"],
                    abstentions=len(group)-calls["over"]-calls["under"],outcomes={s:dict(m) for s,m in marks.items()},
                    numerical_cases=len(err),mae=np.mean(abs(err)).item() if err.size else None,
                    rmse=sqrt(np.mean(err**2)) if err.size else None,bias=np.mean(err).item() if err.size else None,
                    probability_cases=len(losses),binary_brier=div(sum(losses),len(losses)),
                    natural_log_loss=div(sum(logs),len(logs)) if not zero_mass else None,zero_mass=zero_mass))
    return result


def random_rank(seed, i, rows):
    token = f"s79-random-v1|{seed}|{rows[i]['case_id']}"
    return hashlib.sha256(token.encode()).digest(),rows[i]["case_id"]


def matched_category_order(template, shuffled, rows):
    by_category = defaultdict(list)
    for i in shuffled:
        by_category[rows[i]["category"]].append(i)
    used = set()
    result = []
    for i in template:
        same = by_category[rows[i]["category"]]
        choice = next((k for k in same if rows[k]["athlete"] not in used), None)
        if choice is not None:
            used.add(rows[choice]["athlete"])
        result.append(choice)
    return result


def random_controls(rows, labels, methods, masks, orders, out):
    counts = defaultdict(lambda: np.zeros((256, len(WEEKS),len(GRADES)+1),dtype=np.int16))
    random_game_hits = defaultdict(Counter)
    actual_week_hits = defaultdict(Counter)
    actual_game_hits = defaultdict(Counter)
    raw_game_hits = defaultdict(Counter)
    raw_week_hits = defaultdict(Counter)
    state = [labels[r["case_id"]]["statistical_side"] for r in rows]
    idx = {name:j for j,name in enumerate(GRADES)}
    mask = masks["common-all"]
    site = methods[WEBSITE]
    for j,w in enumerate(WEEKS):
        by_week = sorted(i for i in mask if rows[i]["week"]==w)
        for side in ("over","under"):
            for method,week_hits,game_hits in ((WEBSITE,actual_week_hits,actual_game_hits),(RAW,raw_week_hits,raw_game_hits)):
                ranked = orders[method,"common-all",w,"all",side]
                for cap in CAPS:
                    for i in ranked[:cap]:
                        if state[i]==side:
                            week_hits[side,cap][w] += 1
                            game_hits[side,cap][rows[i]["game"]] += 1
        for seed in range(256):
            shuffled = sorted(by_week,key=lambda i:random_rank(seed,i,rows))
            for side in ("under","over","mixed"):
                eligible = [i for i in shuffled if i in site and site[i].side in ("over","under") and
                            (side=="mixed" or site[i].side==side)]
                template = orders[WEBSITE,"common-all",w,"all",side]
                arms = {"within-website-direction":unique_order(eligible,rows),
                        "within-direction-category-matched":matched_category_order(template,eligible,rows)}
                if side != "mixed":
                    arms["always-side"] = unique_order(shuffled,rows)
                for name, order in arms.items():
                    marks = np.zeros((21,len(GRADES)+1), dtype=np.int16)
                    for position,i in enumerate(order,1):
                        if i is None:
                            continue
                        decision = site[i].side if side=="mixed" else side
                        marks[position,idx[outcome(state[i],decision)]] += 1
                        marks[position,-1] += 1
                        if name=="within-website-direction" and side!="mixed" and state[i]==side:
                            for cap in (3,6,12):
                                if position<=cap:
                                    random_game_hits[side,cap][rows[i]["game"]] += 1/256
                    cumulative = marks.cumsum(axis=0)
                    for cap in CAPS:
                        counts[name,side,cap][seed,j] = cumulative[cap]
    summary = []
    for (name,side,cap), ar in sorted(counts.items()):
        def describe(x):
            sums = x.sum(axis=1)
            return dict(mean_wins=sums[:,0].mean().item(),mean_losses=sums[:,1].mean().item(),
                    mean_dnp=sums[:,2].mean().item(),mean_unknown=sums[:,3].mean().item(),mean_push=sums[:,4].mean().item(),
                    mean_selected=sums[:,-1].mean().item(),wins_quantiles=np.quantile(sums[:,0],[.025,.5,.975]).tolist())
        observed = sum(actual_week_hits[side,cap].values()) if side != "mixed" else sum(
            state[i]==site[i].side for w in WEEKS for i in orders[WEBSITE,"common-all",w,"all",side][:cap])
        draws = ar[:,:,0].sum(axis=1)
        summary.append(dict(method=name,side=side,capacity=cap,mask="common-all",seeds=256,observed=observed,
                            upper_tail_monte_carlo=(1+int(np.sum(draws>=observed)))/257,**describe(ar),
                            weekly=[dict(week=w,**describe(ar[:,j:j+1,:])) for j,w in enumerate(WEEKS)]))
    # Always-side is also scored once over every eligible offer without ranking or player deduplication.
    base = {s:dict(Counter(outcome(state[i],s) for i in mask)) for s in ("over","under")}
    write(out/"selection-random.json", dict(randomization="256 outcome-blind SHA256 permutations",rows=summary,
                                             always_side_ordinary=base))
    eligible_weeks = [w for w in WEEKS if any(rows[i]["week"]==w for i in mask)]
    eligible_games = sorted({rows[i]["game"] for i in mask})
    primary = []
    for side in ("over","under"):
        for cap in (3,6,12):
            for method in ("within-website-direction", RAW):
                if method == RAW:
                    weeks = raw_week_hits[side,cap]
                    games = raw_game_hits[side,cap]
                else:
                    mean = counts[method,side,cap][:,:,0].mean(axis=0)
                    weeks = dict(zip(WEEKS, mean))
                    games = random_game_hits[side,cap]
                wd = np.array([actual_week_hits[side,cap][w]-weeks.get(w,0) for w in eligible_weeks])/cap
                gd = np.array([actual_game_hits[side,cap][g]-games[g] for g in eligible_games])
                rng = np.random.default_rng(79012)
                boot = wd[rng.integers(0,len(wd),(10000,len(wd)))].mean(axis=1)
                game_boot = gd[rng.integers(0,len(gd),(10000,len(gd)))].sum(axis=1)/(len(wd)*cap)
                leave = (gd.sum()-gd)/(len(wd)*cap)
                p = np.mean([abs(sum(wd*np.array(sign))) >= abs(sum(wd))-1e-10
                             for sign in product((-1,1),repeat=len(wd))])
                primary.append(dict(method=method,side=side,capacity=cap,n_weeks=len(wd),n_games=len(gd),
                        target_weeks=eligible_weeks,advantage_website_wins_per_scheduled_slot=float(wd.mean()),
                        week_interval=np.quantile(boot,[.025,.975]).tolist(), game_interval=np.quantile(game_boot,[.025,.975]).tolist(),
                        leave_one_game_range=[leave.min().item(),leave.max().item()],p_sign_flip=float(p)))
    adjusted=0.
    for j,r in enumerate(sorted(primary,key=lambda r:r["p_sign_flip"])):
        adjusted=max(adjusted,min(1.,(len(primary)-j)*r["p_sign_flip"]))
        r["holm_p"]=adjusted
    return primary


def score(rows, labels, methods, masks, frozen, private, public):
    public.mkdir(parents=True,exist_ok=True)
    by_key = grade_lists(rows,labels,methods,masks,frozen,public/"selection-capacity.ndjson.gz")
    primary = random_controls(rows, labels, methods,masks,by_key,public)
    attribution = []
    for side in ("over","under","mixed"):
        for cap in CAPS:
            for candidate in (RAW,"saved-half-decimal","saved-full-decimal",*CARRY,"all-p075","all-p050"):
                mask="paired:"+candidate
                counts=defaultdict(Counter)
                comp=defaultdict(Counter)
                for w in WEEKS:
                    a=set(by_key[WEBSITE,mask,w,"all",side][:cap])
                    b=set(by_key[candidate,mask,w,"all",side][:cap])
                    for name,ids,arm in (("website_only",a-b,WEBSITE),("challenger_only",b-a,candidate),
                                          ("shared_website",a&b,WEBSITE),("shared_challenger",a&b,candidate)):
                        for i in ids:
                            direction=methods[arm][i].side
                            mark=outcome(labels[rows[i]["case_id"]]["statistical_side"],direction)
                            counts[name][mark] += 1
                            comp[name][(rows[i]["role"],rows[i]["category"],mark)] += 1
                attribution.append(dict(candidate=candidate,mask=mask,side=side,capacity=cap,groups=counts,
                    composition={name:[dict(position=p,category=c,outcome=y,cases=n) for (p,c,y),n in sorted(co.items())]
                                 for name,co in comp.items()}))
    write(public/"selection-attribution.json",dict(rows=attribution))
    write(public/"selection-summary.json",dict(registration="s79-website-ranking-factorial-v1",
        status="exposed retrospective, exact archived thresholds, statistical outcomes",
        source=__import__("json").loads((private/"freeze.json").read_bytes()),cases=len(rows),
        masks={k:len(v) for k,v in masks.items()},nfl_games=len({r["game"] for r in rows}),
        players=len({r["athlete"] for r in rows}),primary=primary,
        ordinary=ordinary(rows,labels,methods,masks),
        qualification="Each weekly empty common-mask list retains unfilled slots. Primary paired bootstraps use only weeks with common cases. Randomized comparisons retain same-game dependence; six-leg all-hit refers to statistics, not settlement. Source-native subcategory rows only filter the original issued slate. Single-week estimates, ratio/gap and gate policies are exploratory."))
