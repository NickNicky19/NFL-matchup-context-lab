"""Fixed, chronological history-window comparisons for qualified expanded statistical targets."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import gzip
import json
import math
from pathlib import Path

import numpy as np

from .expanded_controls import allowed_targets
from .expanded_controls_rating import exact_rating
from .rs_extremes import NO_QUAL, observed
from .rs_period_eval_inputs import canonical, digest, write_gzip
from .rs_period_eval_model import (
    TARGETS,
    donor,
    expand,
    periods,
    period_value,
    thresholds,
)
from .tactical_credits import team

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section77/expanded-registration.json"
REG_SHA = "e5576382ed929d7c46ab6550065701b0c8400075c94a618b9c5114930dc3b4d3"
SEQUENCES = {"rb_first_five", "receiver_longest"}
NAN = float("nan")


@dataclass(frozen=True)
class Spec:
    target: str
    period: str
    cut: float
    role: str


def specifications():
    for target, (role, _, _, _) in TARGETS.items():
        for per, cut in zip(periods(target), thresholds(target), strict=True):
            yield Spec(target, per, cut, role)
        if role in ("RB", "QB"):
            yield Spec(target, "FULL", thresholds(target)[-1], role)
    for target, cut, role in (
        ("rb_first_five", 20, "RB"),
        ("receiver_longest", 20, "RB/TE/WR"),
        ("longest_completion", 30, "QB"),
        ("longest_rush", 15, "RB"),
        ("passer_rating", 90, "QB"),
        ("completion_pct", 60, "QB"),
        ("pass_yards_per_attempt", 7, "QB"),
        ("sacks_taken", 2, "QB"),
        ("halves_100", 1, "QB"),
        ("rush_yards_per_carry", 4, "RB"),
        ("rec_yards_per_reception", 10, "RB/TE/WR"),
        ("punts", 4, "team"),
    ):
        yield Spec(target, "FULL" if target != "halves_100" else "REG", cut, role)


def ratio(a, b, scale=1):
    return a / b * scale if a is not None and b is not None and b > 0 else None


def measurement(r, spec, firsts):
    """Return (qualification, signed value) or None for an unavailable observation."""
    t, per = spec.target, spec.period
    if t in SEQUENCES:
        v = observed(r, t)
        if v is None:
            return None
        return (0, None) if v[1] == NO_QUAL else (1, v[1])
    if t in TARGETS:
        if per == "FULL":
            value = period_value(r, per, TARGETS[t][1])
        else:
            dv = donor(r, t, firsts)
            value = expand(dv.yards)[periods(t).index(per)] if dv else None
    else:
        f = r["periods"]["FULL"]
        if t == "passer_rating":
            value = exact_rating(
                *(
                    f[k]
                    for k in ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int")
                )
            )
        elif t == "completion_pct":
            value = ratio(f["pass_cmp"], f["pass_att"], 100)
        elif t == "pass_yards_per_attempt":
            value = ratio(f["pass_yd"], f["pass_att"])
        elif t == "rush_yards_per_carry":
            value = ratio(f["rush_yd"], f["rush_att"])
        elif t == "rec_yards_per_reception":
            value = ratio(f["rec_yd"], f["rec"])
        elif t == "punts":
            value = period_value(r, "FULL", "punts")
        elif t == "sacks_taken":
            value = f[t]
        else:
            value = r[t]
    return None if value is None else (1, value)


def encoded(measure, spec):
    q, y = measure
    return (
        y if q else 0.0,
        q,
        int(bool(q) and y >= spec.cut),
        *[int(q and y == i and spec.target == "halves_100") for i in range(3)],
    )


class Series:
    """One observation per unit of recency, including one averaged vector per defense game."""

    def __init__(self, units):
        units = sorted(units, key=lambda u: (u[0], u[1]))
        if len({event for _, event, _ in units}) != len(units):
            raise ValueError("Duplicate donor game")
        self.weeks = np.array([w for w, _, _ in units], dtype=int)
        self.values = np.asarray([v for _, _, v in units], dtype=float).reshape(-1, 6)
        self.prefix = np.vstack([np.zeros(6), self.values.cumsum(axis=0)])
        self.cache = {}

    def law(self, week, kind="all", n=0):
        key = week, kind, n
        if key not in self.cache:
            end = int(np.searchsorted(self.weeks, week))
            begin = 0
            if kind == "count":
                begin = end - n
            if kind == "cal":
                begin = int(np.searchsorted(self.weeks, week - n)) if week > n else end
            size = end - begin
            if begin < 0 or size < 3:
                result = None
            elif kind == "decay":
                weights = np.exp2(-np.arange(size - 1, -1, -1, dtype=float) / n)
                result = (
                    weights @ self.values[begin:end] / weights.sum(),
                    weights.sum() ** 2 / (weights @ weights),
                )
            else:
                result = ((self.prefix[end] - self.prefix[begin]) / size, float(size))
            self.cache[key] = result
        return self.cache[key]


def make_sources(rows, spec, firsts):
    own, defense, league = (
        defaultdict(list),
        defaultdict(lambda: defaultdict(list)),
        defaultdict(lambda: defaultdict(list)),
    )
    measured, seen = {}, set()
    for r in rows:
        role, player = r.get("position", "team"), r.get("gsis_id", "")
        if role not in spec.role.split("/"):
            continue
        season, event, club, week = r["season"], r["event"], r["team"], r["week"]
        identity = season, event, club, role, player
        if identity in seen:
            raise ValueError("Repeated source identity")
        seen.add(identity)
        m = measurement(r, spec, firsts)
        if m is None:
            continue
        measured[identity] = m
        v = encoded(m, spec)
        own[season, club, role, player].append((week, event, v))
        defense[season, r["opponent"], role][week, event].append(v)
        league[season, role][week, event].append(v)

    def grouped(groups):
        return {
            k: Series([(w, e, np.mean(sorted(v), axis=0)) for (w, e), v in g.items()])
            for k, g in groups.items()
        }

    return (
        {k: Series(v) for k, v in own.items()},
        grouped(defense),
        grouped(league),
        measured,
    )


def add_variant(name, own, defense=None):
    return name, own, defense


ALL = ("all", 0)
ARMS = [
    add_variant("own_all", ALL),
    add_variant("defense_all", None, ALL),
    add_variant("all_mix", ALL, ALL),
    add_variant("league", None),
    add_variant("prior_season_shrink3", ALL),
]
ARMS += [add_variant(f"cal{k}", ("cal", k), ("cal", k)) for k in range(2, 13)]
ARMS += [add_variant(f"own{k}_defall", ("count", k), ALL) for k in range(3, 13)]
ARMS += [add_variant(f"ownall_def{k}", ALL, ("count", k)) for k in range(4, 13)]
ARMS += [
    add_variant(f"own{a}_def{b}", ("count", a), ("count", b))
    for a in (4, 8, 12)
    for b in (4, 8, 12)
]
ARMS += [add_variant(f"decay{k}", ("decay", k), ("decay", k)) for k in (3, 6)]

STRONG = (
    "league",
    "opportunity",
    "provider_opportunity",
    "opponent",
    "player",
    "mix",
    "own8",
    "defense8",
    "raw_provider",
)
NAMES = [row[0] for row in ARMS] + ["saved_" + s for s in STRONG]
INDEX = {n: i for i, n in enumerate(NAMES)}
# point, P(joint event), P(qualification), P(count=0/1/2), effective own/defense games
WIDTH = 8


def prediction(week, season, own, opposing, league, previous, target):
    preds = np.full((len(NAMES), WIDTH), np.nan)
    for i, (name, own_config, defense_config) in enumerate(ARMS):
        a = (
            own.law(week, *own_config)
            if own is not None and own_config is not None
            else None
        )
        b = (
            opposing.law(week, *defense_config)
            if opposing is not None and defense_config is not None
            else None
        )
        if (own_config is not None and a is None) or (
            defense_config is not None and b is None
        ):
            continue
        if name == "league":
            pooled = league.law(week) if league is not None else None
            if not pooled:
                continue
            v = pooled[0]
        elif name == "prior_season_shrink3":
            old = previous.law(19) if previous is not None and season == 2026 else None
            if not old:
                continue
            v = (a[0] * a[1] + old[0] * 3) / (a[1] + 3)
        elif a is not None and b is not None:
            v = (a[0] + b[0]) / 2
        else:
            v = (a if a is not None else b)[0]
        preds[i, :3] = (
            v[0] / v[1] if v[1] > 0 else NAN,
            np.clip(v[2], 0, 1),
            np.clip(v[1], 0, 1),
        )
        if target == "halves_100":
            preds[i, 3:6] = np.clip(v[3:], 0, 1)
        preds[i, 6:] = (a[1] if a else NAN, b[1] if b else NAN)
    return preds


def read_gzip(file):
    with gzip.open(file, "rt") as io:
        for line in io:
            yield json.loads(line)


def verified_sequences(base):
    independent = json.loads(
        (ROOT / "reports/section77/expanded-provider-source-binding.json").read_bytes()
    )
    verified = base / "extremes/verified/case-laws.ndjson.gz"
    if digest(verified) != independent["additional"]["sha256"]:
        raise ValueError("Changed independent supplemental provider artifact")
    old = read_gzip(base / "extremes/case-laws.ndjson.gz")
    for initial, retained in zip(old, read_gzip(verified), strict=True):
        for field in initial:
            if (
                field != "support"
                and field != "forecasts"
                and initial[field] != retained[field]
            ):
                raise ValueError(f"Sequence case identity or actual changed: {field}")
        common = {
            k: v
            for k, v in retained["forecasts"].items()
            if k != "provider_opportunity"
        }
        if initial["forecasts"] != common:
            raise ValueError("Original saved distribution changed")
        yield retained


def read_saved(base):
    saved = {}
    for family, path in (
        ("extreme", "extremes/case-laws.ndjson.gz"),
        ("period", "period-eval/period-eval-cases.ndjson.gz"),
    ):
        for r in (
            verified_sequences(base) if family == "extreme" else read_gzip(base / path)
        ):
            cells = {}
            for name, cell in r["forecasts"].items():
                if name not in STRONG:
                    continue
                if family == "extreme":
                    cells[name] = (
                        cell["conditional_point"],
                        cell["joint_thresholds"][1],
                        cell["qualification"],
                    )
                else:
                    cells[name] = (cell["point"], cell["p"], 1.0)
            key = (
                r["season"],
                r["event"],
                r["team"],
                r["role"],
                r["player"] or "",
                r["target"],
                r.get("period", "FULL"),
            )
            if key in saved:
                raise ValueError("Repeated saved law")
            saved[key] = (r["actual"], cells)
    for r in read_gzip(base / "period-eval/provider-full-cases.ndjson.gz"):
        if not r["linked"] or r["raw_provider"] is None:
            continue
        target = {"pass_yd": "qb_pass", "rush_yd": "rb_rush"}[r["category"]]
        k = 2026, r["game"], r["team"], r["role"], r["gsis"], target, "FULL"
        if k in saved:
            raise ValueError("Duplicate exact provider case")
        saved[k] = (r["actual"], {"raw_provider": (r["raw_provider"], None, None)})
    return saved


def frames(players, teams, schedule):
    by_season = defaultdict(list)
    for year, last in [(2025, 18), (2026, 12)]:
        for week in range(5, last + 1):
            clubs = {}
            for e, r in sorted(schedule.items()):
                if (int(r["season"]), int(r["week"])) == (year, week):
                    a, h = team(r["away_team"]), team(r["home_team"])
                    if a in clubs or h in clubs:
                        raise ValueError("Conflicting schedule")
                    clubs[a], clubs[h] = (e, h), (e, a)
            prior = [r for r in players if r["season"] == year and r["week"] < week]
            roster = [
                (t, role, p) for t, role, p, _ in allowed_targets(week, prior, clubs)
            ] + [(t, "team", "") for t in sorted(clubs)]
            for t, role, p in roster:
                ev, op = clubs[t]
                by_season[year].append((year, week, ev, t, op, role, p))
    return by_season


def eval_panel(targets, spec, sources, saved):
    own, defense, league, actuals = sources
    keys = [k for k in targets if k[5] in spec.role.split("/")]
    forecast = np.empty((len(keys), len(NAMES), WIDTH))
    outcome = np.full((len(keys), 3), np.nan)
    overlaps = 0
    for i, (year, week, event, t, opp, role, p) in enumerate(keys):
        ix = year, event, t, role, p
        measured = actuals.get(ix)
        if measured is not None:
            qualifies, y = measured
            outcome[i] = [
                NAN if y is None else y,
                int(bool(qualifies) and y >= spec.cut),
                qualifies,
            ]
        forecast[i] = prediction(
            week,
            year,
            own.get((year, t, role, p)),
            defense.get((year, opp, role)),
            league.get((year, role)),
            own.get((year - 1, t, role, p)),
            spec.target,
        )
        previous = saved.get((*ix, spec.target, spec.period))
        if previous:
            old, labelled = previous
            observed_value = measured[1] if measured else None
            if old == NO_QUAL:
                if measured != (0, None):
                    raise ValueError("Saved sequence nonqualification differs")
            elif old != observed_value:
                # Period parent allowed a known yardage even when a donor lacked an
                # attempt. Keep this target grade, preserving the stricter donor rule.
                if old is not None and measured is None and spec.target in TARGETS:
                    outcome[i] = [old, int(old >= spec.cut), 1]
                else:
                    raise ValueError(
                        f"Saved actual changed: {spec.target} {spec.period}"
                    )
            for name, pcs in labelled.items():
                forecast[i, INDEX["saved_" + name], :3] = [
                    NAN if v is None else v for v in pcs
                ]
            overlaps += 1
    return keys, outcome, forecast, overlaps


def finite(x):
    x = float(x)
    return round(x, 8) if math.isfinite(x) else None


def intervals(delta, groups, primary=False):
    sums = np.bincount(groups, weights=delta)
    sizes = np.bincount(groups)
    valid = sizes > 0
    sums, sizes = sums[valid], sizes[valid]
    k = len(sums)
    if k < 2:
        return None
    if primary:
        rng = np.random.default_rng(7713)
        ids = rng.integers(k, size=(4000, k))
        ds = sums[ids].sum(axis=1) / sizes[ids].sum(axis=1)
        return [finite(v) for v in np.quantile(ds, [0.05 / 16, 1 - 0.05 / 16])]
    center = sum(sums) / sum(sizes)
    se = np.sqrt(k / (k - 1) * np.sum((sums - center * sizes) ** 2)) / sum(sizes)
    return [
        finite(center - 1.959963984540054 * se),
        finite(center + 1.959963984540054 * se),
    ]


def pair_row(
    spec, year, a, b, metric, methods, mask, losses, names, indices, primary=False
):
    weeks, games, people = indices
    use = mask & np.isfinite(losses[:, a]) & np.isfinite(losses[:, b])
    nc = int(use.sum())
    core = dict(
        season=year,
        target=spec.target,
        role=spec.role,
        period=spec.period,
        model=names[a],
        reference=names[b],
        metric=metric,
        eligible=len(mask),
        matched=nc,
        model_scored=int(np.isfinite(losses[:, a]).sum()),
        reference_scored=int(np.isfinite(losses[:, b]).sum()),
        weeks=sorted(map(int, np.unique(weeks[use]))),
        games=int(len(np.unique(games[use]))),
        players=int(len(set(people[use]) - {""})),
        level=0.99375 if primary else 0.95,
    )
    if nc:
        x, y = losses[use, a], losses[use, b]
        delta = x - y
        core.update(
            model_value=finite(x.mean()),
            reference_value=finite(y.mean()),
            difference=finite(delta.mean()),
            game_interval=intervals(delta, games[use], primary),
            week_interval=intervals(delta, weeks[use], primary),
        )
    else:
        core.update(
            model_value=None,
            reference_value=None,
            difference=None,
            game_interval=None,
            week_interval=None,
        )
    core["comparison"] = methods
    core["evidence"] = (
        "Exposed retrospective statistical threshold. No original price, issuance, settlement or prospective validation."
    )
    return core


def other_paired_scores(metric, forecasts, i, j, outcomes, use, games, weeks):
    """Report complementary estimands on the same matched threshold or numeric cohort."""
    if not use.any():
        return {}
    a, b = forecasts[use, i], forecasts[use, j]

    def line(score, ref, center=None, influence=None):
        d = score - ref if influence is None else influence
        c = d.mean() if center is None else center
        shift = c - d.mean()

        def ci(g):
            bounds = intervals(d, g)
            return [finite(n + shift) for n in bounds] if bounds is not None else None

        return dict(
            difference=finite(c),
            game_interval=ci(games[use]),
            week_interval=ci(weeks[use]),
        )

    if metric == "MAE":
        y = outcomes[use, 0]
        err, ref = a[:, 0] - y, b[:, 0] - y
        rms, rmr = float(np.sqrt(np.mean(err**2))), float(np.sqrt(np.mean(ref**2)))
        delta = (err**2 - rms**2) / (2 * rms) if rms else err * 0.0
        delta -= (ref**2 - rmr**2) / (2 * rmr) if rmr else ref * 0.0
        return dict(
            rmse=dict(
                model=finite(rms),
                reference=finite(rmr),
                **line(err, ref, rms - rmr, delta),
            ),
            bias=dict(
                model=finite(err.mean()), reference=finite(ref.mean()), **line(err, ref)
            ),
        )
    h = outcomes[use, 1]
    pm, pr = a[:, 1], b[:, 1]
    m, r = np.where(h > 0, pm, 1 - pm), np.where(h > 0, pr, 1 - pr)

    def cl(probs, known):
        return dict(
            wins=int((((probs > 0.5) == h) & known).sum()),
            losses=int((((probs > 0.5) != h) & known).sum()),
        )

    decisive = (pm != 0.5) & (pr != 0.5)
    dirs = dict(
        matched=int(decisive.sum()), model=cl(pm, decisive), reference=cl(pr, decisive)
    )
    zeros = [int((m == 0).sum()), int((r == 0).sum())]

    def loss(probs, count):
        return None if count else finite(-np.log(probs).mean())

    ll = dict(
        model=loss(m, zeros[0]),
        reference=loss(r, zeros[1]),
        model_zero_mass=zeros[0],
        reference_zero_mass=zeros[1],
        difference=None,
        game_interval=None,
        week_interval=None,
    )
    if sum(zeros) == 0:
        ll.update(line(-np.log(m), -np.log(r)))
    return dict(log_loss=ll, common_directions=dirs)


def window_pairs():
    pairs = {}
    for name in NAMES:
        if name != "all_mix":
            pairs[name, "all_mix"] = "against all earlier"
    for template, lo in [("cal{}", 2), ("own{}_defall", 3), ("ownall_def{}", 4)]:
        for k in range(lo + 1, 13):
            pairs[template.format(k), template.format(k - 1)] = "adjacent windows"
    pairs["all_mix", "own_all"] = "incremental defense"
    pairs["prior_season_shrink3", "own_all"] = (
        "same-franchise and role previous-season carryover"
    )
    return pairs


def score_row(pred, outcomes, week, events, people):
    y, h, q = outcomes.T
    x, prob, qp = pred[:, :3].T
    by = np.isfinite(x) & np.isfinite(y)
    bh = np.isfinite(prob) & np.isfinite(h)
    bq = np.isfinite(qp) & np.isfinite(q)
    decided = bh & (prob != 0.5)
    hits = (prob > 0.5) == h
    err = x[by] - y[by]
    hitp = prob[bh]
    lik = np.where(h[bh] > 0, hitp, 1 - hitp)
    with np.errstate(divide="ignore", invalid="ignore"):
        ll = -np.log(lik)
    qerr = (qp[bq] - q[bq]) ** 2
    confidence = np.maximum(prob, 1 - prob)
    scores = dict(
        eligible=len(y),
        numerical_available=int(np.isfinite(x).sum()),
        threshold_available=int(np.isfinite(prob).sum()),
        known_joint_outcomes=int(np.isfinite(h).sum()),
        known_numeric_outcomes=int(np.isfinite(y).sum()),
        scored_points=int(by.sum()),
        scored_probabilities=int(bh.sum()),
        graded_directions=int(decided.sum()),
        directed=int((np.isfinite(prob) & (prob != 0.5)).sum()),
        known_qualifying=int(np.nansum(q)),
        zero_mass_errors=int((lik == 0).sum()),
        wins=int((hits & decided).sum()),
        losses=int((~hits & decided).sum()),
        over_wins=int(((prob > 0.5) & (h == 1)).sum()),
        over_losses=int(((prob > 0.5) & (h == 0)).sum()),
        under_wins=int(((prob < 0.5) & (h == 0)).sum()),
        under_losses=int(((prob < 0.5) & (h == 1)).sum()),
        distinct_games=int(len(set(events[by | bh]))),
        distinct_players=int(len(set(people[by | bh]) - {""})),
        scored_weeks=list(map(int, np.unique(week[by | bh]))),
        mae=finite(np.mean(np.abs(err))) if len(err) else None,
        bias=finite(err.mean()) if len(err) else None,
        rmse=finite(np.sqrt(np.mean(err**2))) if len(err) else None,
        binary_brier=finite(np.mean((hitp - h[bh]) ** 2)) if len(lik) else None,
        log_loss=finite(np.mean(ll)) if len(lik) else None,
        log_loss_state=(
            "infinite" if (lik == 0).any() else "finite" if len(lik) else "unsupported"
        ),
        qualification_brier=finite(np.mean(qerr)) if len(qerr) else None,
        own_effective_sample_mean=finite(np.mean(pred[:, 6][np.isfinite(pred[:, 6])]))
        if np.isfinite(pred[:, 6]).any()
        else None,
        defense_effective_sample_mean=finite(
            np.mean(pred[:, 7][np.isfinite(pred[:, 7])])
        )
        if np.isfinite(pred[:, 7]).any()
        else None,
    )
    classes = pred[:, 3:6]
    mc = np.isfinite(y) & np.isfinite(classes).all(axis=1)
    if mc.any():
        obs = np.eye(3)[y[mc].astype(int)]
        sums = ((obs - classes[mc]) ** 2).sum(axis=1)
        pmass = (classes[mc] * obs).sum(axis=1)
        scores.update(
            multiclass_sum_brier=finite(sums.mean()),
            multiclass_zero_mass=int((pmass == 0).sum()),
            multiclass_log_loss=None
            if (pmass == 0).any()
            else finite(-np.log(pmass).mean()),
        )
    if len(np.unique(week)) > 1:
        scores["confidence"] = [
            dict(
                threshold=c,
                issued=int((confidence >= c).sum()),
                graded=int((decided & (confidence >= c)).sum()),
                wins=int((hits & decided & (confidence >= c)).sum()),
                games=len(set(events[decided & (confidence >= c)])),
            )
            for c in (0.80, 0.85, 0.90)
        ]
    return scores


def summarize_panel(spec, year, keys, outcomes, forecasts):
    weeks = np.array([k[1] for k in keys])
    ev = np.array([k[2] for k in keys])
    people = np.array([k[6] for k in keys])
    _, game_index = np.unique(ev, return_inverse=True)
    months = np.unique(weeks)
    lookup = (weeks, game_index, people)
    panel = dict(
        season=year,
        target=spec.target,
        role=spec.role,
        period=spec.period,
        threshold=spec.cut,
    )
    scores = []
    for i, name in enumerate(NAMES):
        if name.startswith("saved_") and not np.isfinite(forecasts[:, i, :3]).any():
            continue
        for w in [0, *months]:
            m = (weeks == w) if w else np.ones(len(keys), dtype=bool)
            scores.append(
                dict(
                    panel,
                    model=name,
                    week=int(w),
                    **score_row(
                        forecasts[m, i, :], outcomes[m, :], weeks[m], ev[m], people[m]
                    ),
                )
            )
    mae = np.abs(forecasts[:, :, 0] - outcomes[:, None, 0])
    brier = (forecasts[:, :, 1] - outcomes[:, None, 1]) ** 2
    primary, pairs = [], []
    for metric, losses in (("MAE", mae), ("binary Brier", brier)):
        all_rows = np.ones(len(keys), dtype=bool)
        # In a 2026 <=W12 evaluation there are explicitly zero common cases for the full calendar-12 family.
        common = np.isfinite(
            losses[:, [INDEX[f"cal{k}"] for k in range(3, 13)] + [INDEX["all_mix"]]]
        ).all(axis=1)
        for (a, b), reason in window_pairs().items():
            if a.startswith("saved_") and not np.isfinite(losses[:, INDEX[a]]).any():
                continue
            row = pair_row(
                spec,
                year,
                INDEX[a],
                INDEX[b],
                metric,
                reason,
                all_rows,
                losses,
                NAMES,
                lookup,
            )
            joint = np.isfinite(losses[:, INDEX[a]]) & np.isfinite(losses[:, INDEX[b]])
            row["additional_matched_scores"] = other_paired_scores(
                metric,
                forecasts,
                INDEX[a],
                INDEX[b],
                outcomes,
                joint,
                game_index,
                weeks,
            )
            pairs.append(row)
            if (
                spec.target in SEQUENCES
                and metric == "binary Brier"
                and a in ("cal4", "cal8")
                and b == "all_mix"
            ):
                primary.append(
                    pair_row(
                        spec,
                        year,
                        INDEX[a],
                        INDEX[b],
                        metric,
                        reason,
                        all_rows,
                        losses,
                        NAMES,
                        lookup,
                        primary=True,
                    )
                )
        for k in range(3, 13):
            pairs.append(
                pair_row(
                    spec,
                    year,
                    INDEX[f"cal{k}"],
                    INDEX["all_mix"],
                    metric,
                    "joint calendar 3-12 intersection",
                    common,
                    losses,
                    NAMES,
                    lookup,
                )
            )
        # Compare the maximum available window on an identical within-week mask.
        # This explicitly excludes later, unavailable window lengths from the mask.
        for w in months:
            largest = min(12, int(w) - 1)
            if largest < 3:
                continue
            comp = [INDEX[f"cal{k}"] for k in range(3, largest + 1)] + [
                INDEX["all_mix"]
            ]
            group = (weeks == w) & np.isfinite(losses[:, comp]).all(axis=1)
            for k in range(3, largest + 1):
                result = pair_row(
                    spec,
                    year,
                    INDEX[f"cal{k}"],
                    INDEX["all_mix"],
                    metric,
                    "weekly available-window common intersection",
                    group,
                    losses,
                    NAMES,
                    lookup,
                )
                result.update(
                    week=int(w),
                    eligible=int((weeks == w).sum()),
                    model_scored=int(
                        np.isfinite(losses[weeks == w, INDEX[f"cal{k}"]]).sum()
                    ),
                    reference_scored=int(
                        np.isfinite(losses[weeks == w, INDEX["all_mix"]]).sum()
                    ),
                )
                pairs.append(result)
    return scores, pairs, primary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--evidence",
        type=Path,
        required=True,
        help="Root containing audit4/expanded and ranking-supplement inputs.",
    )
    ap.add_argument("--private", type=Path, required=True)
    ap.add_argument("--public", type=Path, required=True)
    ap.add_argument(
        "--minimized-schedule", action="store_true",
        help="Verify the separate hash of the owner-export schedule containing only game, teams, season and week.",
    )
    args = ap.parse_args()
    if digest(REG) != REG_SHA:
        raise ValueError("Protocol changed")
    locks = json.loads(REG.read_bytes())["source_locks"]
    for rel, h in locks.items():
        if args.minimized_schedule and rel == "audit4/expanded/derived_schedule.json":
            # This exact four-field projection was verified against the full registered schedule.
            h = "9fa097d1b115d3098baecdb915ad60979e388a11a65f4e65feb73b49bf10d117"
        if digest(args.evidence / rel) != h:
            raise ValueError(f"Input hash mismatch: {rel}")
    args.private.mkdir(exist_ok=True, parents=True)
    args.public.mkdir(exist_ok=True, parents=True)
    before = args.evidence / "audit4/expanded"
    players, clubs, schedule = [
        json.loads((before / f"derived_{kind}.json").read_bytes())
        for kind in ["players", "teams", "schedule"]
    ]
    rs = args.evidence / "ranking-supplement"
    first = {
        (r["event"], r["team"]): r
        for r in read_gzip(rs / "period-eval/first-five-evidence.ndjson.gz")
    }
    bound = read_saved(rs)
    seasons = frames(players, clubs, schedule)
    all_scores, all_pairs, primary = [], [], []
    files = {}
    for spec in specifications():
        data = clubs if spec.role == "team" else players
        src = make_sources(data, spec, first)
        for year, frame in seasons.items():
            keys, outcomes, forecast, overlap = eval_panel(frame, spec, src, bound)
            stem = f"{year}-{spec.target}-{spec.period}"
            body = args.private / (stem + ".npz")
            np.savez_compressed(
                body,
                keys=np.asarray(keys, dtype="U"),
                outcomes=outcomes,
                forecast=forecast,
                arms=np.asarray(NAMES),
                fields=np.array(
                    [
                        "point",
                        "threshold_p",
                        "qualify_p",
                        "class0",
                        "class1",
                        "class2",
                        "own_ess",
                        "def_ess",
                    ]
                ),
            )
            s, p, pr = summarize_panel(spec, year, keys, outcomes, forecast)
            all_scores.extend(s)
            all_pairs.extend(p)
            primary.extend(pr)
            files[body.name] = dict(
                sha256=digest(body), frame=len(keys), parent_rows_reopened=overlap
            )
    outputs = {}
    for name, rows in [("scores", all_scores), ("pairs", all_pairs)]:
        f = args.public / f"expanded-{name}.ndjson.gz"
        write_gzip(f, rows)
        outputs[f.name] = dict(sha256=digest(f), rows=len(rows))
    summary = dict(
        provider_source_binding_sha256=digest(
            ROOT / "reports/section77/expanded-provider-source-binding.json"
        ),
        registration="s77-expanded-window-laws-v1",
        registration_sha256=REG_SHA,
        source_locks=locks,
        window_pairs_uncertainty="Primary intervals are percentile paired game/week cluster bootstraps with 4,000 draws and Bonferroni across eight. Secondary intervals are descriptive 95% cluster-sandwich normal intervals (fewer than two blocks yields no interval). Small week counts, recurring subjects and overlapping history qualify precision.",
        metrics="Each pair uses identical scored subjects. Positive loss differences favor the reference. Own-policy tables separate per-period games and season aggregates. Means use available cases. Financial, book and venue contracts are unspecified. No line, sale, issued recommendation or wager.",
        saved_source_reopening="Original supplement cases and frozen strong controls reopened by exact identity. Positive appearance and zero credit differ. Historical schedule and credits are retrospective, not authenticated row-level pregame inputs.",
        arms=NAMES,
        aggregate_files=outputs,
        case_files=files,
        rows=primary,
    )
    (args.public / "expanded-primary.json").write_bytes(canonical(summary))
    print(
        f"{len(primary)} primary contrasts, {len(all_pairs)} matched comparisons, {len(all_scores)} own-policy rows, {len(files)} private panels",
        flush=True,
    )


if __name__ == "__main__":
    main()
