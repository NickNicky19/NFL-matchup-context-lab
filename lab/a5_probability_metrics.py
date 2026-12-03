"""Matched scoring, game-block intervals and source-residual checks for the fixed H1 study."""

from collections import Counter, defaultdict
from functools import lru_cache
from math import ceil, floor, fsum, log
from random import Random
from statistics import fmean, pstdev

from .a5_probability import CENTER, FIXED
from .probability_diagnosis import NUMERIC
from .probability_diagnosis_stats import EDGES, bucket, interval, populations, reliability_rows, score

PRIMARY = ((FIXED, "1_cal"), (CENTER, "1_cal"), (FIXED, "neutral"), (CENTER, "neutral"), (CENTER, FIXED))
VIEWS = ("original", "later", "final")


def diagnostic(rows, arm, view):
    known = [(r["laws"][arm], r[view]) for r in rows if r["laws"][arm] is not None and r[view] in (0, 1)]
    if not known:
        return {}
    pbar = fmean(p for p, y in known)
    ybar = fmean(y for p, y in known)
    square = fmean((p - 0.5) ** 2 for p, y in known)
    cross = 2 * fmean((p - 0.5) * (y - 0.5) for p, y in known)
    mean_brier = fmean((p - y) ** 2 for p, y in known)
    estimated_variance = fmean(p * (1 - p) for p, y in known)
    return dict(
        mean_confidence_displacement_squared=square,
        twice_mean_alignment=cross,
        twice_point_outcome_covariance=cross - 2 * (pbar - 0.5) * (ybar - 0.5),
        directional_bias_component=2 * (pbar - 0.5) * (ybar - 0.5),
        brier_minus_neutral=square - cross,
        decomposition_roundoff=mean_brier - (0.25 + square - cross),
        mean_submitted_bernoulli_variance=estimated_variance,
        mean_squared_probability_error=mean_brier,
        mse_less_predicted_variance=mean_brier - estimated_variance,
        zero_variance_predictions=sum(p in (0, 1) for p, y in known),
        implied_over_share=pbar,
        observed_over_share=ybar,
    )


def scored_components(rows, arm, base, view):
    samples = []
    for r in sorted(rows, key=lambda r: r["id"]):
        p, q, y = r["laws"][arm], r["laws"][base], r[view]
        if p is None or q is None or y not in (0, 1):
            continue
        a, b = (p, q) if y else (1 - p, 1 - q)
        samples.append(
            (r, (p - y) ** 2 - (q - y) ** 2, log(b) - log(a) if a > 0 and b > 0 else None, a == 0, b == 0)
        )
    return samples


@lru_cache(maxsize=16)
def resamples(n):
    rng = Random(20261203)
    return [tuple(Counter(rng.choices(range(n), k=n)).items()) for _ in range(4000)]


def joint_intervals(samples):
    games = defaultdict(list)
    for row, b, l, _, _ in samples:
        games[row["g"]].append((b, l))
    pairs = [
        (len(vals), fsum(b for b, _ in vals), fsum(l for _, l in vals if l is not None))
        for vals in games.values()
    ]
    if len(games) < 2:
        return {}
    finite = all(l is not None for _, _, l, _, _ in samples)
    effects = []
    logs = []
    for draw in resamples(len(pairs)):
        n = sum(pairs[i][0] * c for i, c in draw)
        effects.append(fsum(pairs[i][1] * c for i, c in draw) / n)
        if finite:
            logs.append(fsum(pairs[i][2] * c for i, c in draw) / n)

    def bounds(seq, alpha):
        return (
            [seq[floor(alpha / 2 * (len(seq) - 1))], seq[ceil((1 - alpha / 2) * (len(seq) - 1))]]
            if seq
            else [None, None]
        )

    effects.sort()
    logs.sort()
    return dict(
        binary_brier_game_ci95=bounds(effects, 0.05),
        binary_brier_simultaneous_ci99=bounds(effects, 0.01),
        log_loss_game_ci95=bounds(logs, 0.05),
        log_loss_simultaneous_ci99=bounds(logs, 0.01),
    )


def comparison(rows, arm, base, view, kind="plain"):
    data = scored_components(rows, arm, base, view)
    entries = [r for r, *_ in data]
    cmp = dict(candidate=arm, baseline=base, view=view, **populations(entries))
    if not data:
        return dict(cmp, binary_brier_difference=None, natural_log_loss_difference=None)
    inf_a = sum(a for _, _, _, a, b in data)
    inf_b = sum(b for _, _, _, a, b in data)
    b = fmean(b for _, b, _, _, _ in data)
    ld = None if inf_a or inf_b else fmean(x for _, _, x, _, _ in data)
    weeks = cmp["weeks"]
    loo = [fmean(v for r, v, _, _, _ in data if r["week"] != w) for w in weeks] if len(weeks) > 1 else []
    cmp.update(
        binary_brier_difference=b,
        natural_log_loss_difference=ld,
        candidate_zero_mass=inf_a,
        baseline_zero_mass=inf_b,
        loo_brier_range=[min(loo, default=None), max(loo, default=None)],
    )
    if kind == "primary":
        cmp.update(joint_intervals(data))
    elif kind == "game":
        cmp["binary_brier_game_ci95"] = interval([(r, v) for r, v, _, _, _ in data])
        cmp["log_loss_game_ci95"] = (
            interval([(r, l) for r, _, l, _, _ in data]) if not (inf_a or inf_b) else [None, None]
        )
    return cmp


