"""Freeze pair-specific Section 80 historical populations and both-side selection orders."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from .s77_windows import CATS, ROOT, digest, encode, gz_records, put
from .s79_selection import WEEKS, write
from .s79_selection_native import producer
from .selection_policy import MIN_PPR, UNAVAILABLE

NATIVE = {"website": "issued", "raw-provider": "literal", "half-classic": "half"}
CONTROLS = {
    "player-only": "all-p100", "defense-only": "all-p000",
    "player75": "all-p075", "player50": "all-p050", "player25": "all-p025",
    "league": "window-all-league", "earlier-prevalence": "earlier-prevalence",
    "receptions-current": "carry-current", "receptions-prior": "carry-prior1",
    "session-C-raw-calibrated": "saved-c-0_cal", "session-C-full-calibrated": "saved-c-1_cal",
    "support-aware": "saved-support-aware-partially-identified-decimal",
}
RESIDUALS = {"local-residual": "s79-local-residual-v1", "contracted-residual": "s79-local-residual-half-v1"}
RANDOM = ("always-over", "always-under", "random-side-order")
COMPARISONS = ("raw-provider", "contracted-residual", "half-classic", "local-residual", *CONTROLS, *RANDOM)
CATEGORIES = ("all", *CATS)
SIDES = ("over", "under", "mixed")
SCOPES = ("complete-policy", "ranking-only")
LOCKS = {
    "offers": ("section78/package-work/stage/input/section77/retained/windows/offer-index.ndjson.gz", "b453d06dc6f08b8fb0a747aa6c09b52ee3cc6415772a7127f987572975783a8d"),
    "inputs": ("section79/selection/native-inputs.ndjson.gz", "06dbf99a010471b7051c12652bb0fc4bb360728675dd48ff53934e8853c031b7"),
    "meta": ("section79/selection/native-meta.json", "bcf52e80d90780a0410241526a21070cec5dbb3584e6f15f0f7b1a0d5fc28e97"),
    "candidates": ("section79/selection/candidate-rows.ndjson.gz", "b9b0eca16e3be77c92df643691de62a122163929004cdb3411371c9cffd2b289"),
    "residual": ("section79/residual/residual-forecasts.ndjson.gz", "229282e73b2a7452bf310da055ae2a28d4d9b3975857975088674079b17ca42e"),
    "mixtures": ("section78/mixtures/forecasts.ndjson.gz", "e938f34eef4c144c09efa208d3a08ab6db03ec7477be95254c5c3a94570e6f77"),
    "exact": ("section78/mixtures/exact-scores.ndjson.gz", "8de7f9688cdb3a3347e881a49bcc36a6c892d4b7d9cf442b4f824239c8d92c83"),
    "grades": ("section78/mixtures/grade-join.ndjson.gz", "368e6f630500bc4877e2f18bd380a58cc91f0aa742755884ddc596217588f20d"),
}


REGISTRATIONS = {
    "registration.json": "8949fd5cb5e60aaab9adc6e0ae7705167d32d80bfef153a9553b29de19a3d41e",
    "policy-registration.json": "d6a6002fa971b41b74a1ba197b43d8f8a62116a643ce5e7b6ced6d995d5bbdca",
    "policy-statistical-sensitivity-registration.json": "2c532e0e5fb73f2f6092f099c97ad299866535fa309d1e645ec3c707d7823d30",
}


def verify_registration(registration, sensitivity):
    base = registration.parent
    names = list(REGISTRATIONS) if sensitivity else ["registration.json", "policy-registration.json"]
    expected = names[-1] if sensitivity else "registration.json"
    if registration.name != expected or any(digest(base / name) != REGISTRATIONS[name] for name in names):
        raise ValueError("Changed Section 80 registration or frame")


def locked(evidence, key):
    relative, expected = LOCKS[key]
    path = evidence / relative
    if digest(path) != expected:
        raise ValueError(f"Historical input changed: {key}")
    return path


def decimal(value):
    return Fraction(str(value))


@dataclass(frozen=True, slots=True)
class Value:
    point: Fraction | None = None
    probability: Fraction | None = None


def pre_direction(row):
    if row["injury"] in UNAVAILABLE or row["games_played"] < 2 or (row["snap_share"] or 0) < .5:
        return False
    if (row["projected_ppr"] or 0) < MIN_PPR[row["position"]] or row["raw"] is None:
        return False
    line = row["line"]
    return line >= row["min_line"] and (line <= 0 or .4 <= row["raw"] / line <= 2.5)


def half_line(line):
    return decimal(line).denominator == 2


def native_side(point, row):
    delta = point - row["line"]
    if abs(delta / row["scale"]) < .35:
        return None
    if delta > row["lean_margin"]:
        return "over"
    if delta < -row["lean_margin"]:
        return "under"
    return None


def own(method, value, row):
    if method in (*NATIVE, "support-aware"):
        return native_side(float(value.point), row)
    if method in RANDOM:
        if method != "random-side-order":
            return method.removeprefix("always-")
        return ("over", "under")[random_key(row) % 2]
    p = value.probability
    return "over" if p > Fraction(1, 2) else "under" if p < Fraction(1, 2) else None


def random_key(row):
    return int(sha256(("s80-random-side-order-v1/" + row["case_id"]).encode()).hexdigest(), 16)


def native_sorted(entries, point_key):
    """Source iteration, binary rounding and within-athlete replacement precede stable sorting."""
    best = {}
    for row, side in entries:
        athlete = row["athlete"]
        margin = (point_key(row) - row["line"]) / row["scale"]
        if athlete not in best or abs(margin) > abs(best[athlete][0]):
            best[athlete] = (round(margin, 2), row, side)
    return [(r, s) for _, r, s in sorted(best.values(), key=lambda entry: -abs(entry[0]))]


def ranking(method, pool, values, scope):
    if method == "website" or (method in NATIVE and scope == "complete-policy"):
        return native_sorted(pool, lambda r: r[NATIVE[method]])
    if method == "support-aware" and scope == "complete-policy":
        return native_sorted(pool, lambda r: float(values[r["case_id"]].point))
    groups = defaultdict(list)
    for r, side in pool:
        v = values[r["case_id"]]
        if method in (*NATIVE, "support-aware"):
            sign = 1 if side == "over" else -1
            score = sign * (v.point - decimal(r["line"])) / decimal(r["scale"])
        elif method in RANDOM:
            score = random_key(r)
        else:
            score = v.probability if side == "over" else 1 - v.probability
        groups[score].append((r, side))
    seen, ranked = set(), []
    for score in sorted(groups, reverse=True):
        tied = native_sorted(groups[score], lambda r: r["issued"])
        for r, side in tied:
            if r["athlete"] not in seen:
                seen.add(r["athlete"])
                ranked.append((r, side))
    return ranked


def load(evidence, *, statistical_sensitivity=False):
    offers = {}
    for r in gz_records(locked(evidence, "offers")):
        if r["edition"] != "original_preslate":
            continue
        if r["case_id"] in offers or r["period"] != "player_game":
            raise ValueError("Conflicting original terms")
        offers[r["case_id"]] = r
    supported = sorted(i for i, r in offers.items() if r["price_type"] == "Source multiplier")
    if sha256(encode(supported)).hexdigest() != "beaef2f2078780b614fe61ccd8b84c9a1a4d0d014f0a21026087a20b4fc3a065":
        raise ValueError("Two-sided option support mismatch")
    native = defaultdict(list)
    frame = defaultdict(list)
    for r in gz_records(locked(evidence, "inputs")):
        native[r["week"]].append(r)
        o = offers.get(r["case_id"])
        if not o or not half_line(r["line"]) or not pre_direction(r):
            continue
        if not statistical_sensitivity and o["price_type"] != "Source multiplier":
            continue
        check = ("week", "event", "player", "category", "book", "line")
        if (not o["primary"] or not o["slate_clock_qualified"] or r["position"] != o["role"]
                or any(r[k] != o[k] for k in check) or r["issued"] is None):
            raise ValueError("Unqualified original identity, origin or horizon")
        # A stable alias is part of the Section 77 frozen identity contract.
        frame[r["week"]].append(dict(r, athlete=o["gsis"] or o["player"], game=o["game"]))
    meta = json.loads(locked(evidence, "meta").read_bytes())
    from collections import Counter
    for week in meta["weeks"]:
        if producer(native[week["week"]], "issued-full", Counter()) != week["original_order"]:
            raise ValueError("Intact native full published order did not reproduce")
    ids = {r["case_id"] for rows in frame.values() for r in rows}
    if len(ids) != sum(map(len, frame.values())):
        raise ValueError("Duplicate native frame identity")
    values = defaultdict(dict)
    for rows in frame.values():
        for r in rows:
            i = r["case_id"]
            for m, key in NATIVE.items():
                if r[key] is not None:
                    values[m][i] = Value(point=decimal(r[key]))
            for m in RANDOM:
                values[m][i] = Value()
    reverse = {v:k for k,v in CONTROLS.items()}
    for r in gz_records(locked(evidence, "candidates")):
        i = r["case_id"]
        m = reverse.get(r["method"])
        if i not in ids or not m or (m.startswith("receptions-") and offers[i]["category"] != "rec"):
            continue
        if i in values[m]:
            raise ValueError("Duplicate saved method case")
        if r["p_over"] is None:
            values[m][i] = Value(point=decimal(r["point"]))
        else:
            confidence = Fraction(*r["score"])
            p = (1-confidence) if r["side"] == "under" else confidence
            if abs(float(p)-r["p_over"]) > 1e-12 or not 0 <= p <= 1:
                raise ValueError("Saved exact probability disagrees with frozen method")
            values[m][i] = Value(probability=p)
    # The fourth mixture was outside Section 79's candidate export. Recover its authenticated
    # exact numerator/denominator and frozen preferred direction from the Section 78 freeze.
    exact = {i:Fraction(n,d) for i,m,n,d in gz_records(locked(evidence,"exact")) if i in ids and m=="all-p025"}
    for i,m,_,p,_,_,side,_ in gz_records(locked(evidence,"mixtures")):
        if i not in ids or m != "all-p025" or p is None:
            continue
        score = exact.get(i, Fraction(1,2))
        prob = 1-score if side=="under" else score
        if abs(float(prob)-p) > 1e-12:
            raise ValueError("Source 25 percent player comparator disagrees with exact score")
        values["player25"][i] = Value(probability=prob)
    for r in gz_records(locked(evidence, "residual")):
        i = r["case_id"]
        if i not in ids:
            continue
        o=offers[i]
        if (r["game"],r["category"],r["week"],r["line"],r["source_revision"]) != tuple(o[k] for k in ("game","category","week","line","source_revision")):
            raise ValueError("Residual came from a different term or origin")
        for m, src in RESIDUALS.items():
            if src in r["laws"]:
                n,d,_ = r["laws"][src]
                values[m][i] = Value(probability=Fraction(n,d))
    return frame, values


def freeze(evidence, out, registration, *, statistical_sensitivity=False):
    verify_registration(registration, statistical_sensitivity)
    frame, values = load(evidence, statistical_sensitivity=statistical_sensitivity)
    comparisons = COMPARISONS[:4] if statistical_sensitivity else COMPARISONS
    universes, orders = [], []
    for week in WEEKS:
        rows = frame[week]
        for comparison in comparisons:
            pair = [r for r in rows if r["case_id"] in values[comparison]]
            universe = dict(week=week, comparison=comparison, source_ids=[r["case_id"] for r in rows],
                            ids=[r["case_id"] for r in pair])
            universes.append(universe)
            for scope in SCOPES:
                for arm, method in (("website","website"),("challenger",comparison)):
                    grouped = defaultdict(list)
                    disagrees = set()
                    abstains = set()
                    for r in pair:
                        i = r["case_id"]
                        preferred = own(method, values[method][i], r)
                        fixed = own("website", values["website"][i], r)
                        side = fixed if scope == "ranking-only" else preferred
                        if preferred is None:
                            abstains.add(i)
                        if side is None:
                            continue
                        if preferred is not None and preferred != side:
                            disagrees.add(i)
                        for cat in ("all",r["category"]):
                            for key in ("mixed",side):
                                grouped[cat,key].append((r,side))
                    for cat in CATEGORIES:
                        shared = sum(cat in ("all",r["category"]) for r in pair)
                        source = sum(cat in ("all",r["category"]) for r in rows)
                        category_abstentions = sum(r["case_id"] in abstains and cat in ("all",r["category"]) for r in pair)
                        for side in SIDES:
                            pool = grouped[cat,side]
                            ranked = ranking(method, pool, values[method], scope)
                            chosen = [[r["case_id"],s] for r,s in ranked[:20]]
                            orders.append(dict(week=week,comparison=comparison,scope=scope,arm=arm,
                                category=cat,side=side,source_eligible=source,joint_supported=shared,
                                side_pool=len(pool),athlete_capacity=len(ranked),own_abstained=category_abstentions,
                                disagreement=sum(r["case_id"] in disagrees for r,_ in pool),
                                preference_abstained=sum(r["case_id"] in abstains for r,_ in pool),
                                members=chosen))
    put(out/"universe.ndjson.gz", universes, immutable=True)
    put(out/"orders.ndjson.gz", orders, immutable=True)
    source_cases = [dict(case_id=r["case_id"], game=r["game"],athlete=r["athlete"],week=r["week"],category=r["category"])
                    for week in WEEKS for r in frame[week]]
    put(out/"case-identity.ndjson.gz", source_cases, immutable=True)
    freeze_info = dict(registration=digest(registration), sources={k:v[1] for k,v in LOCKS.items() if k!="grades"},
                       outputs={k:digest(out/(k+".ndjson.gz")) for k in ("universe","orders","case-identity")},
                       weeks=list(WEEKS), source_native_orders_reconstructed=16, eligible=len(source_cases))
    if statistical_sensitivity:
        freeze_info["statistical_sensitivity"] = True
    write(out/"freeze.json", freeze_info)


if __name__ == "__main__":
    p=argparse.ArgumentParser(__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--registration",type=Path,default=ROOT/"reports/section80/registration.json")
    p.add_argument("--statistical-sensitivity", action="store_true")
    a=p.parse_args()
    freeze(a.evidence,a.out,a.registration,statistical_sensitivity=a.statistical_sensitivity)
