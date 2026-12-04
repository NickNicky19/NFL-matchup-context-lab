"""Section 78 fixed exact-threshold mixture forecasts and outcome-blind ordered selections."""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np

from .s77_portfolios import Leg, build_tickets, parse_offer
from .s77_windows import (
    CATS,
    C_ARMS,
    POINT_ARMS,
    ROOT,
    digest,
    encode,
    gz_records,
    prob_side,
    put,
)
from .selection_policy import PICK_LIMITS

REG = ROOT / "reports/section78/mixtures-registration.json"
REG_SHA = "9addd783b137d07e4c260ea1a1815d3e1000518850b93bd5a7a765701953970c"
REG_REV = "ea469ebde1e1c08023643f6723400c042ac247a1"
WEEKS = tuple(range(5, 13))
WINDOWS = ("all", "c08")
WEIGHTS = (100, 75, 50, 25, 0)
CAPACITIES = (1, 3, 6, 10, 12, 20)
SIDES = ("over", "under", "mixed")
NATIVE = "original-website-selection"
NEUTRAL = "neutral-050"
SUPPORT = "saved-support-aware-partially-identified"
SAVED_C = tuple("saved-c-" + name for name in C_ARMS)
C_MIX = ("c-0_raw-half-personal75", "c-0_cal-half-personal75")
CATEGORY = ("all", *CATS)
DIMS = ("point", "p_over", "p_under", "p_push")
FROZEN = ("forecasts.ndjson.gz", "ranks.ndjson.gz", "tickets.ndjson.gz")
SIZES = (6, 6, 6, *([2] * 10))
POLS = ("U", "P3", "P3S2G1G4C6")


def registry():
    if digest(REG) != REG_SHA:
        raise ValueError("Section 78 mixture registration changed")
    return json.loads(REG.read_bytes())


def input_file(archive, file):
    path = archive / file
    if digest(path) != registry()["source_files"][file]:
        raise ValueError(f"Archive input changed: {file}")
    return path


def offer_rows(archive):
    records = list(
        gz_records(input_file(archive, "retained/windows/offer-index.ndjson.gz"))
    )
    rows = sorted(
        (r for r in records if r["edition"] == "original_preslate"),
        key=lambda r: r["case_id"],
    )
    if len({r["case_id"] for r in records}) != len(records):
        raise ValueError("duplicate offer identity")
    offers = []
    for i, r in enumerate(rows):
        offer, reason = parse_offer(i, r)
        if reason or offer.week not in WEEKS or r["season"] != 2026:
            raise ValueError(f"Unqualified original offer {reason}")
        offers.append(offer)
    return rows, offers


def law_id(w, wt):
    return f"{w}-p{wt:03d}"


def interior(a, b, wt):
    """Mix component means and class masses on the union of their common support."""
    if wt == 0:
        return b
    if wt == 100:
        return a
    if a is None or b is None:
        return None
    w = wt / 100
    return tuple(w * x + (1 - w) * y for x, y in zip(a, b, strict=True))


def window_controls(w):
    return tuple(
        f"window-{w}-{k}"
        for k in (
            "combined",
            "defense",
            "player-defense",
            "combined-realized",
            "combined-workload",
            "combined-agreement",
        )
    )


def control_ids():
    return (
        *POINT_ARMS,
        *SAVED_C,
        SUPPORT,
        NATIVE,
        NEUTRAL,
        "window-all-league",
        "window-all-player-shrink",
        "window-all-defense-shrink",
        "window-all-combined-shrink",
    )


def methods():
    return (
        *control_ids(),
        *C_MIX,
        *(
            m
            for w in WINDOWS
            for m in (*[law_id(w, wt) for wt in WEIGHTS], *window_controls(w))
        ),
    )


def checked_vec(row):
    if row is None or row["p_over"] is None:
        return None
    t = tuple(row[k] for k in DIMS)
    if (
        any(z is None or not np.isfinite(z) for z in t)
        or min(t[1:]) < -1e-12
        or abs(sum(t[1:]) - 1) > 1e-10
    ):
        raise ValueError("component law is incomplete")
    return t


def law_values(vector):
    if vector is None:
        return (None, None, None, None, "abstain", None)
    point, over, under, push = vector
    side = prob_side(over, under)
    return (
        point,
        over,
        under,
        push,
        side,
        max(over, under) if side != "abstain" else None,
    )


