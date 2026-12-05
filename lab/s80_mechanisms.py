"""Attribute both-side changes using already frozen paired orders. No candidate is reselected."""
import argparse
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from .s77_windows import ROOT, digest, encode, gz_records, put
from .s79_margin import KEY, workload
from .s79_residual import read_donors
from .s79_selection_scores import GRADES, outcome
from .selection_policy import PICK_LIMITS

REG = ROOT / "reports/section80/mechanism-registration.json"
METHODS = ("raw-provider", "half-classic", "contracted-residual")
SIDES = ("over", "under")
CAPS = (6, 12)
COMPONENTS = ("raw_margin", "half_increment", "full_increment", "actual_minus_full", "actual_margin")
POINT_ERRORS = ("raw_error", "half_error", "full_error", "raw_abs_error", "half_abs_error", "full_abs_error")
PHASES = ("reference", "fixed_ranking", "complete_policy")


def frac(value):
    return None if value is None else Fraction(str(value))


def signed_components(side, line, raw, half, full, actual):
    """Use exact decimal source values; signed forecast error here is actual minus forecast."""
    if side not in SIDES:
        raise ValueError("Missing or invalid fixed side")
    if None in (line, raw, half, full, actual):
        return None
    s = 1 if side == "over" else -1
    line, raw, half, full, actual = map(frac, (line, raw, half, full, actual))
    parts = [s*(raw-line), s*(half-raw), s*(full-half), s*(actual-full), s*(actual-line)]
    if sum(parts[:4]) != parts[4]:
        raise ValueError("Signed telescoping margin mismatch")
    errors = [s*(actual-pt) for pt in (raw, half, full)]
    return dict(zip((*COMPONENTS, *POINT_ERRORS), (*parts, *errors, *map(abs,errors)), strict=True))


def earlier_dispersion(donors, season, week, category):
    buf = [d for d in donors if d.season == season and d.week < week and d.category == category]
    if len({(d.game,d.person) for d in buf}) != len(buf):
        raise ValueError("Duplicate historical athlete-game residual")
    games = len({d.game for d in buf})
    if games < 4 or len(buf) < 20:
        return len(buf), games, None, None
    center = sum(d.error for d in buf) / len(buf)
    mad = sum(abs(d.error-center) for d in buf) / len(buf)
    return len(buf), games, center, mad


def signed_wins(members, labels, side):
    if len(set(members)) != len(members):
        raise ValueError("Duplicate offer in frozen list")
    return sum(labels[cid]["statistical_side"] == side for cid in members)


def counts(members, labels, side):
    marks = Counter(outcome(labels[cid]["statistical_side"], side) for cid in members)
    return dict(filled=len(members), **{k:marks[k] for k in GRADES})


def pair_overlap(left, right, labels, side):
    """Cancel the same offers before assigning exclusive unknowns to opposite bounds."""
    L, R = set(left), set(right)
    shared = counts(sorted(L & R), labels, side)
    lost = counts(sorted(L - R), labels, side)
    gained = counts(sorted(R - L), labels, side)
    delta = gained["wins"] - lost["wins"]
    if delta != signed_wins(right,labels,side)-signed_wins(left,labels,side):
        raise ValueError("Unexplained membership displacement")
    return {"shared":shared, "departing":lost, "entering":gained, "delta":delta,
            "lower":delta-lost["unknown"], "upper":delta+gained["unknown"]}


def verify_offers(offers, labels, native):
    if set(offers) != set(labels):
        raise ValueError("Original S78 grade and offer populations differ")
    for cid,n in native.items():
        r = offers[cid]
        a = (n["week"], n["event"], n["player"], n["category"], n["book"], n["line"], n["position"])
        b = tuple(r[k] for k in ("week","event","player","category","book","line","role"))
        if a != b or n["literal"] != r["literal_provider"] or n["half"] != r["half"]:
            raise ValueError("Native source identity/point differs from original offer")
        g = labels[cid]
        if g["actual"] is not None:
            actual, line = frac(g["actual"]), frac(r["line"])
            expected = "over" if actual > line else "under" if actual < line else "push"
            if expected != g["statistical_side"]:
                raise ValueError("Final actual and statistical side disagree")


