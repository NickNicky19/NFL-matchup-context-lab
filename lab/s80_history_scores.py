"""Grade frozen Section 80 history order prefixes and compare masks on their shared weeks."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
import gzip
from itertools import groupby
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from . import s77_windows as w
from . import s80_history as h

GROUP = ("clock", "contrast", "window", "ref", "mask")
INPUT_GRADE = "labels.ndjson.gz"


def grade_selection(forecast_id, side, cases, labels):
    r = labels[forecast_id]
    if r["state"] == "statistical DNP":
        return "dnp"
    if not r["offensive_appearance"] or not w.number(r["actual"]):
        return "unknown"
    delta = r["actual"] - cases[forecast_id]["line"]
    if not delta:
        return "pushes"
    return "wins" if (delta > 0) == (side == "over") else "losses"


def divide(a, b):
    return a / b if b else None


def counts(orders, cap, cases, labels):
    qty = Counter()
    players, games, weeks, active_weeks = set(), set(), [], []
    week_wins, game_wins, poolgames = {}, Counter(), set()
    for r in orders:
        week = r["week"]
        weeks.append(week)
        if r["supported"]:
            active_weeks.append(week)
        slots = r["selection"][:cap]
        states = [grade_selection(cid, side, cases, labels) for cid, side in slots]
        qty.update(states)
        for (cid, _), state in zip(slots,states):
            c = cases[cid]
            games.add(c["game"])
            players.add(c["gsis"])
            poolgames.add(c["game"])
            game_wins[c["game"]] += int(state == "wins")
        week_wins[week] = states.count("wins")
        qty.update(eligible=r["eligible"], supported=r["supported"], tied=r["tied"],
                   directed=r["directed"], filled=len(states), requested=cap,
                   fully_graded=int(len(states)==cap and all(x in ("wins","losses","pushes") for x in states)),
                   all_hit=int(states.count("wins") == cap))
    fields = ("eligible","supported","tied","directed","filled","requested","wins","losses","dnp",
              "unknown","pushes","fully_graded","all_hit")
    result = {k: qty[k] for k in fields}
    decided = qty["wins"] + qty["losses"]
    result.update(
        weeks=sorted(set(weeks)), support_weeks=sorted(set(active_weeks)),
        players=len(players), games=len(games), scheduled_weeks=len(weeks),
        unsupported=qty["eligible"]-qty["supported"],
        abstentions=qty["eligible"]-qty["supported"]+qty["tied"],
        unfilled=qty["requested"]-qty["filled"],
        forecast_coverage=divide(qty["supported"],qty["eligible"]),
        outcome_coverage=divide(decided+qty["pushes"],qty["filled"]),
        correct_per_slot=divide(qty["wins"],qty["requested"]),
        decided_accuracy=divide(qty["wins"],decided),
        possible_correct_per_slot=divide(qty["wins"]+qty["unknown"],qty["requested"]),
    )
    return result, (week_wins, game_wins, poolgames)


def paired_intervals(left, right, cap, seed=807):
    lw, lg, lp = left
    rw, rg, rp = right
    if set(lw) != set(rw):
        raise ValueError("A paired comparison changed its scheduled weeks")
    result = {}
    total = cap * len(lw)
    for name, groups, a, b in (("week",sorted(lw),lw,rw),("game",sorted(lp | rp),lg,rg)):
        if len(groups) < 2:
            result[name+"_interval"] = None
            continue
        deltas = np.array([a.get(key,0) - b.get(key,0) for key in groups])
        rng = np.random.default_rng(seed)
        totals = rng.choice(deltas, (5000,len(deltas)),replace=True).sum(axis=1) / total
        result[name+"_interval"] = np.quantile(totals,[0.025,0.975]).tolist()
    return result


@contextmanager
def stream(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            with gzip.GzipFile(fileobj=f,filename="",mode="wb",mtime=0,compresslevel=3) as out:
                yield lambda row: out.write(w.encode(row))
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    os.replace(tmp,path)


def verify_prior_orders(evidence, prior, cases, labels):
    path = h.checked(evidence / "section79/selection/carry-shared-orders.ndjson.gz", prior["private_orders"])
    original = {}
    for row in w.gz_records(path):
        if row["side"] == "mixed":
            continue
        k = row["method"], row["category"], row["side"], row["week"]
        if k in original or len(row["members"]) != len(set(row["members"])):
            raise ValueError("Duplicate prior-season order")
        original[k] = row["members"]
    count = 0
    for panel in prior["carryover"]:
        category, side, cap = (panel[k] for k in ("category", "side", "capacity"))
        if side == "mixed":
            continue
        for method, report in panel["methods"].items():
            wins_by_week, total = [], Counter()
            for wk in h.WEEKS:
                ids = original[method, category, side, wk][:cap]
                outcomes = [grade_selection(cid, side, cases, labels) for cid in ids]
                total.update(outcomes)
                wins_by_week.append(outcomes.count("wins"))
            known = dict(wins=total["wins"],losses=total["losses"],push=total["pushes"],
                         statistical_dnp=total["dnp"],unknown=total["unknown"],
                         selected=sum(total.values()), unfilled=len(h.WEEKS)*cap-sum(total.values()),
                         all_hit=wins_by_week.count(cap))
            if known != report:
                raise ValueError("Prior-season grades differ from locked Section 79 evidence")
            count += 1
    return count


def grade(evidence, owner, public):
    locks = h.config()
    receipt = json.loads((owner/"pregrade.json").read_bytes())
    if receipt["registration"] != h.REG_SHA or receipt["sources"] != locks:
        raise ValueError("Changed pregrade receipt")
    orders = h.checked(owner/"window-orders.ndjson.gz",receipt["orders"])
    h.checked(owner/"exact-window-masses.ndjson.gz",receipt["exact_masses"])
    index = h.revision_rows(evidence/"section78/grid/index.ndjson.gz",locks)
    cases = {r["offer_id"]:r for r in index}
    labels_list = h.revision_rows(evidence/"section77/intake"/INPUT_GRADE,locks)
    labels = {r["offer_id"]:r for r in labels_list}
    if set(cases) != set(labels) or len(cases) != len(index) or len(labels) != len(labels_list):
        raise ValueError("Offer and grade identity sets disagree")
    prior = json.loads(h.checked(w.ROOT/"reports/section79/selection-context.json",
                                 locks["s79_prior_season_selection_context"]).read_bytes())
    prior_checked = verify_prior_orders(evidence, prior, cases, labels)
    public.mkdir(parents=True,exist_ok=True)
    site_rows, highlights, avail = [], [], {}
    names = ("panels","weekly","matched")
    totals = Counter()
    with ExitStack() as stack:
        emitters = {n:stack.enter_context(stream(public/f"history-{n}.ndjson.gz")) for n in names}

        def emit(name,row):
            totals[name]+=1
            emitters[name](row)

        for key, group in groupby(w.gz_records(orders),key=lambda r:tuple(r[k] for k in GROUP)):
            header = dict(zip(GROUP,key))
            target, ref = header["window"],header["ref"]
            strata = defaultdict(list)
            for row in group:
                strata[row["arm"],row["category"],row["side"]].append(row)
            for category in h.CATEGORIES:
                for side in h.SIDES:
                    arms = [target] if ref is None else [target,ref]
                    if not strata[arms[0],category,side]:
                        continue
                    for cap in h.CAPS:
                        outcomes, blocks = [], []
                        meta = dict(header,category=category,side=side,capacity=cap)
                        for arm in arms:
                            entries = strata[arm,category,side]
                            m,b = counts(entries,cap,cases,labels)
                            outcomes.append(m)
                            blocks.append(b)
                            if ref is not None:
                                continue
                            public_row = dict(meta,**m)
                            emit("panels",public_row)
                            for r in entries:
                                weekly,_ = counts([r],cap,cases,labels)
                                emit("weekly",dict(meta,week=r["week"],**weekly))
                            if category=="all" and side in ("over","under") and cap==6:
                                if header["mask"]=="retained-threshold":
                                    site_rows.append(public_row)
                                avail[header["clock"],target,header["mask"]]=m["weeks"]
                        if ref is not None:
                            a,b = outcomes
                            if (a["weeks"],a["supported"],a["requested"]) != (b["weeks"],b["supported"],b["requested"]):
                                raise ValueError("Matched populations and capacities differ")
                            pair = dict(meta, candidate=a, reference=b,
                                        difference_correct_per_slot=a["correct_per_slot"]-b["correct_per_slot"])
                            if category=="all" and cap==6:
                                pair.update(paired_intervals(*blocks,cap))
                                if side in ("over","under") and target==11 and ref==10:
                                    highlights.append(pair)
                            emit("matched",pair)
    for clock in h.CLOCKS:
        for n in h.WINDOWS:
            if (clock,n,"retained-threshold") in avail:
                continue
            for side in ("over","under"):
                empty,_=counts([],6,cases,labels)
                site_rows.append(dict(clock=clock,contrast="own",window=n,ref=None,mask="retained-threshold",
                                      side=side,category="all",capacity=6,**empty))
    prior_picks=[r for r in prior["carryover"] if r["category"] in ("all","rec") and
                 r["side"] in ("over","under") and r["capacity"]==6]
    summary = {
        "id":"s80-balanced-history-selection-readback-v1", "registration":h.REG_SHA,
        "evaluated_source_weeks":list(h.WEEKS), "archive_edition":"original_preslate",
        "status":"development-exposed retrospective statistical thresholds", "underlying_s78_designs":459,
        "registered_clocks":h.CLOCKS,"reported_equal_player_defense_windows":h.WINDOWS,
        "availability":[dict(clock=c,window=n,mask=mask,weeks=avail.get((c,n,mask),[]))
                        for c in h.CLOCKS for n in h.WINDOWS for mask in ("retained-threshold","reported-both-sides")],
        "metrics":"Requested slots accrue on weeks with at least one source-eligible joint board forecast. All categories and both sides on that board retain their requested capacity, including entirely unfilled lists. Unavailable slates are listed separately. eligible counts every underlying category offer in these origin weeks, supported is the joint or own available forecasts, tied denotes exact 0.50. Unknown grades can supply at most one further statistical win each. Statistical DNPs have no confirmed win or venue classification.",
        "intervals":"Exploratory unadjusted 95% bootstrap with 5000 draws and seed 807, fixed requested-slot denominator. Whole game blocks use the union of the two selections' contributing games, including losses. Whole week blocks span the joint board weeks. Fewer than two blocks is unsupported. No multiplicity-controlled superiority inference.",
        "outputs":{n:{"rows":totals[n],"sha256":w.digest(public/f"history-{n}.ndjson.gz")} for n in names},
        "private_order_sha256":receipt["orders"],"private_fraction_sha256":receipt["exact_masses"],
        "site_rows":site_rows, "w12_10_11":highlights, "prior_season_replay":prior_picks,
        "prior_season_source":"reports/section79/selection-context.json",
        "prior_season_orders_sha256":prior["private_orders"], "prior_season_method_panels_regraded":prior_checked,
        "unsupported_categories":["anytime_td","fpts"],
    }
    (public/"history-summary.json").write_bytes(w.encode(summary))
    return dict(public_files=summary["outputs"],summary_sha256=w.digest(public/"history-summary.json"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path)
    parser.add_argument("private",type=Path)
    parser.add_argument("public",type=Path)
    args=parser.parse_args()
    print(json.dumps(grade(args.evidence,args.private,args.public),sort_keys=True))