def single_forecasts(offer, arm, support):
    empty = law_values(None)
    result = {}
    for name in (*control_ids(), *(n for w in WINDOWS for n in window_controls(w))):
        if name in (NATIVE, NEUTRAL, SUPPORT):
            continue
        r = arm[name]
        result[name] = (*[r[k] for k in DIMS], r["direction"], r["rank_score"])
    for w in WINDOWS:
        personal = checked_vec(arm["window-" + w + "-player"])
        defense = checked_vec(arm["window-" + w + "-comparable"])
        for wt in WEIGHTS:
            result[law_id(w, wt)] = law_values(interior(personal, defense, wt))
        old = result["window-" + w + "-combined"]
        if result[law_id(w, 50)] != old:
            raise ValueError("equal mixture differs from registered Section 77")
    for name, source in zip(C_MIX, ("saved-c-0_raw", "saved-c-0_cal"), strict=True):
        personal = result[law_id("all", 75)]
        a = personal[:4] if personal[1] is not None else None
        result[name] = law_values(interior(a, checked_vec(arm[source]), 50))
    result[NEUTRAL] = (None, 0.5, 0.5, 0.0, "abstain", None)
    result[SUPPORT] = empty
    if support and support["point"] is not None:
        pt, side = support["point"], support["direction"]
        scale = PICK_LIMITS[offer["category"]][0]
        result[SUPPORT] = (
            pt,
            None,
            None,
            None,
            side,
            abs(pt - offer["line"]) / scale if side != "abstain" else None,
        )
    rank, side = offer["website_rank"], offer["website_side"]
    result[NATIVE] = (None, None, None, None, side, -float(rank)) if side else empty
    return result


def masks_for(name):
    if name == NATIVE:
        return ("own",)
    if name in (*C_MIX, *SAVED_C):
        return ("own", "common-c")
    if name.startswith("all-p") or name.startswith("window-all-"):
        return ("own", "common-all", "common-c")
    if name.startswith("c08-p") or name.startswith("window-c08-"):
        return ("own", "common-c08")
    return ("own", "common-all", "common-c08", "common-c")


def float_array(values):
    return np.asarray(values, dtype=float)


class Cube:
    def __init__(self, rows, offers):
        self.order_scores = {}
        self.exact_levels = {}
        self.rows = rows
        self.offers = offers
        self.by_id = {r["case_id"]: i for i, r in enumerate(rows)}
        self.names = methods()
        self.model_index = {n: j for j, n in enumerate(self.names)}
        self.shape = (len(rows), len(self.names))
        self.points = np.full(self.shape, np.nan)
        self.probs = np.full((*self.shape, 3), np.nan)
        self.score = np.full(self.shape, np.nan)
        self.sides = np.zeros(self.shape, dtype="int8")
        self.week = np.array([o.week for o in offers])
        self.cat = np.array([o.category for o in offers])
        self.line = float_array([o.line for o in offers])
        self.person = np.array([o.athletes[0] for o in offers])
        self.game = np.array([o.game for o in offers])
        self.ids = np.array([o.cid for o in offers])

    def set(self, i, name, v):
        j = self.model_index[name]
        self.points[i, j] = v[0]
        self.probs[i, j] = v[1:4]
        self.sides[i, j] = {"abstain": 0, "over": 1, "under": -1}[v[4]]
        self.score[i, j] = v[5]

    def masks(self):
        def has(name):
            j = self.model_index[name]
            return np.isfinite(self.points[:, j]) | np.isfinite(self.probs[:, j, 0])

        by_w = {
            w: has(law_id(w, 100)) & has(law_id(w, 0)) & has("saved-raw")
            for w in WINDOWS
        }
        return {
            "own": np.ones(len(self.offers), dtype=bool),
            **{"common-" + k: v for k, v in by_w.items()},
            "common-c": by_w["all"] & has("saved-c-0_raw") & has("saved-c-0_cal"),
        }

    def populate(self, archive):
        supp = {
            r["case_id"]: r
            for r in gz_records(
                input_file(archive, "retained/windows/saved-support-aware.ndjson.gz")
            )
        }
        src = input_file(archive, "retained/windows/window-predictions.ndjson.gz")
        selected = set(control_ids()) | {n for w in WINDOWS for n in window_controls(w)}
        selected.update(
            f"window-{w}-{k}" for w in WINDOWS for k in ("player", "comparable")
        )
        seen = set()
        for case_id, group in itertools.groupby(
            gz_records(src), key=lambda r: r["case_id"]
        ):
            if case_id not in self.by_id:
                continue
            if case_id in seen:
                raise ValueError("repeated case block")
            seen.add(case_id)
            arm = {}
            for r in group:
                key = r["arm_id"]
                if key in selected:
                    if key in arm:
                        raise ValueError("duplicate component forecast")
                    arm[key] = r
            i = self.by_id[case_id]
            vals = single_forecasts(self.rows[i], arm, supp.get(case_id))
            for name in self.names:
                self.set(i, name, vals[name])
                yield (case_id, name, *vals[name])
        if len(seen) != len(self.offers):
            raise ValueError("missing original case forecast block")

    def read_frozen(self, path):
        seen = np.zeros(self.shape, dtype=bool)
        for cid, name, *v in gz_records(path):
            i, j = self.by_id[cid], self.model_index[name]
            if seen[i, j]:
                raise ValueError("duplicate frozen forecast")
            seen[i, j] = True
            self.set(i, name, v)
        if not seen.all():
            raise ValueError("missing frozen forecast")

    def pools(self):
        masks = self.masks()
        for name in self.names:
            j = self.model_index[name]
            order_key = self.order_scores.get(name, self.score[:, j])
            for mask in masks_for(name):
                for week in WEEKS:
                    chosen = np.flatnonzero(
                        masks[mask] & (self.week == week) & (self.sides[:, j] != 0)
                    )
                    ordered = sorted(
                        chosen, key=lambda i: (-order_key[i], self.offers[i].cid)
                    )
                    for side in SIDES:
                        if name == NATIVE and side == "mixed":
                            continue
                        pool = [
                            i
                            for i in ordered
                            if side == "mixed"
                            or (self.sides[i, j] > 0) == (side == "over")
                        ]
                        yield name, mask, week, side, pool

    def legs(self, pool, name):
        j = self.model_index[name]
        return [
            Leg(
                self.offers[i],
                "over" if self.sides[i, j] > 0 else "under",
                self.score[i, j],
            )
            for i in pool
        ]


