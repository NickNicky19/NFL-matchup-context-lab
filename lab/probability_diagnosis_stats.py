"""Proper scoring, descriptive reliability and paired game-block intervals for frozen H1 offers."""

from collections import Counter, defaultdict
from functools import lru_cache
from itertools import groupby
from math import ceil, floor, fsum, log
from random import Random
from statistics import fmean

EDGES = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
CUTOFFS = (0.80, 0.85, 0.90)
SIDES = ("over", "under", "chosen")
SEED = 20261203


def avg(values):
    return fmean(values) if values else None


def bucket(p):
    if not 0 <= p <= 1:
        raise ValueError("Expected a bounded named probability")
    return next((i for i, x in enumerate(EDGES[1:]) if p < x), len(EDGES) - 2)


def auc(pairs):
    positive = sum(y for p, y in pairs)
    negative = len(pairs) - positive
    if not positive or not negative:
        return None
    rank = 0.0
    lower_negatives = 0
    for _, ties in groupby(sorted(pairs), key=lambda x: x[0]):
        group = list(ties)
        positives = sum(y for p, y in group)
        negatives = len(group) - positives
        rank += positives * (lower_negatives + 0.5 * negatives)
        lower_negatives += negatives
    return rank / (positive * negative)


def populations(rows):
    return dict(
        cases=len(rows),
        players=len({r["p"] for r in rows}),
        games=len({r["g"] for r in rows}),
        weeks=sorted({r["week"] for r in rows}),
    )


def score(rows, arm, view):
    probs = [(r, r["laws"][arm]) for r in rows if r["laws"][arm] is not None]
    known = [(r, p, r[view]) for r, p in probs if r[view] in (0, 1)]
    ps = [p for r, p, y in known]
    ys = [y for r, p, y in known]
    scopes = populations([r for r, p, y in known])
    counts = Counter(r[view] for r in rows)
    result = dict(
        eligible=len(rows),
        available=len(probs),
        abstentions=len(rows) - len(probs),
        known_outcomes=counts[0] + counts[1],
        unknown_outcomes=counts["unknown"],
        statistical_dnps=counts["dnp"],
        statistical_push=counts["push"],
        graded=len(known),
        scored_players=scopes["players"],
        scored_games=scopes["games"],
        scored_weeks=scopes["weeks"],
        coverage=len(known) / len(rows) if rows else None,
        exact_venue_settlements=0,
        direction_ties=sum(p == 0.5 for r, p in probs),
    )
    if not known:
        return result
    pbar, ybar = fmean(ps), fmean(ys)
    variance = fmean((p - pbar) ** 2 for p in ps)
    slope = (
        fmean((p - pbar) * (y - ybar) for p, y in zip(ps, ys, strict=True)) / variance
        if variance > 0
        else None
    )
    brier = fmean((p - y) ** 2 for p, y in zip(ps, ys, strict=True))
    submitted = [p if y else 1 - p for p, y in zip(ps, ys, strict=True)]
    infinite = submitted.count(0)
    bins = defaultdict(list)
    for _, p, y in known:
        bins[bucket(p)].append((p, y))
    terms = []
    for pairs in bins.values():
        value, observed = fmean(p for p, y in pairs), fmean(y for p, y in pairs)
        terms.append((len(pairs) / len(known), value, observed))
    reliability = fsum(w * (p - y) ** 2 for w, p, y in terms)
    resolution = fsum(w * (y - ybar) ** 2 for w, p, y in terms)
    uncertainty = ybar * (1 - ybar)
    result.update(
        binary_brier=brier,
        natural_log_loss=None if infinite else -fmean(log(x) for x in submitted),
        infinite_log_loss=bool(infinite),
        zero_mass_contradictions=infinite,
        mean_over=pbar,
        observed_over=ybar,
        calibration_bias=pbar - ybar,
        linear_reliability_slope=slope,
        linear_reliability_intercept=ybar - slope * pbar if slope is not None else None,
        auc=auc(list(zip(ps, ys, strict=True))),
        fixed_bin_absolute_calibration_error=fsum(w * abs(p - y) for w, p, y in terms),
        brier_reliability=reliability,
        brier_resolution=resolution,
        brier_uncertainty=uncertainty,
        brier_within_bin_remainder=brier - (reliability - resolution + uncertainty),
        strict_correct=sum((p > 0.5) == bool(y) for p, y in zip(ps, ys, strict=True) if p != 0.5),
        strict_decided=sum(p != 0.5 for p in ps),
    )
    return result