def native_checks(offers, labels, original_orders, native_meta):
    """Check original positions independently on the archived offer index, including source ties."""
    prop_lists = defaultdict(dict)
    for cid, r in offers.items():
        if r["website_side"] is not None:
            ranks = prop_lists[r["week"],r["website_side"]]
            if r["website_rank"] in ranks:
                raise ValueError("Duplicate original rank")
            ranks[r["website_rank"]] = cid
    receipts = {(w["week"],side):cids for w in native_meta["weeks"] for side,cids in w["original_order"].items()}
    replay = {(r["week"],r["side"]):r["members"] for r in original_orders if r["method"] == "issued-full"}
    if set(prop_lists) != set(receipts) or set(replay) != set(receipts):
        raise ValueError("Missing original selection list")
    for k, o in prop_lists.items():
        if sorted(o) != list(range(1,13)) or [o[i] for i in range(1,13)] != replay[k] or replay[k] != receipts[k]:
            raise ValueError("Reconstructed original membership/order disagrees")
    out = []
    for start in (5,6,9):
        for side in SIDES:
            for cap in CAPS:
                rows = [cids[:cap] for (w,s), cids in sorted(replay.items()) if w>=start and s==side]
                aggregate = [cid for row in rows for cid in row]
                out.append(dict(window=f"W{start}–12", side=side, capacity=cap, lists=len(rows),
                                requested=len(rows)*cap, all_hit=sum(signed_wins(r,labels,side) == cap for r in rows),
                                **counts(aggregate, labels, side)))
    return out


def trace_case(cid, side, offers, labels, native, history, prior):
    r, n, g = offers[cid], native[cid], labels[cid]
    observed = g["actual"]
    parts = signed_components(side,n["line"],n["literal"],n["half"],n["issued"],observed)
    count, games, center, mad = prior[r["season"],r["week"],r["category"]]
    scale = frac(PICK_LIMITS[r["category"]][0])
    raw, line, pt = map(frac, (n["literal"], n["line"], n["issued"]))
    multiplier = 1 if side == "over" else -1
    raw_margin = None if raw is None else multiplier*(raw-line)
    def direction(x):
        return "missing" if x is None else "tie" if x == line else "over" if x>line else "under"
    return dict(case_id=cid, game=r["game"], week=r["week"], athlete=r["player"], category=r["category"],
                position=r["role"], source=r["source_revision"], grade_source=g["source_revision"],
                side=side, state=outcome(g["statistical_side"],side), scale=scale,
                raw_direction=direction(raw), full_direction=direction(pt), earlier_expected_snaps=r["target_expected_snaps"],
                realized_usage=workload(r,g["statistical_side"],history), prior_n=count, prior_games=games,
                center=center, variability=mad, raw_error_surprise=(None if center is None or parts is None else
                               parts["raw_error"]-multiplier*center),
                cushion_band=("unavailable" if raw_margin is None or mad is None else "zero earlier dispersion" if mad==0 else
                              "raw margin <= 0" if raw_margin<=0 else "raw cushion <= 1 earlier MAD" if raw_margin<=mad else
                              "raw cushion > 1 earlier MAD"), parts=parts)


def aggregate_cases(rows, category):
    """Public signed native/category-scaled means. Hide averages from cells smaller than three."""
    available = [r for r in rows if r["parts"] is not None]
    states = Counter(r["state"] for r in rows)
    out = dict(filled=len(rows), known=states["wins"]+states["losses"]+states["push"],
               point_matched=len(available), players=len({r["athlete"] for r in rows}),
               games=len({r["game"] for r in rows}), weeks=len({r["week"] for r in rows}),
               **{k:states[k] for k in GRADES})
    def mean(items):
        return float(sum(items) / len(items)) if len(items)>=3 else None
    def scale(r):
        return r["scale"] if category == "all" else 1
    for field in (*COMPONENTS, *POINT_ERRORS):
        out[field] = mean([r["parts"][field]/scale(r) for r in available])
    prior = [r for r in rows if r["raw_error_surprise"] is not None]
    out["earlier_matched"] = len(prior)
    out["mean_raw_error_beyond_earlier_mean"] = mean([r["raw_error_surprise"]/scale(r) for r in prior])
    out["mean_earlier_dispersion"] = mean([r["variability"]/scale(r) for r in prior])
    out["direction_flip_raw_full"] = sum({r["raw_direction"],r["full_direction"]} == set(SIDES) for r in rows)
    return out


def sensitivity(left, right, side, labels, offers):
    # Each cluster is removed jointly from both lists; report signed confirmed win COUNTS.
    delta = signed_wins(right,labels,side)-signed_wins(left,labels,side)
    ans = {}
    for unit in ("game","week"):
        contributions = Counter()
        for weight, members in ((-1,left),(1,right)):
            for cid in members:
                contributions[offers[cid][unit]] += weight * (labels[cid]["statistical_side"]==side)
        delete = [delta-v for v in contributions.values()]
        ans[unit] = {"clusters":len(delete),"min":min(delete,default=None),"max":max(delete,default=None)}
    return ans


def record_json(value):
    if isinstance(value,Fraction):
        return str(value)
    raise TypeError(type(value))


