"""Independent reference for new historical probability laws on source-bound terms."""
import argparse
import json
from collections import Counter, defaultdict
from fractions import Fraction as F
from math import isclose
from pathlib import Path
from statistics import median

from .s78_qa import ReferenceHistory
from .s79_qa import Cohort, binary_loss, keyed, probability, rational, require, rows, sha

HALF = F(1, 2)
CP = "s79-category-residual-v1"
LP = "s79-local-residual-v1"
LC = "s79-local-residual-half-v1"
PP = "s79-person-residual-v1"
RP = "s79-robust-residual-v1"
BP = "s79-residual-history-blend-v1"


def eligible(label):
    return label["actual"] is not None and label["offensive_appearance"] is True and label["state"] == "qualified offensive appearance"


def earlier_prevalence(offers, grades, week):
    athletes = defaultdict(dict)
    for o in offers:
        if o["week"] < week:
            g = grades[o["case_id"]]
            if eligible(g):
                z = o["category"], o["game"], o["gsis"]
                outcome = int(g["actual"] > o["line"])
                if o["line"] in athletes[z]:
                    require(athletes[z][o["line"]] == outcome, "Conflicting earlier label")
                athletes[z][o["line"]] = outcome
    games = defaultdict(list)
    for (cat, game, _), lines in athletes.items():
        games[cat, game].append(F(sum(lines.values()), len(lines)))
    league = defaultdict(list)
    for (cat, _), players in games.items():
        league[cat].append(sum(players) / len(players))
    return {k: (sum(v) + 2) / (len(v) + 4) for k, v in league.items()}


def confidence_checks(c, folder):
    history = ReferenceHistory(rows(c.files["history"]), c.sched.values())
    got = keyed(rows(folder / "forecasts.ndjson.gz"), lambda r: r["id"])
    require(set(got) == set(c.offers), "Confidence ledger case set")
    prevalence = {w: earlier_prevalence(c.offers.values(), c.grades, w) for w in range(5, 13)}
    scores = defaultdict(list)
    supports = Counter()
    for i, o in c.offers.items():
        r = got[i]
        require(all(o[k] == r[k] for k in ("week", "game", "event", "role", "team", "opponent", "category", "line"))
                and r["player"] == o["gsis"] and r["common"] == (i in c.common), "Mismatched confidence inputs")
        if not r["common"]:
            require(not r["p"], "Law outside common set")
            continue
        s, w, athlete, role, cat, opp = (o[k] for k in ("season", "week", "gsis", "role", "category", "opponent"))
        own = [x for x in history.players[s, athlete, role] if x["week"] < w and x["stats"].get(cat) is not None]
        work = history.expected_snaps(s, w, athlete, role)
        require(work is not None and work >= 15, "Missing expected workload")
        defense = {}
        for dw, game in history.club_games[s, opp]:
            if dw >= w:
                continue
            d = []
            for x in history.donors[s, opp, role, game]:
                prior = history.expected_snaps(s, dw, x["gsis"], role)
                if prior is not None and work / 2 <= prior <= work * 2 and x["stats"].get(cat) is not None:
                    d.append(x)
            if d:
                defense[game] = d
        p = F(sum(x["stats"][cat] > o["line"] for x in own), len(own))
        d = sum(F(sum(x["stats"][cat] > o["line"] for x in xs), len(xs)) for xs in defense.values()) / len(defense)
        q = (3 * p + d) / 4
        # Distinct NFL games in both donor frames carry the sum of their weights.
        support = Counter({x["event"]: F(3, 4 * len(own)) for x in own})
        for event in defense:
            support[event] += F(1, 4 * len(defense))
        require(sum(support.values()) == 1, "Nonconserved historical donor mass")
        n = 1 / sum(v**2 for v in support.values())
        check = {"p75": q, "player": p, "defense": d, "block_shrink4": (n*q+2)/(n+4), "half_neutral": (q+HALF)/2, "neutral": HALF}
        if cat in prevalence[w]:
            check["earlier_category"] = prevalence[w][cat]
        saved_names = {"league": "window-all-league", "player_shrink": "window-all-player-shrink",
                       "defense_shrink": "window-all-defense-shrink", "combined_shrink": "window-all-combined-shrink"}
        for new, prior in saved_names.items():
            original = c.saved[prior][i][1]
            if original is not None:
                check[new] = rational(original)
        require(check == {k: probability(*v) for k, v in r["p"].items()}, "Confidence distribution disagreement")
        require(isclose(float(n), r["features"]["game_ess"], abs_tol=1e-12) and r["features"]["unique_donor_games"] == len(support),
                "Changed game-level dependence accounting")
        for k, value in check.items():
            supports[k] += 1
            if eligible(c.grades[i]):
                scores[k].append(binary_loss(value, int(c.sides[i] == "over")))
    return dict(cases=len(got), terms_with_common_support=len(c.common), distributions=dict(sorted(supports.items())),
                proper_scores={k: dict(n=len(v), brier=sum(t[0] for t in v) / len(v),
                                       infinite_log_loss=any(t[1] is None for t in v),
                                       log_loss=None if any(t[1] is None for t in v) else sum(t[1] for t in v)/len(v))
                               for k,v in sorted(scores.items())})