def unique_order(pool, offers, limit=None):
    seen, chosen = set(), []
    for i in pool:
        athlete = offers[i].athletes
        if any(a in seen for a in athlete):
            continue
        chosen.append(i)
        seen.update(athlete)
        if limit is not None and len(chosen) >= limit:
            break
    return chosen


def rank_records(c):
    for name, mask, week, side, pool in c.pools():
        for cat in CATEGORY:
            group = (
                pool
                if cat == "all"
                else (i for i in pool if c.offers[i].category == cat)
            )
            if (
                name == NATIVE
            ):  # Preserve the producer's order including any repeated original athlete.
                chosen = list(group)[:20]
            else:
                chosen = unique_order(group, c.offers, 20)
            yield dict(
                method=name,
                mask=mask,
                week=week,
                category=cat,
                side=side,
                members=[c.offers[i].cid for i in chosen],
            )


def ticket_records(c):
    eligible = {
        NATIVE,
        "saved-website",
        "saved-raw",
        "saved-half",
        "saved-full",
        "saved-c-0_cal",
        *C_MIX,
        *(law_id(w, wt) for wt in WEIGHTS for w in WINDOWS),
    }
    for name, mask, week, side, pool in c.pools():
        if name not in eligible:
            continue
        legs = c.legs(pool, name)
        for policy in POLS:
            tickets = build_tickets(legs, SIZES, policy)
            yield dict(
                method=name,
                mask=mask,
                week=week,
                side=side,
                policy=policy,
                tickets=[[c.offers[i].cid for i in ticket] for ticket in tickets],
            )


def freeze(archive, out, exact=True):
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("private projections require an outside directory")
    out.mkdir(exist_ok=True, parents=True)
    c = Cube(*offer_rows(archive))
    put(out / FROZEN[0], c.populate(archive), immutable=True)
    if exact:
        from .s78_mixture_exact import freeze_scores, LEDGER, AMEND_SHA, AMEND_REV

        freeze_scores(c, archive, out)
    for fn, records in zip(
        FROZEN[1:], (rank_records(c), ticket_records(c)), strict=True
    ):
        put(out / fn, records, immutable=True)
    receipt = dict(
        registration=REG_SHA,
        revision=REG_REV,
        original_offers=len(c.rows),
        methods=len(c.names),
        files={n: digest(out / n) for n in FROZEN},
    )
    if exact:
        receipt["exact_score_ledger"] = digest(out / LEDGER)
        receipt["amendment"] = AMEND_SHA
        receipt["amendment_revision"] = AMEND_REV
    p = out / "freeze.json"
    b = encode(receipt)
    if p.exists() and p.read_bytes() != b:
        raise ValueError("incompatible prior freeze")
    p.write_bytes(b)
    return receipt


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("mode", choices=["freeze", "freeze-float", "score"])
    cmd.add_argument(
        "--archive", required=True, type=Path, help="Extracted Section 77 owner ZIP"
    )
    cmd.add_argument("--private", required=True, type=Path)
    cmd.add_argument("--public", type=Path, default=ROOT / "reports/section78")
    a = cmd.parse_args()
    if a.mode.startswith("freeze"):
        result = freeze(a.archive, a.private, exact=a.mode == "freeze")
    else:
        from .s78_mixture_scores import score

        result = score(a.archive, a.private, a.public)
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
