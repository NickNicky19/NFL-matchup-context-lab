"""Grade only authenticated pregrade Section 78 mixtures, orders and portfolios."""

from __future__ import annotations

import json
import math
from bisect import bisect_left
from fractions import Fraction
from collections import Counter, defaultdict
from functools import lru_cache

import numpy as np

from .s77_portfolios import concentration, ticket_grade
from .s77_windows import CATS, digest, encode, gz_records, put
from .s78_mixtures import (
    CAPACITIES,
    CATEGORY,
    C_MIX,
    FROZEN,
    NATIVE,
    NEUTRAL,
    REG_REV,
    REG_SHA,
    SIDES,
    SIZES,
    WEEKS,
    WINDOWS,
    WEIGHTS,
    Cube,
    input_file,
    law_id,
    masks_for,
    offer_rows,
)

THRESHOLDS = (0.60, 0.70, 0.80, 0.85, 0.90, 0.95)
BINS = ((0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.000001))
COUNT_KEYS = (
    "selected",
    "wins",
    "losses",
    "dnp",
    "pushes",
    "unknown",
    "unfilled",
    "all_hit_weeks",
    "full_weeks",
    "fully_graded_weeks",
    "requested_lists",
)


def ratio(a, b):
    return float(a / b) if b else None


def avg(x):
    return float(np.mean(x)) if len(x) else None


def write_json(path, value):
    path.write_bytes(encode(value))


def one_side(sides, side):
    if side == "mixed":
        return sides != 0
    return sides == (1 if side == "over" else -1)


class Outcomes:
    def __init__(self, c, archive):
        observations = {}
        for r in gz_records(
            input_file(archive, "materials/section77/intake/labels.ndjson.gz")
        ):
            k = r["offer_id"]
            if k in c.by_id:
                if k in observations:
                    raise ValueError("duplicate outcome")
                observations[k] = r
        if set(observations) != set(c.by_id):
            raise ValueError("incomplete labels")
        self.records = [observations[o.cid] for o in c.offers]
        self.actual = np.array([r["actual"] for r in self.records], dtype=float)
        self.known = np.isfinite(self.actual)
        self.dnp = np.array([r["state"] == "statistical DNP" for r in self.records])
        if np.any(self.dnp & self.known):
            raise ValueError("DNP with credited value")
        self.positive = np.array(
            [
                bool(r["offensive_appearance"])
                and r["state"] == "qualified offensive appearance"
                for r in self.records
            ]
        )
        self.proper = self.known & self.positive
        self.push = self.known & (self.actual == c.line)
        self.side = np.where(
            self.actual > c.line, 1, np.where(self.actual < c.line, -1, 0)
        )
        self.settled = np.array(
            [
                r["verified_venue_action"] is True
                and r["venue_disposition"] is not None
                for r in self.records
            ]
        )


def selection_counts(ids, c, y, j):
    ix = np.asarray(ids, dtype=int)
    sides = c.sides[ix, j]
    issued = sides != 0
    hit = issued & (y.side[ix] == sides) & y.known[ix]
    miss = issued & (y.side[ix] != sides) & (y.side[ix] != 0) & y.known[ix]
    return dict(
        selected=int(issued.sum()),
        wins=int(hit.sum()),
        losses=int(miss.sum()),
        pushes=int((issued & y.push[ix]).sum()),
        dnp=int((issued & y.dnp[ix]).sum()),
        unknown=int((issued & ~y.known[ix] & ~y.dnp[ix]).sum()),
    )


def grade_name(i, c, y, j):
    if y.dnp[i]:
        return "dnp"
    if not y.known[i]:
        return "unknown"
    if y.push[i]:
        return "push"
    return "wins" if c.sides[i, j] == y.side[i] else "losses"


def availability(c, j):
    return (
        np.isfinite(c.probs[:, j, 0])
        | np.isfinite(c.points[:, j])
        | (c.sides[:, j] != 0)
    )