def donor_bank(offers, grades):
    groups = defaultdict(list)
    for o in offers:
        groups[o["season"], o["week"], o["game"], o["gsis"], o["category"]].append(o)
    bank = {}
    for key, group in groups.items():
        if not all(eligible(grades[o["case_id"]]) for o in group):
            continue
        fields = {(o["literal_provider"], grades[o["case_id"]]["actual"], o["role"], o["team"], o["opponent"], o["target_expected_snaps"]) for o in group}
        if len(fields) != 1:
            continue
        f, actual, role, team, _, snap = fields.pop()
        if f is None:
            continue
        lines = {o["line"] for o in group}
        bank[key] = (rational(f), rational(actual), role, team, None if snap is None else rational(snap), F(sum(actual > l for l in lines), len(lines)))
    return bank


def residual_laws(o, donors, prior):
    raw = o["literal_provider"]
    strict = [(k, v) for k, v in donors.items() if k[0] == o["season"] and k[1] < o["week"] and k[4] == o["category"]]
    n = len(strict)
    games = len({k[2] for k, _ in strict})
    support = dict(donors=n, games=games, local_n=0, local_games=0, personal_n=0)
    if n < 20 or games < 4 or raw is None:
        return {}, support
    f = rational(raw)
    gap = rational(o["line"]) - f
    magnitude = max(abs(f), 1)
    local = [(k,v) for k,v in strict if v[2] == o["role"] and v[4] is not None and o["target_expected_snaps"] is not None
             and abs(v[4]-rational(o["target_expected_snaps"])) <= 15 and magnitude/2 <= max(abs(v[0]),1) <= 2*magnitude]
    player = [(k,v) for k,v in strict if k[3] == o["gsis"]]
    support.update(local_n=len(local), local_games=len({k[2] for k,_ in local}), personal_n=len(player))
    def atoms(pairs):
        return [v[1] - v[0] for _,v in pairs]
    def hits(a):
        return sum((int(x > gap) + HALF * (x == gap) for x in a), F())
    all_e, le, pe = atoms(strict), atoms(local), atoms(player)
    a = (hits(all_e) + 1)/(n+2)
    l = (hits(le) + 16*a)/(len(le)+16)
    med = median(all_e)
    bw = max(HALF, median([abs(x-med) for x in all_e])/2)
    smooth = sum(min(F(1), max(F(0), (e + bw - gap)/(2*bw))) for e in all_e)
    raw_average = sum(all_e)/n
    local_average = (sum(le) + 16*raw_average)/(len(le)+16)
    small = F(1,4) + l/2
    out = {
        CP: (a, f+raw_average), LP: (l, f+local_average), LC: (small, f+local_average),
        PP: ((hits(pe)+8*l)/(len(pe)+8), f+(sum(pe)+8*local_average)/(len(pe)+8)),
        RP: ((smooth+1)/(n+2), f+med),
        "earlier-category-prevalence": ((sum(v[5] for _,v in strict)+1)/(n+2), None),
    }
    if prior is not None:
        out[BP] = ((3*small + prior)/4, f+local_average)
    return out, support


def residual_checks(c, folder):
    bank = donor_bank(c.offers.values(), c.grades)
    frozen = {}
    for d in rows(folder / "residual-donors.ndjson.gz"):
        key = (d["season"], d["week"], d["game"], d["person"].removeprefix("gsis:"), d["category"])
        require(key not in frozen, "Duplicate frozen provider donor")
        frozen[key] = (F(*d["raw"]), F(*d["actual"]), d["role"], d["team"], None if d["snaps"] is None else F(*d["snaps"]), F(*d["prevalence"]))
    require(frozen == bank, "Donor identity, role, residual or threshold prevalence changed")
    got = keyed(rows(folder/"residual-forecasts.ndjson.gz"), lambda x: x["case_id"])
    require(set(got) == set(c.offers), "Residual ledger lost original offers")
    # Outcome-blind sample: first three lexicographic IDs in every week/category and both
    # literal availability states. Distinct cells are enumerated before any outcome is read.
    samples = defaultdict(list)
    supports = Counter()
    counts = Counter()
    scores = defaultdict(list)
    for i in sorted(c.offers):
        o = c.offers[i]
        g = got[i]
        require(all(g[k] == o[k] for k in ("week","season","game","role","category","line","source_revision"))
                and g["person"] == "gsis:" + o["gsis"] and g["common78"] == (i in c.common), "Residual forecast join")
        cell = (o["week"],o["category"],o["literal_provider"] is not None)
        if len(samples[cell]) < 3:
            samples[cell].append(i)
        for name, law in g["laws"].items():
            if not name.startswith("s79-"):
                continue
            prob = probability(*law[:2])
            require(0 < prob < 1, "Invalid smoothed probability")
            supports[name] += 1
            if eligible(c.grades[i]):
                scores[name].append(binary_loss(prob, int(c.sides[i]=="over")))
    for group in samples.values():
        for i in group:
            o, g = c.offers[i], got[i]
            want, support = residual_laws(o,bank,c.over(i,"all-p075"))
            check = {m:(probability(*v[:2]), None if v[2] is None else F(*v[2])) for m,v in g["laws"].items()
                     if m.startswith("s79-") or m == "earlier-category-prevalence"}
            require(check == want and all(g[k] == v for k,v in support.items()), "Earlier residual law differs")
            counts.update(want.keys())
    return dict(qualified_unique_donors=len(frozen), all_case_keys=len(got), arithmetic_sample_cases=sum(map(len,samples.values())),
                sample="First three stable offer IDs per week/category/literal-point availability before inspecting grades",
                exact_distributions_recomputed=dict(sorted(counts.items())), support=dict(sorted(supports.items())),
                proper_scores={k: dict(n=len(v), brier=sum(t[0] for t in v)/len(v), log_loss=sum(t[1] for t in v)/len(v)) for k,v in sorted(scores.items())})


