"""Replay the registered Website forecast × ranking comparisons without fitting a model."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from statistics import median

from .s77_windows import CATS, ROOT, digest, encode, gz_records, put
from .s78_mixtures import NATIVE, SUPPORT, WEEKS, offer_rows
from .selection_policy import PICK_LIMITS

REG = ROOT / "reports/section79/selection-registration.json"
REG_SHA = "18cc932d4d87d3d27df142a4259a103e4a0c7b808ac95bd528e1440f3ca1fdad"
S78_MANIFEST = "8eaf9be01ada45036bf36aa2c82bdd11e6dbb6f4e3ae1a43cf18dda1f8b43a56"
CAPS = (1, 2, 3, 4, 5, 6, 10, 12, 20)
SIDES = ("over", "under", "mixed")
WEBSITE = "saved-website-decimal"
RAW = "saved-raw-decimal"
GATES = ("point-agreement", "C-agreement", "window-agreement", "snap-stability",
         "prior-agreement", "support-agreement")
POINTS = ("saved-website", "saved-raw", "saved-half", "saved-full")
EMPIRICAL = ("all-p075", "all-p050", "all-p100", "all-p000", "c08-p075")
SAVED = ("saved-c-0_cal", "saved-c-1_cal", "window-all-league")
CARRY = ("carry-current", "carry-prior1")


class LockedSources:
    def __init__(self, archive):
        self.archive = Path(archive)
        manifest = self.archive / "FILES.sha256.json"
        if digest(manifest) != S78_MANIFEST or digest(REG) != REG_SHA:
            raise ValueError("Input archive or preregistration identity changed")
        self.manifest = json.loads(manifest.read_bytes())
        self.used = {}

    def path(self, name):
        path = self.archive / name
        self.used[name] = digest(path)
        if self.used[name] != self.manifest[name]["sha256"]:
            raise ValueError(f"Section 78 archive file changed: {name}")
        return path

    def rows(self, name):
        return gz_records(self.path(name))


@dataclass(frozen=True, slots=True)
class Choice:
    side: str
    score: Fraction
    point: float | None = None
    p: float | None = None


def point_choices(point, line, scale):
    if point is None:
        return {}
    delta = Fraction(str(point)) - Fraction(str(line))
    side = "over" if delta > 0 else "under" if delta < 0 else "abstain"
    values = {"decimal": abs(delta) / Fraction(str(scale)), "unscaled": abs(delta)}
    if line:
        values["proportional"] = abs(delta) / abs(Fraction(str(line)))
    return {name: Choice(side, score, point) for name, score in values.items()}


def probability(p, point=None):
    side = "over" if 2*p > 1 else "under" if 2*p < 1 else "abstain"
    return Choice(side, max(p, 1 - p), point, float(p))


def exact_fraction(value, denominator):
    """Integer hits (or integer weighted hit counts) uniquely identify the archived rational."""
    numerator = round(value * denominator)
    result = Fraction(numerator, denominator)
    if abs(float(result) - value) > 1e-12:
        raise ValueError("Probability does not identify its registered hit count")
    return result


def earlier_prevalence(rows, labels):
    """Close target-week block before consuming its labels as retrospective historical data."""
    counts = defaultdict(Counter)
    result = {}
    for week in WEEKS:
        seen = {}
        for r in rows:
            if r["week"] != week:
                continue
            key = r["category"], r["role"]
            c = counts[key]
            if sum(c.values()) >= 3:
                result[r["case_id"]] = probability(Fraction(c["over"] + 1, sum(c.values()) + 2))
            outcome = labels[r["case_id"]]["statistical_side"]
            if outcome in ("over", "under"):
                term = r["game"], r["gsis"] or r["player"], key, r["line"]
                if seen.setdefault(term, outcome) != outcome:
                    raise ValueError("Duplicate term with conflicting grade")
        for (_, _, key, _), outcome in seen.items():
            counts[key][outcome] += 1
    return result


def create_features(source):
    src = "input/section77/retained/windows/offer-index.ndjson.gz"
    source.path(src)
    rows, offers = offer_rows(source.archive / "input/section77")
    by_id = {r["case_id"]: i for i, r in enumerate(rows)}
    for r, o in zip(rows, offers, strict=True):
        if len(o.athletes) != 1:
            raise ValueError("Unregistered multi-athlete term")
        r["athlete"] = o.athletes[0]
    methods = defaultdict(dict)
    available = defaultdict(set)
    mask_source = set()
    closed = {}
    for cid, name, point, p, _, _, side, _ in source.rows("evidence/mixtures/forecasts.ndjson.gz"):
        i = by_id[cid]
        if point is None and p is None:
            continue
        if name in (*EMPIRICAL, *POINTS):
            available[name].add(i)
        r = rows[i]
        if name in POINTS or name == SUPPORT:
            for suffix, value in point_choices(point, r["line"], PICK_LIMITS[r["category"]][0]).items():
                if name != SUPPORT or suffix == "decimal":
                    methods[name + "-" + suffix][i] = value
        if name in SAVED:
            methods[name][i] = probability(Fraction(str(p)), point)
        if name in EMPIRICAL:
            closed[i, name] = (side, point, p)
    for cid, name, n, d in source.rows("evidence/mixtures/exact-scores.ndjson.gz"):
        if name not in EMPIRICAL:
            continue
        i = by_id[cid]
        side, pt, p = closed.pop((i, name))
        confidence = Fraction(n, d)
        exact = confidence if side == "over" else 1-confidence
        if abs(float(exact) - p) > 1e-12:
            raise ValueError("Saved probability and exact score disagree")
        methods[name][i] = probability(exact, pt)
    for (i, name), (side, pt, p) in closed.items():
        if side != "abstain" or abs(p - 0.5) > 1e-12:
            raise ValueError("Missing exact probability ranking score")
        methods[name][i] = probability(Fraction(1,2), pt)
    for r in source.rows("evidence/carryover/forecasts.ndjson.gz"):
        if r["frame"] != "original_external":
            continue
        i = by_id[r["id"]]
        original = rows[i]
        if (r["week"], r["line"], r["game"], r["category"]) != tuple(original[k] for k in ("week","line","game","category")):
            raise ValueError("Carryover source identity mismatch")
        current, previous = r["counts"][:2]
        for source_name, name, denominator in (("current", CARRY[0], current),
                                                ("shrink4_1", CARRY[1], (current + 4) * previous)):
            if source_name in r["predictions"]:
                point, prob, _ = r["predictions"][source_name]
                methods[name][i] = probability(exact_fraction(prob, denominator), point)
    history = defaultdict(list)
    for h in source.rows("input/section77/materials/section77/intake/history.ndjson.gz"):
        if h["season"] == 2026:
            history[h["gsis"],h["team"],h["role"]].append((h["week"],h["game"],h["snaps"]))
    for vals in history.values():
        vals.sort()
    for i, r in enumerate(rows):
        if r["price_type"] == "Source multiplier":
            mask_source.add(i)
        if r["website_side"]:
            methods[NATIVE][i] = Choice(r["website_side"], Fraction(-r["website_rank"]))
        m = methods[WEBSITE].get(i)
        if not m or m.side == "abstain":
            continue
        checks = [
            tuple(x + "-decimal" for x in POINTS[1:]),
            ("saved-c-0_cal",), ("all-p075","c08-p075"), (), (CARRY[1],), (SUPPORT+"-decimal",)
        ]
        snaps = [s for w, _, s in history[r["gsis"],r["team"],r["role"]] if w < r["week"]][-3:]
        for gate, group in zip(GATES, checks, strict=True):
            if gate == "snap-stability":
                accepted = (len(snaps)==3 and None not in snaps and median(snaps)>=15 and max(snaps)-min(snaps)<=15)
            else:
                accepted = all(i in methods[name] and methods[name][i].side == m.side for name in group)
            if accepted:
                methods["gate-"+gate][i] = m
    # The saved native lists represent outside-frame and empty ranks by their actual original index.
    # Newly reconstructed score orders below always use case identity as the final tie breaker.
    common = available["all-p100"] & available["all-p000"] & available["saved-raw"]
    side_contract = json.loads((ROOT / "reports/section78/mixtures-side-support-registration.json").read_bytes())
    side_hash = hashlib.sha256(encode(sorted(rows[i]["case_id"] for i in mask_source))).hexdigest()
    if side_hash != side_contract["qualified_sorted_id_sha256"]:
        raise ValueError("Source option availability differs from authenticated price-free commitment")
    return rows, methods, {"own":set(range(len(rows))), "common-all":common,
                           "source-multipliers":common & mask_source}


def unique_order(ranked, rows, limit=20):
    ordered, players = [], set()
    for i in ranked:
        athlete = rows[i]["athlete"]
        if athlete not in players:
            ordered.append(i)
            players.add(athlete)
            if len(ordered) == limit:
                break
    return ordered


def all_orders(rows, methods, masks):
    categories = ("all", *CATS)
    for method, forecasts in sorted(methods.items()):
        chosen_masks = {k:v for k,v in masks.items() if k != "source-multipliers" or method in (WEBSITE, RAW, *CARRY)}
        if method != NATIVE:
            chosen_masks["paired:" + method] = masks["common-all"] & forecasts.keys() & methods[WEBSITE].keys()
        else:
            chosen_masks = {"own":masks["own"]}
        for mask, inds in chosen_masks.items():
            for arm in ([method, WEBSITE] if mask.startswith("paired:") and method != WEBSITE else [method]):
                pool = methods[arm]
                ranks = sorted((i for i in inds if i in pool and pool[i].side != "abstain"),
                               key=lambda i: (-pool[i].score, rows[i]["case_id"]))
                subsets = defaultdict(list)
                for i in ranks:
                    r = rows[i]
                    for side in (pool[i].side, "mixed"):
                        for cat in ("all", r["category"]):
                            subsets[r["week"],cat,side].append(i)
                for week in WEEKS:
                    for cat in (("all",) if mask.startswith("paired:") else categories):
                        for side in SIDES:
                            if side == "mixed" and arm == NATIVE:
                                continue
                            ordered = unique_order(subsets[week,cat,side], rows)
                            yield dict(method=arm, mask=mask, week=week, category=cat, side=side,
                                       members=[rows[i]["case_id"] for i in ordered],
                                       original_positions=[rows[i]["website_rank"] for i in ordered] if arm == NATIVE else None)


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode(obj))


def run(archive, out, public):
    from .s79_selection_scores import score
    source = LockedSources(archive)
    rows, methods, masks = create_features(source)
    # Old outcomes enter only for an explicitly earlier-week baseline. Exact primary ordering has
    # already been constructed from the retained input scores, before any Section 79 grading.
    labels = {r["case_id"]:r for r in source.rows("evidence/mixtures/grade-join.ndjson.gz")}
    if set(labels) != {r["case_id"] for r in rows}:
        raise ValueError("Label population differs")
    prevalence = earlier_prevalence(rows, labels)
    methods["earlier-prevalence"] = {i:prevalence[r["case_id"]] for i,r in enumerate(rows) if r["case_id"] in prevalence}
    frozen = list(all_orders(rows, methods, masks))
    for rec in source.rows("evidence/mixtures/ranks.ndjson.gz"):
        if rec["method"] == "saved-website" and rec["mask"] in ("own","common-all"):
            frozen.append({**rec, "method":"saved-website-frozen", "original_positions":None})
    put(out / "orders.ndjson.gz", frozen, immutable=True)
    put(out / "candidate-rows.ndjson.gz", (
        dict(case_id=rows[i]["case_id"],method=m,side=v.side,score=[v.score.numerator,v.score.denominator],
             point=v.point,p_over=v.p) for m in sorted(methods) for i,v in sorted(methods[m].items())
    ), immutable=True)
    write(out / "freeze.json", dict(registration=REG_SHA, manifest=S78_MANIFEST, sources=source.used,
          orders=digest(out/"orders.ndjson.gz"), forecasts=digest(out/"candidate-rows.ndjson.gz"),
          common_all=len(masks["common-all"]), common_source_multipliers=len(masks["source-multipliers"])))
    score(rows, labels, methods, masks, frozen, out, public)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="Extracted original Section 78 archive root")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--public", type=Path, required=True)
    args = parser.parse_args()
    run(args.archive, args.out, args.public)