def metrics(c, y, j, ids, side, category):
    elig = len(ids)
    sides = c.sides[ids, j]
    active = availability(c, j)[ids]
    decision = one_side(sides, side)
    # Both known ties and abstentions from a supported law remain in full-population proper scores.
    metric_mask = np.ones(elig, dtype=bool) if side == "mixed" else decision
    issued = ids[decision]
    scope = ids[metric_mask]
    valid = scope[y.proper[scope]]
    q = c.probs[valid, j]
    pidx = np.isfinite(q[:, 0])
    q = q[pidx]
    cls = y.side[valid[pidx]]
    expected = np.column_stack((cls == 1, cls == -1, cls == 0))
    matched = q[expected]
    impossible = int(np.sum(matched == 0))
    qhalf = cls != 0
    residual = c.points[valid, j] - y.actual[valid]
    residual = residual[np.isfinite(residual)]
    out = selection_counts(issued, c, y, j)
    decided = out["wins"] + out["losses"]
    if out["selected"] != sum(
        out[k] for k in ("wins", "losses", "pushes", "dnp", "unknown")
    ):
        raise ValueError("directions did not reconcile")
    return dict(
        eligible=elig,
        available=int(active.sum()),
        issued=len(issued),
        abstentions=int((sides == 0).sum()),
        other_side=int(((sides != 0) & ~decision).sum()),
        known=int(y.known[ids].sum()),
        eligible_dnp=int(y.dnp[ids].sum()),
        eligible_unknown=int((~y.known[ids] & ~y.dnp[ids]).sum()),
        known_without_forecast=int((y.known[ids] & ~active).sum()),
        known_with_forecast=int((active & y.known[ids]).sum()),
        coverage=ratio(int(active.sum()), elig),
        outcome_coverage=ratio(int(y.known[ids].sum()), elig),
        accuracy=ratio(out["wins"], decided),
        wins_per_eligible=ratio(out["wins"], elig),
        **out,
        players=len(set(c.person[issued])),
        games=len(set(c.game[issued])),
        weeks=len(set(c.week[issued])),
        positively_qualified=int(y.proper[ids].sum()),
        settled=int(y.settled[ids].sum()),
        points_scored=len(residual),
        mae=avg(np.abs(residual)) if category != "all" else None,
        rmse=math.sqrt(float(np.square(residual).mean()))
        if len(residual) and category != "all"
        else None,
        bias=avg(residual) if category != "all" else None,
        probabilities_scored=len(q),
        binary_n=int(qhalf.sum()),
        binary_brier=avg((q[qhalf, 0] - (cls[qhalf] == 1)) ** 2),
        multiclass_brier=avg(np.sum((q - expected) ** 2, axis=1)),
        log_loss=avg(-np.log(matched)) if not impossible else None,
        log_loss_state="infinite"
        if impossible
        else ("finite" if len(matched) else "unavailable"),
        impossible=impossible,
    )


def panels(c, y):
    masks = c.masks()
    bycat = {cat: c.cat == cat for cat in CATS}
    for name in c.names:
        j = c.model_index[name]
        for mask in masks_for(name):
            for w in (0, *WEEKS):
                base = masks[mask] if not w else masks[mask] & (c.week == w)
                for cat in CATEGORY:
                    ix = np.flatnonzero(base if cat == "all" else base & bycat[cat])
                    for side in SIDES:
                        if name == NATIVE and side == "mixed":
                            continue
                        yield dict(
                            method=name,
                            mask=mask,
                            week=w,
                            category=cat,
                            side=side,
                            **metrics(c, y, j, ix, side, cat),
                        )


@lru_cache(maxsize=32)
def resample_counts(n, draws):
    rng = np.random.default_rng(780501 + n)
    # Equivalent to sampling whole blocks with replacement. Identical draws for paired methods.
    return rng.multinomial(n, np.full(n, 1 / n), size=draws).astype(np.int16)


def interval(values, groups, level=0.95, minimum=3, draws=10000):
    if not len(values):
        return None
    names, idx = np.unique(groups, return_inverse=True)
    if len(names) < minimum:
        return None
    sums = np.bincount(idx, weights=values)
    n = np.bincount(idx)
    counts = resample_counts(len(names), draws)
    boot = (counts @ sums) / (counts @ n)
    return np.quantile(boot, [(1 - level) / 2, (1 + level) / 2]).tolist()