def files(archive, evidence):
    # archive is the extracted Section 78 stage, evidence contains the Section 79 evidence.
    return {"offers":archive/"input/section77/retained/windows/offer-index.ndjson.gz",
            "history":archive/"input/section77/materials/section77/intake/history.ndjson.gz",
            "labels":archive/"evidence/mixtures/grade-join.ndjson.gz",
            "native_input":evidence/"selection/native-inputs.ndjson.gz",
            "native_meta":evidence/"selection/native-meta.json",
            "native_order":evidence/"selection/native-orders.ndjson.gz",
            "earlier_donors":evidence/"residual/residual-donors.ndjson.gz"}


def unique_index(rows, key):
    out = {}
    for r in rows:
        k = key(r)
        if k in out:
            raise ValueError("Duplicate record in frozen input")
        out[k] = r
    return out


def list_ids(record, side, native):
    out = []
    athletes = set()
    for cid, offered_side in record["members"]:
        if offered_side != side or cid not in native:
            raise ValueError("Missing or contrary frozen side / source identity")
        player = native[cid]["player"]
        if player in athletes:
            raise ValueError("Repeated athlete in frozen list")
        athletes.add(player)
        out.append(cid)
    return out


def add_strata(table, base, by_name, rows):
    for name in by_name:
        levels = defaultdict(list)
        for r in rows:
            levels[r[name]].append(r)
        for level, subset in sorted(levels.items()):
            grades = Counter(r["state"] for r in subset)
            table.append(dict(base,variable=name,level=level,filled=len(subset),**{k:grades[k] for k in GRADES}))


def membership_details(left, right, trace, side):
    """Describe identities at both offer and athlete level; no retrospective backfilling."""
    left_players = {trace[cid,side]["athlete"] for cid in left}
    right_players = {trace[cid,side]["athlete"] for cid in right}
    out = {}
    for tag, keep in (("departing",set(left)-set(right)), ("entering",set(right)-set(left))):
        alternate_players = right_players if tag=="departing" else left_players
        rows = [trace[cid,side] for cid in keep]
        out[tag+"_same_player_new_offer"] = sum(r["athlete"] in alternate_players for r in rows)
        out[tag+"_raw_contrary"] = sum(r["raw_direction"] in SIDES and r["raw_direction"]!=side for r in rows)
        out[tag+"_full_contrary"] = sum(r["full_direction"] in SIDES and r["full_direction"]!=side for r in rows)
    return out


def attribution(universes, orders, trace, labels, offers, native):
    bridges, overlaps, errors, strata, trace_records = [], [], [], [], []
    for method in METHODS:
        if not any(k[0] == method for k in universes):
            raise ValueError("Missing registered comparison "+method)
        weeks = sorted(w for m,w in universes if m == method)
        for side in SIDES:
            week_lists = {}
            for w in weeks:
                def get(scope, arm):
                    record = orders[method,w,side,scope,arm]
                    return list_ids(record,side,native)
                reference = get("complete-policy","website")
                if get("ranking-only","website") != reference:
                    raise ValueError("Paired Website ranking differs between comparison scopes")
                fixed = get("ranking-only","challenger")
                complete = get("complete-policy","challenger")
                for cid in [*reference, *fixed, *complete]:
                    if cid not in universes[method,w] or offers[cid]["week"]!=w:
                        raise ValueError("Selected outside pair-specific weekly board")
                week_lists[w] = (reference,fixed,complete)
            for cap in CAPS:
                grouped = {w:[l[:cap] for l in lists] for w,lists in week_lists.items()}
                grouped["all"] = [[cid for lists in week_lists.values() for cid in lists[i][:cap]] for i in range(3)]
                for period, (reference,fixed,complete) in grouped.items():
                    base = dict(method=method,side=side,capacity=cap,week=period)
                    wins = [signed_wins(l,labels,side) for l in (reference,fixed,complete)]
                    w0,w1,w2 = wins
                    bridges.append(dict(base, requested=cap*(len(weeks) if period=="all" else 1),reference_wins=w0,
                                        fixed_ranking_wins=w1,complete_policy_wins=w2,ranking_delta=w1-w0,
                                        side_policy_delta=w2-w1,total_delta=w2-w0))
                    for name, l, r in (("fixed_reordering",reference,fixed),("direction_gates_and_order",fixed,complete),
                                        ("complete_pair",reference,complete)):
                        delta = pair_overlap(l,r,labels,side)
                        # Athlete/offer switches are weekly even when the same player appears across weeks.
                        member_keys = ("departing_same_player_new_offer", "entering_same_player_new_offer",
                                       "departing_raw_contrary","entering_raw_contrary","departing_full_contrary","entering_full_contrary")
                        member_counts = Counter()
                        target_weeks = weeks if period=="all" else [period]
                        for w in target_weeks:
                            member_counts.update(membership_details([cid for cid in l if offers[cid]["week"]==w],
                                                                [cid for cid in r if offers[cid]["week"]==w],trace,side))
                        overlaps.append(dict(base,transition=name,**delta,**{k:member_counts[k] for k in member_keys},
                                             leave_one_out=sensitivity(l,r,side,labels,offers) if period=="all" else None))
                    if period!="all":
                        for stage, cids in zip(PHASES,(reference,fixed,complete),strict=True):
                            for rank,cid in enumerate(cids,1):
                                row = dict(base,stage=stage,rank=rank,**{k:v for k,v in trace[cid,side].items() if k not in base})
                                trace_records.append(json.loads(json.dumps(row,default=record_json)))
                        continue
                    for stage, cids in zip(PHASES,(reference,fixed,complete),strict=True):
                        stage_base = dict(base,stage=stage)
                        rows = [trace[cid,side] for cid in cids]
                        for cat in ("all",*sorted(PICK_LIMITS)):
                            portion = rows if cat == "all" else [r for r in rows if r["category"]==cat]
                            errors.append(dict(stage_base,category=cat,**aggregate_cases(portion,cat)))
                        add_strata(strata, stage_base, ("category","position","realized_usage","cushion_band"),rows)
    return dict(bridges=bridges,overlap=overlaps,error_components=errors,strata=strata), trace_records