def residual_checks(rows, fit):
    groups = defaultdict(list)
    for r in rows:
        groups[r["k"], r["source"]].append(r)
    result = []
    for (category, source), offers in sorted(groups.items()):
        for strength in ("0", "0.5", "1"):
            bank = fit["banks"].get("|".join((category, source, strength)))
            e = [] if not bank else [x / 100 for x in bank["e_cents"]]
            support = len(e) >= 30 and bank["games"] >= 5
            for view in VIEWS:
                known = [r for r in offers if r[view] in (0, 1)] if support else []
                info = dict(
                    category=category,
                    source=source,
                    strength=strength,
                    view=view,
                    eligible=len(offers),
                    qualified_bank=support,
                    train_residuals=len(e),
                    train_games=bank["games"] if bank else 0,
                    **populations(known),
                )
                if known:
                    residual = [r["actual_" + view] - r["points"][strength] for r in known]
                    q10, q90 = e[ceil(0.10 * len(e)) - 1], e[ceil(0.90 * len(e)) - 1]
                    inside = [int(q10 <= x <= q90) for x in residual]
                    lower = sum(x < q10 for x in residual)
                    upper = sum(x > q90 for x in residual)
                    info.update(
                        training_mean=fmean(e),
                        observed_mean=fmean(residual),
                        training_sd=pstdev(e),
                        observed_sd=pstdev(residual),
                        observed_to_training_sd=pstdev(residual) / pstdev(e) if pstdev(e) else None,
                        training_coverage_at_empirical_central80=fmean(q10 <= v <= q90 for v in e),
                        empirical_q10=q10,
                        empirical_q90=q90,
                        empirical_central80_coverage=fmean(inside),
                        coverage_game_ci95=interval(list(zip(known, inside, strict=True))),
                        below_lower=lower,
                        above_upper=upper,
                    )
                result.append(info)
    return result


def band(m, breaks):
    if m is None:
        return "missing earlier evidence"
    for high, label in breaks:
        if m <= high:
            return label
    raise ValueError("Unregistered denominator range")


def strata(rows):
    g = defaultdict(list)
    for r in rows:
        keys = {
            "position": r["pos"],
            "week": r["week"],
            "later_grade_evidence": r["label_origin"],
            "original_source": r["source"],
            "statistical_zero_origin": (
                "earlier raw zero"
                if r["actual_original"] == 0
                else "first repair zero"
                if r["actual_later"] == 0
                else "final repair zero"
                if r["actual_final"] == 0
                else "known nonzero"
                if r["final"] in (0, 1)
                else r["final"]
            ),
            "prior_player_games": band(
                r["prior_player_games"], [(0, "0"), (2, "1–2"), (5, "3–5"), (float("inf"), "6+")]
            ),
            "prior_opportunities": band(
                r["prior_opportunities"], [(0, "0"), (9, "1–9"), (29, "10–29"), (float("inf"), "30+")]
            ),
            "prior_defense_games": band(r["prior_defense_games"], [(2, "0–2"), (float("inf"), "3+")]),
            "calibration_qualification": r["calibration"],
        }
        for key, val in keys.items():
            g[key, str(val)].append(r)
    out = []
    for (key, val), group in sorted(g.items()):
        for arm in ("1_cal", FIXED, CENTER):
            s = score(group, arm, "final")
            out.append(
                dict(
                    dimension=key,
                    stratum=val,
                    arm=arm,
                    **populations(group),
                    **{
                        k: s.get(k)
                        for k in (
                            "available",
                            "abstentions",
                            "known_outcomes",
                            "statistical_dnps",
                            "unknown_outcomes",
                            "graded",
                            "scored_games",
                            "scored_players",
                            "binary_brier",
                            "natural_log_loss",
                            "mean_over",
                            "observed_over",
                            "calibration_bias",
                            "auc",
                        )
                    },
                    shape=diagnostic(group, arm, "final"),
                )
            )
    return out


def confidence_cells(rows, arm, view):
    groups = defaultdict(list)
    for r in rows:
        p, y = r["laws"][arm], r[view]
        if p is None or y not in (0, 1):
            continue
        for side in ("over", "under", "chosen"):
            if side == "chosen" and p == 0.5:
                continue
            over = side == "over" or side == "chosen" and p > 0.5
            confidence = p if over else 1 - p
            groups[side, EDGES[bucket(confidence)]].append((r, int(bool(y) == over)))
    cells = reliability_rows(rows, arm, view)
    for c in cells:
        if c["group"] == "bin":
            entries = groups[c["side"], c["low"]]
            c["game_ci95"] = interval(entries)
        c["coverage_of_issued_with_outcome"] = c["graded"] / c["issued"] if c["issued"] else None
        c["hits"] = round(c["observed_hit"] * c["graded"]) if c["graded"] else 0
    return cells