def cluster_mean_interval(values, groups, minimum):
    """Delete-one-block jackknife 95% normal interval for a descriptive reliability proportion."""
    if not len(values):
        return None
    gs, idx = np.unique(groups, return_inverse=True)
    if len(gs) < minimum:
        return None
    by = np.bincount(idx, weights=values)
    sizes = np.bincount(idx)
    if np.any(sizes == len(values)):
        return None
    leave = (sum(by) - by) / (len(values) - sizes)
    se = np.sqrt((len(gs) - 1) * np.mean((leave - np.mean(leave)) ** 2))
    m = float(np.mean(values))
    return [max(0.0, m - 1.96 * se), min(1.0, m + 1.96 * se)]


def paired(c, y):
    result = []
    baseline = (law_id("all", 50), law_id("all", 100), NEUTRAL)

    def add(a, b, metric, primary, category, extra=None):
        i, j = c.model_index[a], c.model_index[b]
        if metric == "binary_brier":
            av, bv = c.probs[:, i, 0], c.probs[:, j, 0]
            mask = y.proper & ~y.push & np.isfinite(av) & np.isfinite(bv)
            truth = y.side == 1
            al = (av - truth) ** 2
            bl = (bv - truth) ** 2
        elif metric == "mae":
            av, bv = c.points[:, i], c.points[:, j]
            mask = y.proper & np.isfinite(av) & np.isfinite(bv)
            al = np.abs(av - y.actual)
            bl = np.abs(bv - y.actual)
        else:
            sa, sb = c.sides[:, i], c.sides[:, j]
            mask = y.known & ~y.push & (sa != 0) & (sb != 0)
            al = (sa == y.side).astype(float)
            bl = (sb == y.side).astype(float)
        if category != "all":
            mask &= c.cat == category
        if extra is not None:
            mask &= extra
        ids = np.flatnonzero(mask)
        diff = al[ids] - bl[ids]
        r = dict(
            method=a,
            reference=b,
            metric=metric,
            category=category,
            paired=len(ids),
            candidate_mean=avg(al[ids]),
            baseline_mean=avg(bl[ids]),
            delta=avg(diff),
            games=len(set(c.game[ids])),
            players=len(set(c.person[ids])),
            weeks=sorted(set(c.week[ids].tolist())),
            primary=primary,
        )
        if primary or category == "all":
            for k, group, m in (("game", c.game, 4), ("week", c.week, 3)):
                r[k + "_95"] = interval(diff, group[ids], minimum=m)
                if primary:
                    r[k + "_family95"] = interval(
                        diff, group[ids], level=1 - 0.05 / 36, minimum=m
                    )
        result.append(r)

    for cat in CATS:
        for b in baseline:
            add("all-p075", b, "binary_brier", True, cat)
    for w in WINDOWS:
        for weight in WEIGHTS:
            a = law_id(w, weight)
            for cat in CATEGORY:
                for b in (NEUTRAL, "window-all-league", "saved-c-0_cal"):
                    add(a, b, "binary_brier", False, cat)
                if cat != "all":
                    for b in ("saved-raw", "saved-full", "saved-half", SUPPORT_NAME):
                        add(a, b, "mae", False, cat)
                for b in ("saved-website", "saved-raw", law_id(w, 100)):
                    if b != a:
                        add(a, b, "decided_accuracy", False, cat)
    for a, b in zip(C_MIX, ("saved-c-0_raw", "saved-c-0_cal"), strict=True):
        for cat in CATEGORY:
            for ref in (b, "all-p075", NEUTRAL):
                add(a, ref, "binary_brier", False, cat)
    return dict(
        registration=REG_REV,
        comparisons=result,
        uncertainty="Game- and week-block percentile bootstrap, 10,000 draws. Bonferroni 36 for primary contrasts. Category-specific secondary contrasts are descriptive.",
    )


SUPPORT_NAME = "saved-support-aware-partially-identified"