def residual_order_checks(c, folder, public):
    from .s79_qa import SCALES, ordered
    frozen = { (r["method"],r["mask"],r["week"],r["category"],r["side"]):r["members"] for r in rows(folder/"residual-rank-members.ndjson.gz") }
    groups = defaultdict(list)
    signed = {}
    for r in rows(folder/"residual-forecasts.ndjson.gz"):
        i = r["case_id"]
        o = c.offers[i]
        for m,(n,d,point) in r["laws"].items():
            if n is not None:
                over = probability(n,d)
                if over == HALF:
                    continue
                side="over" if over>HALF else "under"
                score=max(over,1-over)
            elif point is not None:
                gap=F(*point)-rational(o["line"])
                if not gap:
                    continue
                side="over" if gap>0 else "under"
                score=abs(rational(o["scaled_gap"])) if m=="saved-website" else abs(gap)/rational(SCALES[o["category"]])
            else:
                continue
            signed[m,i]=side
            for mask in (("own","common") if i in c.common and LC in r["laws"] else ("own",)):
                for cat in ("all",o["category"]):
                    for direction in (side,"mixed"):
                        groups[m,mask,o["week"],cat,direction].append((score,i,o["gsis"]))
    require(set(groups)==set(frozen),"Lost nonempty residual rank group")
    for k,items in groups.items():
        ranking = ordered(items)
        for oid, record in zip(ranking,frozen[k],strict=True):
            direction=signed[k[0],oid]
            state=c.sides[oid]
            mark=("win" if direction==state else "loss") if state in ("over","under") else state
            require(record==[oid,direction,mark],"Residual rank order, side or grade changed")
    summary=json.loads((public/"residual-ranks.json").read_bytes())
    require(summary["frozen_members_sha256"]==sha(folder/"residual-rank-members.ndjson.gz"),"Rank byte binding")
    for line in summary["rows"]:
        m, mask, cat, side, k=[line[n] for n in ("method","mask","category","side","capacity")]
        counts=Counter()
        for week in range(5,13):
            seq=frozen.get((m,mask,week,cat,side),[])[:k]
            counts.update(v[2] for v in seq)
            counts["unfilled"]+=k-len(seq)
            counts["all_hit_lists"]+=int(len(seq)==k and all(v[2]=="win" for v in seq))
        for field,name in (("all_hit_lists","all_hit_lists"),("win","wins"),("loss","losses"),("dnp","dnp"),
                           ("push","pushes"),("unknown","unknown"),("unfilled","unfilled")):
            require(counts[field]==line[name],"Wrong residual rank capacity or tally")
    return dict(rational_nonempty_orders=len(frozen),pooled_capacity_aggregates=len(summary["rows"]))


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--public",type=Path,required=True)
    for name in ("archive","mixtures","private","out"):
        a.add_argument("--"+name,required=True,type=Path)
    args=a.parse_args()
    c=Cohort(args.archive,args.mixtures)
    result=dict(residual_ranks=residual_order_checks(c,args.private/"residual",args.public),confidence=confidence_checks(c,args.private/"confidence"),residual=residual_checks(c,args.private/"residual"),
                frozen_sha256={n:sha(args.private/p) for n,p in [("confidence","confidence/forecasts.ndjson.gz"),("residual","residual/residual-forecasts.ndjson.gz"),("donors","residual/residual-donors.ndjson.gz")]},
                review="Codex independent reference. All retrospective. The private ZIP supports recipient replay.")
    args.out.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