def run(archive, evidence, policy, private, public):
    paths = files(archive,evidence)
    reg = json.loads(REG.read_bytes())
    locks = {k:digest(p) for k,p in paths.items()}
    if locks != reg["inputs"]:
        raise ValueError("Registered source identity differs")
    orders_path = policy/"orders.ndjson.gz"
    universe_path = policy/"universe.ndjson.gz"
    offers = unique_index((r for r in gz_records(paths["offers"]) if r["edition"]=="original_preslate"),
                          lambda r:r["case_id"])
    labels = unique_index(gz_records(paths["labels"]),lambda r:r["case_id"])
    native = unique_index((r for r in gz_records(paths["native_input"]) if r["case_id"] is not None),
                          lambda r:r["case_id"])
    verify_offers(offers,labels,native)
    native_meta = json.loads(paths["native_meta"].read_bytes())
    original = native_checks(offers,labels,gz_records(paths["native_order"]),native_meta)
    origin_counts = {(row["week"],side):len(ids) for row in native_meta["weeks"]
                     for side,ids in row["original_order"].items()}
    if set(origin_counts) != {(w,s) for w in range(5,13) for s in SIDES} or set(origin_counts.values()) != {12}:
        raise ValueError("Original issue cohort differs from the eight registered weekly pairs")
    history = defaultdict(set)
    for r in gz_records(paths["history"]):
        history[tuple(r[k] for k in KEY)].add((r["snaps"],r["appearance"]))
    donors = list(read_donors(paths["earlier_donors"]))
    orders = unique_index((r for r in gz_records(orders_path)
                           if r["comparison"] in METHODS and r["category"]=="all" and r["side"] in SIDES),
                          lambda r:tuple(r[k] for k in ("comparison","week","side","scope","arm")))
    board = unique_index((r for r in gz_records(universe_path) if r["comparison"] in METHODS),
                         lambda r:(r["comparison"],r["week"]))
    universes = {k:set(r["ids"]) for k,r in board.items()}
    if any(len(universes[k])!=len(r["ids"]) for k,r in board.items()):
        raise ValueError("Duplicate pair-board ID")
    prior = {}
    trace = {}
    for r in orders.values():
        side = r["side"]
        for cid,_ in r["members"]:
            if (cid,side) in trace:
                continue
            o = offers[cid]
            key = o["season"],o["week"],o["category"]
            if key not in prior:
                prior[key] = earlier_dispersion(donors,*key)
            trace[cid,side] = trace_case(cid,side,offers,labels,native,history,prior)
    result, private_rows = attribution(universes,orders,trace,labels,offers,native)
    ledger = private/"case-attribution.ndjson.gz"
    put(ledger,private_rows,immutable=True)
    result.update(id=reg["id"],registration_sha256=digest(REG), source_hashes=locks,
                  paired_input_hashes={"orders":digest(orders_path),"universe":digest(universe_path)},
                  private_sha256=digest(ledger),private_rows=len(private_rows),native=original,
                  native_verified_lists=len(origin_counts), native_verified_slots=sum(origin_counts.values()), source_offers=len(offers),
                  units="All-category signed means divide by each original Website category scale. Category means use native units. Signed errors are side*(actual - point) with side +1 for Over, -1 for Under. Means with fewer than three cases are private.",
                  qualification="Secondary development-exposed results, historical venue action and medical attribution unavailable. Fixed ranking uses Website's side pool. The move from fixed ranking to complete challenger may change direction, eligibility and order. Same cases, games and weeks recur across contrasts.")
    public.parent.mkdir(exist_ok=True,parents=True)
    public.write_bytes(encode(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    for key in ("archive","evidence","policy","private","public"):
        parser.add_argument("--"+key,type=Path,required=True)
    run(**vars(parser.parse_args()))