def ranked(c, y, path, pair_out):
    totals = defaultdict(lambda: [Counter(), set(), set(), set()])
    weekscores = {}
    masks = c.masks()
    for row in gz_records(path):
        name, mask, week, cat, side = (
            row[k] for k in ("method", "mask", "week", "category", "side")
        )
        j = c.model_index[name]
        ids = [c.by_id[cid] for cid in row["members"]]
        population = masks[mask] & (c.week == week)
        if cat != "all":
            population &= c.cat == cat
        eligible = int(np.sum(population))
        candidates = one_side(c.sides[:, j], side) & population
        available = int(np.sum(candidates))
        for cap in CAPACITIES:
            chosen = ids[:cap]
            s = selection_counts(chosen, c, y, j)
            s.update(
                unfilled=cap - len(chosen),
                full_weeks=int(len(chosen) == cap),
                fully_graded_weeks=int(s["wins"] + s["losses"] == cap),
                all_hit_weeks=int(s["wins"] == cap),
                requested_lists=1,
                eligible=eligible,
                issued_side=available,
            )
            meta = dict(method=name, mask=mask, category=cat, side=side, capacity=cap)
            key = (name, mask, cat, side, cap)
            t = totals[key]
            t[0].update(s)
            people = set(c.person[chosen])
            games = set(c.game[chosen])
            t[1].update(people)
            t[2].update(games)
            if chosen:
                t[3].add(week)
            yield dict(
                **meta,
                week=week,
                **s,
                accuracy=ratio(s["wins"], s["wins"] + s["losses"]),
                wins_per_slot=s["wins"] / cap,
                coverage=ratio(len(chosen), eligible),
                games=len(games),
                players=len(people),
                represented_weeks=int(bool(chosen)),
            )
            if cat == "all":
                weekscores[name, mask, side, cap, week] = s["wins"] / cap
    for (name, mask, cat, side, cap), (s, people, games, weeks) in sorted(
        totals.items()
    ):
        yield dict(
            method=name,
            mask=mask,
            week=0,
            category=cat,
            side=side,
            capacity=cap,
            **s,
            accuracy=ratio(s["wins"], s["wins"] + s["losses"]),
            wins_per_slot=s["wins"] / (cap * s["requested_lists"]),
            coverage=ratio(s["selected"], s["eligible"]),
            games=len(games),
            players=len(people),
            represented_weeks=len(weeks),
        )
    for w in WINDOWS:
        for wt in WEIGHTS:
            a = law_id(w, wt)
            mask = "common-" + w
            for b in ("saved-website", law_id(w, 100)):
                if a == b:
                    continue
                for side in SIDES:
                    for cap in CAPACITIES:
                        # Keep scheduled empty lists as zero wins per available slate, report unavailable weeks separately.
                        available_w = [
                            week
                            for week in WEEKS
                            if np.any(masks[mask] & (c.week == week))
                        ]
                        av = np.array(
                            [weekscores[a, mask, side, cap, k] for k in available_w]
                        )
                        bv = np.array(
                            [weekscores[b, mask, side, cap, k] for k in available_w]
                        )
                        pair_out.append(
                            dict(
                                method=a,
                                reference=b,
                                mask=mask,
                                side=side,
                                capacity=cap,
                                weeks=available_w,
                                candidate_wins_per_slot=avg(av),
                                baseline_wins_per_slot=avg(bv),
                                delta=avg(av - bv),
                                week_95=interval(av - bv, available_w),
                            )
                        )