@lru_cache(maxsize=128)
def block_counts(n):
    """Compression by repeated sampled index avoids generating new random draws in each result cell."""
    rng = Random(SEED)
    return [tuple(Counter(rng.choices(range(n), k=n)).items()) for _ in range(2000)]


def interval(entries):
    groups = defaultdict(list)
    for r, value in sorted(entries, key=lambda row: row[0]["id"]):
        groups[r["g"]].append(value)
    if len(groups) < 2:
        return [None, None]
    stats = [(fsum(v), len(v)) for v in groups.values()]
    values = []
    for draw in block_counts(len(stats)):
        total = fsum(stats[i][0] * repeat for i, repeat in draw)
        n = sum(stats[i][1] * repeat for i, repeat in draw)
        values.append(total / n)
    values.sort()
    return [values[floor(0.025 * (len(values) - 1))], values[ceil(0.975 * (len(values) - 1))]]


def paired(rows, arm, baseline, view):
    samples = []
    for r in rows:
        y, p, q = r[view], r["laws"][arm], r["laws"][baseline]
        if y in (0, 1) and p is not None and q is not None:
            samples.append((r, (p - y) ** 2 - (q - y) ** 2))
    weeks = sorted({r["week"] for r, v in samples})
    loo = [fmean(v for r, v in samples if r["week"] != w) for w in weeks] if len(weeks) > 1 else []
    return dict(
        candidate=arm,
        reference=baseline,
        **populations([r for r, v in samples]),
        mean_difference=avg([v for r, v in samples]),
        game_ci95=interval(samples),
        leave_one_week_min=min(loo, default=None),
        leave_one_week_max=max(loo, default=None),
    )


def reliability_rows(rows, arm, view):
    answer = []
    for side in SIDES:
        available = []
        for r in rows:
            p = r["laws"][arm]
            if p is None or side == "chosen" and p == 0.5:
                continue
            named_over = side == "over" or side == "chosen" and p > 0.5
            outcome = r[view]
            hit = int(bool(outcome) == named_over) if outcome in (0, 1) else None
            available.append((r, p if named_over else 1 - p, hit))
        bins = defaultdict(list)
        for row in available:
            bins[bucket(row[1])].append(row)
        binned = [
            ("bin", i, lo, hi, bins[i]) for i, (lo, hi) in enumerate(zip(EDGES[:-1], EDGES[1:], strict=True))
        ]
        high = [
            ("at_least", i, low, 1.0, [z for z in available if z[1] >= low]) for i, low in enumerate(CUTOFFS)
        ]
        for kind, i, low, high_edge, group in binned + high:
            issued = populations([r for r, p, y in group])
            known = [(r, p, y) for r, p, y in group if y is not None]
            graded = populations([r for r, p, y in known])
            observed = avg([y for r, p, y in known])
            predicted = avg([p for r, p, y in known])
            row = dict(
                side=side,
                group=kind,
                low=low,
                high=high_edge,
                eligible=len(rows),
                issued=issued["cases"],
                graded=graded["cases"],
                issued_players=issued["players"],
                issued_games=issued["games"],
                issued_weeks=issued["weeks"],
                graded_players=graded["players"],
                graded_games=graded["games"],
                graded_weeks=graded["weeks"],
                unknown=sum(r[view] == "unknown" for r, p, y in group),
                statistical_dnp=sum(r[view] == "dnp" for r, p, y in group),
                mean_named_probability_issued=avg([p for r, p, y in group]),
                mean_named_probability_graded=predicted,
                observed_hit=observed,
                calibration_gap=observed - predicted if observed is not None else None,
                share_of_eligible=len(group) / len(rows) if rows else None,
            )
            if kind == "at_least":
                row["game_ci95"] = interval([(r, y) for r, p, y in known])
            answer.append(row)
    return answer