def ordinary(rows, arm, view):
    result = []
    tied = sum(r["laws"][arm] == 0.5 for r in rows)
    missing = sum(r["laws"][arm] is None for r in rows)
    for over in (True, False):
        issued = [
            r
            for r in rows
            if r["laws"][arm] is not None and (r["laws"][arm] > 0.5 if over else r["laws"][arm] < 0.5)
        ]
        known = [r for r in issued if r[view] in (0, 1)]
        wins = sum((r[view] == 1) == over for r in known)
        result.append(
            dict(
                arm=arm,
                side="over" if over else "under",
                view=view,
                eligible=len(rows),
                issued=len(issued),
                tied=tied,
                source_missing=missing,
                graded=len(known),
                games=len({r["g"] for r in known}),
                players=len({r["p"] for r in known}),
                wins=wins,
                losses=len(known) - wins,
                dnp=sum(r[view] == "dnp" for r in issued),
                unresolved=sum(r[view] == "unknown" for r in issued),
                game_ci95=interval([(r, int((r[view] == 1) == over)) for r in known]),
            )
        )
    return result


def aggregate(rows, fit):
    arms = sorted(rows[0]["laws"])
    reports = []
    confidence = []
    comparisons = []
    for view in VIEWS:
        for category in ("all", *NUMERIC):
            group = rows if category == "all" else [r for r in rows if r["k"] == category]
            for arm in arms:
                metric = score(group, arm, view)
                reports.append(
                    dict(
                        category=category,
                        arm=arm,
                        view=view,
                        **metric,
                        calibration_fit="unweighted linear diagnostic on labelled probability scale; constant law slope unidentified",
                        shape=diagnostic(group, arm, view),
                    )
                )
            for candidate in (FIXED, CENTER):
                for reference in [a for a in arms if a not in (FIXED, CENTER)]:
                    with_intervals = (
                        category == "all" or view == "final" and reference in ("neutral", "1_cal")
                    )
                    comparisons.append(
                        dict(
                            category=category,
                            **comparison(
                                group, candidate, reference, view, "game" if with_intervals else "plain"
                            ),
                        )
                    )
            for arm in ("1_cal", "0_cal", "neutral", FIXED, CENTER):
                confidence.extend(
                    dict(view=view, category=category, arm=arm, **c)
                    for c in confidence_cells(group, arm, view)
                )
    final = Counter(r["final"] for r in rows)
    later = Counter(r["later"] for r in rows)
    orig = Counter(r["original"] for r in rows)
    masks = Counter(r["anchor_basis"] for r in rows)
    calib = [
        dict(
            category=k.split("|")[0],
            strength=k.split("|")[1],
            **{field: v[field] for field in ("n", "games", "overs", "unders")},
            scope="W8 calibrated" if v["d"] is not None else "source raw fallback",
        )
        for k, v in sorted(fit["intercepts"].items())
    ]
    return dict(
        editions={
            key: {
                "over": v[1],
                "under": v[0],
                "statistical_dnp": v["dnp"],
                "unknown": v["unknown"],
                "push": v["push"],
            }
            for key, v in (("original", orig), ("first_correction", later), ("final", final))
        },
        anchors=dict(masks),
        score_panels=reports,
        ordinary_directions=[
            r
            for view in VIEWS
            for arm in ("1_cal", "0_cal", "neutral", FIXED, CENTER)
            for r in ordinary(rows, arm, view)
        ],
        primary=[comparison(rows, a, b, "final", "primary") for a, b in PRIMARY],
        compatible_unchanged_controls=comparisons,
        registered_subgroups=strata(rows),
        original_calibration_support=calib,
        residual_bank_diagnostics=residual_checks(rows, fit),
        interpretations=dict(
            probability="Binary squared error on P(Over); natural log with infinite flag for zero realized mass, conditional statistical outcomes on exact stored half-points.",
            decomposition="Brier(q) minus 0.25 equals mean[(q-0.5)^2] minus 2 mean[(q-0.5)(y-0.5)]. The second term contains both directional prevalence and discrimination.",
            dispersion="Mean squared errors versus submitted Bernoulli variances diagnose probability calibration. The independent yard/count residual table checks actual-minus-point variability against the saved W6–7 bank and its inclusive rank-based 10th/90th empirical endpoints. Neither comparison establishes causation.",
            peer_support="Archived H1 records do not contain exact original Classic membership or leave-one-game-out support. Earlier player/defense/opportunity history counts exist only where previously reconstructed. Missing strata and distinct origins remain explicit.",
            uncertainty="Five primary contrasts at final labels use 4,000 whole NFL game draws, seed 20261203, two-sided 99% familywise percentile bounds. Other intervals use 2,000 whole-game draws and are nominal. Uncertainty at thresholds <2 games is withheld. Four development-exposed weeks.",
            price_and_action="Owner-specific paired odds and venue action require evidence at the original cutoff. No statistical DNP implies bookmaker void.",
        ),
    ), confidence