def reliability(c, y):
    masks = c.masks()
    for name in c.names:
        j = c.model_index[name]
        score = c.score[:, j]
        exact = c.exact_levels.get(name)
        score_masks = {}
        if not np.isfinite(c.probs[:, j, 0]).any():
            continue
        for mask in masks_for(name):
            for cat in CATEGORY:
                base = masks[mask].copy()
                if cat != "all":
                    base &= c.cat == cat
                prob = np.isfinite(c.probs[:, j, 0])
                for w in (0, *WEEKS):
                    eligible = base if not w else base & (c.week == w)
                    active = eligible & prob
                    applicable = active & (c.sides[:, j] != 0)
                    # Weekly threshold panels are needed for coverage, with all-week bins for reliability.
                    groups = ([("bin", a, b) for a, b in BINS] if not w else []) + [
                        ("threshold", a, 1.000001) for a in THRESHOLDS
                    ]
                    for kind, low, high in groups:
                        if (low, high) not in score_masks:
                            if exact is None:
                                score_masks[low, high] = (score >= low) & (score < high)
                            else:
                                a = bisect_left(exact, Fraction(str(low)))
                                b = bisect_left(exact, Fraction(str(high)))
                                ix = c.order_scores[name]
                                score_masks[low, high] = (ix >= a) & (ix < b)
                        sel = applicable & score_masks[low, high]
                        proper = sel & y.proper & ~y.push
                        ids = np.flatnonzero(proper)
                        hits = (y.side[ids] == c.sides[ids, j]).astype(float)
                        s = selection_counts(np.flatnonzero(sel), c, y, j)
                        acc = avg(hits)
                        mu = avg(score[ids])
                        yield dict(
                            method=name,
                            mask=mask,
                            week=w,
                            category=cat,
                            kind=kind,
                            lower=low,
                            upper=min(1.0, high),
                            bin=f"{low:.2f}–{min(1.0, high):.2f}",
                            eligible=int(np.sum(eligible)),
                            available=int(np.sum(active)),
                            **s,
                            abstained=int(np.sum(eligible)) - s["selected"],
                            known=len(ids),
                            mean_confidence=mu,
                            mean_issued_confidence=avg(score[sel]),
                            accuracy=acc,
                            calibration_gap=acc - mu if mu is not None else None,
                            proper_hits=int(hits.sum()),
                            games=len(set(c.game[ids])),
                            players=len(set(c.person[ids])),
                            weeks=len(set(c.week[ids])),
                            coverage=ratio(s["selected"], int(np.sum(eligible))),
                            game_95=cluster_mean_interval(hits, c.game[ids], 4)
                            if not w
                            else None,
                            week_95=cluster_mean_interval(hits, c.week[ids], 3)
                            if not w
                            else None,
                        )


def portfolios(c, y, path):
    groups = defaultdict(list)
    for r in gz_records(path):
        name, mask, week, side, pol = (
            r[k] for k in ("method", "mask", "week", "side", "policy")
        )
        j = c.model_index[name]
        counts = Counter()
        states = []
        winners = set()
        refs = [[c.by_id[k] for k in ticket] for ticket in r["tickets"]]
        used = set(i for ticket in refs for i in ticket)
        legs = {leg.offer.i: leg for leg in c.legs(sorted(used), name)}
        for ids, size in zip(refs, SIZES, strict=True):
            t = ticket_grade([grade_name(i, c, y, j) for i in ids], size)
            counts.update(t)
            states.append(t)
            if t["all_hit"]:
                winners.add(tuple(sorted(legs[i].outcome_key for i in ids)))
        exp = concentration(refs, legs, states)
        groups[name, mask, side, pol].append((week, counts, len(winners), exp))
    out = []
    for (name, mask, side, pol), entries in sorted(groups.items()):
        count = Counter()
        uniq = 0
        weekly = []
        for week, score, winning, exp in entries:
            count.update(score)
            uniq += winning
            weekly.append(
                dict(
                    week=week,
                    full=score["full"],
                    all_hit=score["all_hit"],
                    guaranteed_loss=score["guaranteed_loss"],
                    unresolved=score["unresolved"],
                    unfilled_entries=score["unfilled_entries"],
                    distinct_winning_memberships=winning,
                    **exp,
                )
            )
        out.append(
            dict(
                method=name,
                mask=mask,
                side=side,
                policy=pol,
                schedule="3x6+10x2",
                aggregate=dict(count),
                distinct_winning_memberships=uniq,
                weeks_with_hit=sum(bool(e[1]["all_hit"]) for e in entries),
                weeks=weekly,
            )
        )
    return dict(
        registration=REG_REV,
        panels=out,
        scope="Observed statistical tickets, zero verified payable venue settlement; weekly membership keys retained privately.",
    )


