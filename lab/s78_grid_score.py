"""Grade frozen Section 78 window factors and preserve empty grid cells and matched comparisons."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from itertools import product
import gzip
import json
from pathlib import Path

import numpy as np

from . import s77_windows as w
from .s77_recency_strata import snap_group
from .s78_grid import CLOCKS, BAND_ORDER, ROOT, REGISTRATION, designs

SECONDARY = ROOT / "reports/section78/grid-secondary-registration.json"
BAND_CONTROLS = (
    "player_exact",
    "defense_same_role",
    "defense_comparable",
    "mixed",
    "literal_provider",
    "production_allowance_mean",
    "provider_mixed_agreement",
    "provider_dispersion_gate",
)
BAND_COLUMNS = (
    "eligible",
    "known",
    "actual_over",
    "actual_under",
    "dnp",
    "unknown",
) + tuple(
    f"{c}_{stat}"
    for c in BAND_CONTROLS
    for stat in ("issued", "decided", "wins", "matched_actual_over")
)
STABILITY = ("stable", "rising", "falling", "insufficient")


def avg(values):
    return round(float(np.mean(values)), 9) if len(values) else None


def side(values):
    return np.where(values > 5e-13, 1, np.where(values < -5e-13, -1, 0))


def size(mask):
    return int(np.count_nonzero(mask))


def distinct(vals, mask):
    return len(np.unique(vals[mask]))


def numeric_metrics(target, point, prob, line):
    supported = np.isfinite(prob)
    known = np.isfinite(target)
    matched = supported & known
    obs = target[matched]
    pred = prob[matched]
    err = point[matched] - obs
    outcome = (obs > line[matched]).astype(float)
    mass = np.where(outcome, pred, 1 - pred)
    zero = size(mass <= 0)
    choices = side(prob - 0.5)
    hits = choices == np.sign(target - line)
    issued = choices != 0
    loss = (pred - outcome) ** 2
    return dict(
        eligible=len(line),
        known=size(known),
        supported=size(supported),
        scored=size(matched),
        directions=size(issued),
        abstentions=len(choices) - size(issued),
        over_issued=size(choices == 1),
        under_issued=size(choices == -1),
        over_wins=size((choices == 1) & hits & known),
        over_losses=size((choices == 1) & ~hits & known),
        under_wins=size((choices == -1) & hits & known),
        under_losses=size((choices == -1) & ~hits & known),
        unresolved_issued=size(issued & ~known),
        wins=size(issued & hits & known),
        losses=size(issued & ~hits & known),
        binary_brier=avg(loss),
        multiclass_sum_brier=avg(2 * loss),
        zero_mass=zero,
        log_loss=None if zero else avg(-np.log(mass)),
        mae=avg(abs(err)),
        rmse=round(float(np.sqrt(np.mean(err**2))), 9) if len(err) else None,
        bias=avg(err),
    )


def paired(target, line, point, prob, basepoint, baseprob=None):
    match = np.isfinite(target) & np.isfinite(point) & np.isfinite(basepoint)
    a, b, t = point[match], basepoint[match], target[match]
    ans = dict(
        n=size(match),
        candidate_mae=avg(abs(a - t)),
        baseline_mae=avg(abs(b - t)),
        delta_mae=avg(abs(a - t) - abs(b - t)),
    )
    reference_direction = (
        side(basepoint - line) if baseprob is None else side(baseprob - 0.5)
    )
    choices = side(prob - 0.5)
    directed = match & (choices != 0) & (reference_direction != 0)
    win = side(target - line)
    ans.update(
        directed=size(directed),
        candidate_wins=size(directed & (choices == win)),
        baseline_wins=size(directed & (reference_direction == win)),
    )
    if baseprob is not None:
        observed = (t > line[match]).astype(float)
        a = (prob[match] - observed) ** 2
        b = (baseprob[match] - observed) ** 2
        ans.update(
            candidate_brier=avg(a), baseline_brier=avg(b), delta_brier=avg(a - b)
        )
    return ans, match


def cluster_interval(deltas, groups, min_groups, seed=780148):
    if len(deltas) == 0:
        return None
    names, idx = np.unique(groups, return_inverse=True)
    n = len(names)
    if n < min_groups:
        return None
    sums = np.bincount(idx, weights=deltas)
    counts = np.bincount(idx)
    rng = np.random.default_rng(seed)
    # Every sampled game (or week) carries its entire correlated set of case observations.
    draws = []
    for _ in range(10):
        draws_idx = rng.integers(0, n, (1000, n))
        draws.append(sums[draws_idx].sum(axis=1) / counts[draws_idx].sum(axis=1))
    quant = np.quantile(
        np.concatenate(draws), [0.025, 0.975, 0.025 / 48, 1 - 0.025 / 48]
    )
    return dict(
        clusters=n,
        marginal95=quant[:2].round(9).tolist(),
        family95=quant[2:].round(9).tolist(),
    )


def classify_stability(offers, history):
    by_id = defaultdict(list)
    for r in history:
        if r["appearance"] == "Positive offensive participation":
            by_id[r["season"], r["team"], r["gsis"], r["role"]].append(
                (r["week"], r["game"], r["snaps"])
            )
    for values in by_id.values():
        values.sort()
    return np.array(
        [
            snap_group(
                [
                    v
                    for week, _, v in by_id[
                        o["season"], o["team"], o["gsis"], o["role"]
                    ]
                    if week < o["week"]
                ]
            )
            for o in offers
        ]
    )


def band_stats(bins, target, line, state, cmp):
    # Bin nine is the union of cases missing either production band.
    actual = side(target - line)
    known = np.isfinite(target)

    def aggregate(mask):
        return np.bincount(bins[mask], minlength=10)

    columns = [
        np.bincount(bins, minlength=10),
        aggregate(known),
        aggregate(actual == 1),
        aggregate(actual == -1),
        aggregate(state == "statistical DNP"),
        aggregate(~known & (state != "statistical DNP")),
    ]
    for vote in cmp:
        support = vote != 0
        mask = known & support
        columns.extend(
            (
                aggregate(support),
                aggregate(mask),
                aggregate(mask & (vote == actual)),
                aggregate(mask & (actual == 1)),
            )
        )
    return np.array(columns, dtype=int).T.tolist()


def interval_entry(row, selected, altprob, baseprob, target, line, games, weeks):
    known = (target[selected] > line[selected]).astype(float)
    delta = (altprob[selected] - known) ** 2 - (baseprob[selected] - known) ** 2
    return {
        k: row[k]
        for k in ("edition", "clock", "player_window", "defense_window", "category")
    } | dict(
        matched=len(known),
        games=distinct(games, selected),
        weeks=sorted(np.unique(weeks[selected]).tolist()),
        binary_brier_candidate=avg((altprob[selected] - known) ** 2),
        binary_brier_baseline=avg((baseprob[selected] - known) ** 2),
        difference=avg(delta),
        game_block=cluster_interval(delta, games[selected], 4)
        if distinct(weeks, selected) >= 2
        else None,
        week_block=cluster_interval(delta, weeks[selected], 2)
        if distinct(games, selected) >= 4
        else None,
    )


def score(intake, private, public):
    receipt = json.loads((private / "pregrade.json").read_text())
    names = ("features.npz", "index.ndjson.gz")
    for filename, key in zip(names, ("features_sha256", "index_sha256")):
        if w.digest(private / filename) != receipt[key]:
            raise ValueError("Frozen input changed")
    if receipt["registration"] != w.digest(REGISTRATION):
        raise ValueError("Forecast registration differs")
    protocol = json.loads(REGISTRATION.read_text())
    labels_path = intake / "labels.ndjson.gz"
    if w.digest(labels_path) != protocol["source"]["labels"]:
        raise ValueError("Unqualified outcome revision")
    hist = intake / "history.ndjson.gz"
    if w.digest(hist) != protocol["source"]["history"]:
        raise ValueError("Unqualified snap history")
    offers = list(w.gz_records(private / "index.ndjson.gz"))
    labels = list(w.gz_records(labels_path))
    by_id = {r["offer_id"]: r for r in labels}
    if (
        len(labels) != len(by_id)
        or len(offers) != len(by_id)
        or set(o["offer_id"] for o in offers) != set(by_id)
    ):
        raise ValueError("Duplicate or unbound grading identity")
    label = [by_id[o["offer_id"]] for o in offers]
    with np.load(private / names[0], allow_pickle=False) as packed:
        factor = {name: packed[name] for name in packed.files}
    target = np.array(
        [
            r["actual"]
            if r["offensive_appearance"] and w.number(r["actual"])
            else np.nan
            for r in label
        ],
        dtype=float,
    )
    line = np.array([o["line"] for o in offers])
    if np.any(np.isfinite(target) & (target == line)):
        raise ValueError("Unexpected graded push at a half-point with integer credits")
    state = np.array([r["state"] for r in label])
    ed = np.array([o["edition"] for o in offers])
    cat = np.array([o["category"] for o in offers])
    games = np.array([o["game"] or "" for o in offers])
    players = np.array([o["gsis"] or "" for o in offers])
    weeks = np.array([o["week"] for o in offers])
    raw = np.array(
        [
            o["literal_provider"] if w.number(o["literal_provider"]) else np.nan
            for o in offers
        ]
    )
    stability = classify_stability(offers, w.gz_records(hist))
    public.mkdir(parents=True, exist_ok=True)
    arms = ["panels", "bands", "weekly", "stability", "components"]
    counts = Counter()
    primary = []
    with ExitStack() as stack:
        outputs = {}
        for key in arms:
            body = stack.enter_context((public / f"grid-{key}.ndjson.gz").open("wb"))
            outputs[key] = stack.enter_context(
                gzip.GzipFile(
                    filename="", fileobj=body, mode="wb", mtime=0, compresslevel=6
                )
            )

        def emit(key, row):
            outputs[key].write(w.encode(row))
            counts[key] += 1

        for edition in sorted(set(ed)):
            for category in w.CATS:
                ii = np.flatnonzero((ed == edition) & (cat == category))
                t, x, st, provider, gids, pids, week, roles = [
                    q[ii]
                    for q in (
                        target,
                        line,
                        state,
                        raw,
                        games,
                        players,
                        weeks,
                        stability,
                    )
                ]
                aligned = {k: np.take(v, ii, axis=2) for k, v in factor.items()}
                for axis, clock in enumerate(CLOCKS):
                    P, D, C = (aligned[key][axis] for key in ("P", "D", "C"))
                    allpoint = (P[0, :, 0] + C[0, :, 0]) * 0.5
                    allprob = (P[0, :, 1] + C[0, :, 1]) * 0.5
                    common = dict(edition=edition, category=category, clock=clock)
                    for n in (0, *range(2 if not axis else 3, 18)):
                        for kind, law in (
                            ("player", P),
                            ("defense", D),
                            ("comparable", C),
                        ):
                            comp = law[n]
                            supported = np.isfinite(comp[:, 0])
                            emit(
                                "components",
                                common
                                | dict(
                                    component=kind,
                                    window=n or "all",
                                    mean_effective_games=avg(comp[supported, 6]),
                                    mean_known_credits=avg(comp[supported, 2]),
                                    mean_eligible_credits=avg(comp[supported, 3]),
                                    mean_game_blocks=avg(comp[supported, 5]),
                                    **numeric_metrics(t, comp[:, 0], comp[:, 1], x),
                                ),
                            )
                    for pn, dn in designs(clock):
                        p, c, d = P[pn], C[dn], D[dn]
                        mp = (p[:, 0] + c[:, 0]) * 0.5
                        prob = (p[:, 1] + c[:, 1]) * 0.5
                        row = common | dict(
                            player_window=pn or "all", defense_window=dn or "all"
                        )
                        metrics = numeric_metrics(t, mp, prob, x)
                        matched, mask = paired(t, x, mp, prob, allpoint, allprob)
                        pp, _ = paired(t, x, mp, prob, p[:, 0], p[:, 1])
                        prov, _ = paired(t, x, mp, prob, provider)
                        sup = np.isfinite(mp)
                        scored = sup & np.isfinite(t)
                        summary = metrics | dict(
                            dnp=size(st == "statistical DNP"),
                            graded_dnp_with_forecast=size(
                                (st == "statistical DNP") & sup
                            ),
                            unknown=size(~np.isfinite(t) & (st != "statistical DNP")),
                            known_without_offensive_use=size(
                                st
                                == "known statistical outcome; offensive use unconfirmed"
                            ),
                            gate="qualified"
                            if np.any(sup)
                            else "no matching historical offers"
                            if len(ii) == 0
                            else "unavailable window or support",
                            scored_games=distinct(gids, scored),
                            scored_players=distinct(pids, scored),
                            scored_weeks=sorted(np.unique(week[scored]).tolist()),
                            eligible_games=len(np.unique(gids)),
                            eligible_players=len(set(pids) - {""}),
                            matched_all=matched,
                            matched_player=pp,
                            matched_provider=prov,
                            neutral_binary_brier=0.25 if np.any(scored) else None,
                            mean_player_effective_games=avg(p[sup, 6]),
                            mean_defense_effective_games=avg(c[sup, 6]),
                        )
                        emit("panels", row | summary)
                        if edition == "original_preslate" and pn == dn and pn in (4, 8):
                            primary.append(
                                interval_entry(
                                    row, mask, prob, allprob, t, x, gids, week
                                )
                            )
                        if edition == "original_preslate":
                            for level in STABILITY:
                                group = roles == level
                                select = mask & group
                                if np.any(group):
                                    delta = matched_brier(t, x, prob, allprob, select)
                                    emit(
                                        "stability",
                                        row
                                        | dict(
                                            snap_change=level,
                                            eligible=size(group),
                                            supported=size(group & sup),
                                            **delta,
                                        ),
                                    )
                            if pn == dn:
                                for wk in sorted(set(week)):
                                    group = week == wk
                                    emit(
                                        "weekly",
                                        row
                                        | dict(
                                            week=int(wk),
                                            **numeric_metrics(
                                                t[group],
                                                mp[group],
                                                prob[group],
                                                x[group],
                                            ),
                                        ),
                                    )
                        pc, dc = aligned["PB"][axis, pn], aligned["DB"][axis, dn]
                        band_ids = np.where((pc >= 0) & (dc >= 0), pc * 3 + dc, 9)
                        individual = side(
                            aligned["band_player_over"][axis, pn]
                            - aligned["band_player_under"][axis, pn]
                        )
                        continuous = side(
                            (
                                aligned["band_player_mean"][axis, pn]
                                + aligned["band_defense_mean"][axis, dn]
                            )
                            * 0.5
                            - x
                        )
                        mixed = side(prob - 0.5)
                        literal = side(provider - x)
                        agreement = np.where(mixed == literal, mixed, 0)
                        sigma = np.sqrt(
                            (p[:, 7] ** 2 + c[:, 7] ** 2) * 0.5
                            + ((p[:, 0] - c[:, 0]) * 0.5) ** 2
                        )
                        dispersion = np.where(
                            np.abs(provider - x) > 0.5 * sigma, literal, 0
                        )
                        votes = (
                            individual,
                            side(d[:, 1] - 0.5),
                            side(c[:, 1] - 0.5),
                            mixed,
                            literal,
                            continuous,
                            agreement,
                            dispersion,
                        )
                        emit(
                            "bands",
                            row | dict(cells=band_stats(band_ids, t, x, st, votes)),
                        )
    result = dict(
        id=protocol["id"],
        registration_sha256=receipt["registration"],
        secondary_registration_sha256=w.digest(SECONDARY),
        labels_sha256=w.digest(labels_path),
        forecast_commitments=receipt,
        designs={c: len(designs(c)) for c in CLOCKS},
        case_order="edition, week, offer_id",
        original_editions={k: int(v) for k, v in Counter(ed).items()},
        public_results={
            k: dict(
                path=f"grid-{k}.ndjson.gz",
                rows=counts[k],
                sha256=w.digest(public / f"grid-{k}.ndjson.gz"),
            )
            for k in arms
        },
        band_order=[f"{a}/{b}" for a, b in product(BAND_ORDER, repeat=2)]
        + ["insufficient"],
        band_columns=BAND_COLUMNS,
        primary=primary,
        scores="Binary Brier scores Over vs Under on exact external half points conditional on positive offensive appearance; sum Brier is twice binary here. Natural-log loss retains impossible-event counts; null with positive zero_mass means infinity. Scored includes probability ties; decisions withhold ties. All earlier refers to the same season and forecast origin.",
        interpretation="Exposed 2026 development, two dependent archive editions. The 48 predeclared Brier contrasts have whole-game and whole-week intervals. Other grid, band and stability cells have exploratory descriptive status. No qualified match for anytime touchdown or exact chart-PPR, no market settlement, and no production admission.",
    )
    (public / "grid-results.json").write_bytes(w.encode(result))
    return result


def matched_brier(target, line, prob, base, mask):
    obs = (target[mask] > line[mask]).astype(float)
    a = (prob[mask] - obs) ** 2
    b = (base[mask] - obs) ** 2
    return dict(
        matched=size(mask),
        candidate_brier=avg(a),
        baseline_brier=avg(b),
        delta_brier=avg(a - b),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("intake", "private", "public"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args()
    result = score(args.intake, args.private, args.public)
    print(json.dumps(result["public_results"], sort_keys=True))