def score(archive, private, public):
    receipt = json.loads((private / "freeze.json").read_bytes())
    if receipt["registration"] != REG_SHA or receipt["revision"] != REG_REV:
        raise ValueError("incorrect pregrade registration")
    for name in FROZEN:
        if digest(private / name) != receipt["files"][name]:
            raise ValueError("altered frozen predictions, rank or ticket members")
    c = Cube(*offer_rows(archive))
    c.read_frozen(private / FROZEN[0])
    if "amendment" in receipt:
        from .s78_mixture_exact import (
            AMEND_REV,
            AMEND_SHA,
            LEDGER,
            apply_scores,
            protocol,
        )

        protocol()
        if (
            receipt["amendment_revision"],
            receipt["amendment"],
            receipt["exact_score_ledger"],
        ) != (AMEND_REV, AMEND_SHA, digest(private / LEDGER)):
            raise ValueError("incorrect exact-score amendment")
        apply_scores(c, private / LEDGER)
    y = Outcomes(c, archive)
    public.mkdir(parents=True, exist_ok=True)
    pairs = paired(c, y)
    rank_pairs = []
    put(public / "mixtures-panels.ndjson.gz", panels(c, y))
    put(
        public / "mixtures-ranked.ndjson.gz",
        ranked(c, y, private / "ranks.ndjson.gz", rank_pairs),
    )
    pairs["rank_wins_per_scheduled_slot"] = rank_pairs
    write_json(public / "mixtures-pairs.json", pairs)
    put(public / "mixtures-reliability.ndjson.gz", reliability(c, y))
    write_json(
        public / "mixtures-portfolios.json",
        portfolios(c, y, private / "tickets.ndjson.gz"),
    )
    grade = "materials/section77/intake/labels.ndjson.gz"
    summary = dict(
        id="s78-exact-threshold-fixed-mixtures-v1",
        registration=REG_SHA,
        registration_revision=REG_REV,
        freeze=receipt,
        known=int(y.known.sum()),
        known_qualified_offensive_use=int(y.proper.sum()),
        statistical_dnp=int(y.dnp.sum()),
        eligible_unknown=int((~y.known & ~y.dnp).sum()),
        actual_venue_settlements=int(y.settled.sum()),
        distinct_games=len(set(c.game)),
        players=len(set(c.person)),
        seasons=[2026],
        weeks=list(WEEKS),
        original_source_revisions={
            w: sorted({r["source_revision"] for r in c.rows if r["week"] == w})
            for w in WEEKS
        },
        outcome_source_sha256=digest(archive / grade),
        outcome_editions=sorted({r["revision"] for r in y.records}),
        coverage={k: int(m.sum()) for k, m in c.masks().items()},
        execution="Owner-authorized fixed-law replay of 2026 W5–12 original boards. Fit, model-selection and calibration populations are empty; frozen empirical statistics use strictly earlier same-season history. W5–12 historical outcomes are development-exposed.",
        grades="All known statistical values score original and challenger directions, ordered lists and tickets. Proper scores and numerical errors require positively qualified offensive appearance. Unknown venue action remains unavailable. Neutral 0.50 abstains from directional ranking.",
        comparability="own = method's supported subset of 7653 original exact issue groups before labels. common-all/c08 require available personal, comparable-defense and literal provider in that window irrespective of side. common-c additionally requires compatible C H1 saved raw/cal no-adjustment on common-all. Empty windows retain full scheduled capacities and structural unfilled entries. Paired rank contrasts omit weeks with no common eligible offer, listing exact shared weeks. Week zero denotes combined historical weeks; dimensional numeric errors never pool yardage and count units.",
        admission="Development comparisons. Every historical outcome was previously exposed. No future winner, fitted calibration, venue or production admission.",
        available_contracts={cat: int(np.sum(c.cat == cat)) for cat in CATS},
        unavailable_controls=[
            "No A native same-origin predictions",
            "B native Leaf horizon differs",
            "C private v2 unavailable",
            "No genuine authenticated two-sided venue settlement/payout evaluation",
        ],
        outputs={
            f.name: digest(f)
            for f in sorted(public.glob("mixtures-*"))
            if f.name
            in (
                "mixtures-panels.ndjson.gz",
                "mixtures-ranked.ndjson.gz",
                "mixtures-reliability.ndjson.gz",
                "mixtures-pairs.json",
                "mixtures-portfolios.json",
            )
        },
    )
    write_json(public / "mixtures-summary.json", summary)
    return summary
