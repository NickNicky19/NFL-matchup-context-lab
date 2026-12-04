"""Score frozen outcomes separately from research-tail attribution and reliability."""

from collections import defaultdict
from fractions import Fraction
import gzip
import hashlib
import json
import math

import numpy as np

from .peer_identity import team
from .s77_intake import PINS
from .s77_windows import CATS, digest, gz_records, number, put
from .s79_confidence import FORECAST, REG_SHA, SOURCE_METHODS, credited, registration


NATIVE = "audit3/shared-owner-exports/corrected-grade-bindings.ndjson"
METHODS = (
    "p75",
    "block_shrink4",
    "half_neutral",
    "earlier_category",
    "neutral",
    "player",
    "defense",
    "league",
    "player_shrink",
    "defense_shrink",
    "combined_shrink",
)
BINS = (
    ("below_50", 0, 50),
    ("50_60", 50, 60),
    ("60_70", 60, 70),
    ("70_80", 70, 80),
    ("80_90", 80, 90),
    ("90_100", 90, 101),
    ("at_least_80", 80, 101),
    ("at_least_85", 85, 101),
    ("at_least_90", 90, 101),
)


def rounded(x):
    return None if x is None or not math.isfinite(x) else round(float(x), 9)


def average(arr):
    return rounded(np.mean(arr)) if len(arr) else None


def interval(values, groups, minimum=3):
    """Unclipped cluster-delete jackknife interval for signed calibration error."""
    if not len(values):
        return None
    _, idx = np.unique(groups, return_inverse=True)
    counts = np.bincount(idx)
    if len(counts) < minimum:
        return None
    sums = np.bincount(idx, weights=values)
    leave = (np.sum(sums) - sums) / (len(idx) - counts)
    se = np.sqrt((len(counts) - 1) * np.mean((leave - np.mean(leave)) ** 2))
    return [
        rounded(x) for x in (np.mean(values) - 1.96 * se, np.mean(values) + 1.96 * se)
    ]


def bootstrap(d, groups):
    _, idx = np.unique(groups, return_inverse=True)
    sums = np.bincount(idx, weights=d)
    counts = np.bincount(idx)
    k = len(counts)
    if k < 3:
        return None
    rng = np.random.default_rng(7905)
    replicates = []
    for _ in range(40):
        draw = rng.integers(k, size=(250, k))
        replicates.extend(sums[draw].sum(axis=1) / counts[draw].sum(axis=1))
    q = np.quantile(replicates, [0.025, 0.975, 0.025 / 3, 1 - 0.025 / 3])
    return dict(
        clusters=k,
        marginal95=[rounded(x) for x in q[:2]],
        family95=[rounded(x) for x in q[2:]],
    )


def midrank_auc(p, y):
    """Ties contribute half a concordance. Higher probability means Over."""
    pos = int(np.sum(y))
    neg = len(y) - pos
    if not pos or not neg:
        return None
    _, idx = np.unique(p, return_inverse=True)
    positives = np.bincount(idx, weights=y)
    negatives = np.bincount(idx) - positives
    return rounded(
        np.sum(positives * (np.cumsum(negatives) - 0.5 * negatives)) / (pos * neg)
    )


def probability_metrics(p, y):
    if not len(p):
        return dict(
            binary_brier=None,
            log_loss=None,
            log_loss_state="unavailable",
            auc=None,
            mean_p_over=None,
            observed_over=None,
            calibration_in_large=None,
            calibration_intercept=None,
            calibration_slope=None,
            zero_mass_misses=0,
        )
    y = np.asarray(y, dtype=float)
    mass = np.where(y == 1, p, 1 - p)
    zeros = int(np.sum(mass == 0))
    mu_p, mu_y = np.mean(p), np.mean(y)
    spread = np.sum((p - mu_p) ** 2)
    slope = np.sum((p - mu_p) * (y - mu_y)) / spread if spread > 1e-18 else None
    return dict(
        binary_brier=rounded(np.mean((p - y) ** 2)),
        log_loss=None if zeros else rounded(-np.mean(np.log(mass))),
        log_loss_state="infinite" if zeros else "finite",
        auc=midrank_auc(p, y),
        mean_p_over=rounded(mu_p),
        observed_over=rounded(mu_y),
        calibration_in_large=rounded(mu_y - mu_p),
        calibration_intercept=rounded(mu_y - slope * mu_p)
        if slope is not None
        else None,
        calibration_slope=rounded(slope),
        zero_mass_misses=zeros,
    )


def original_labels(evidence):
    path = evidence / NATIVE
    if digest(path) != PINS[NATIVE]:
        raise ValueError("Altered source of original native grades")
    index = {}
    with path.open() as src:
        for raw in src:
            r = json.loads(raw)
            key = (
                r["week"],
                r["nflverse_game"],
                str(r["espn_event"]),
                r["gsis_id"],
                r["position"],
                team(r["team"]),
                team(r["opponent"]),
                r["category"],
            )
            if key in index:
                raise ValueError("Duplicate player/game native credit")
            index[key] = r
    return index


def covered(archive, offers, evidence):
    rows = list(gz_records(archive))
    if [r["id"] for r in rows] != [r["offer_id"] for r in offers]:
        raise ValueError("Lost or duplicated original case")
    observed = {
        r["offer_id"]: r
        for r in gz_records(evidence / "section77/intake/labels.ndjson.gz")
    }
    original = original_labels(evidence)
    for r in rows:
        g = observed[r["id"]]
        key = tuple(
            r[k]
            for k in (
                "week",
                "game",
                "event",
                "player",
                "role",
                "team",
                "opponent",
                "category",
            )
        )
        n = original.get(key)
        yield dict(
            id=r["id"],
            actual=g["actual"],
            use=bool(credited(g)),
            state=g["state"],
            verified_zero=g["verified_zero"],
            revision=g["revision"],
            native_bound=n is not None,
            native=n["original_literal"] if n else None,
            original_native_grade_sha256=n["original_native_grade_sha256"]
            if n
            else None,
        )


class Frames:
    def __init__(self, forecasts, labels, original_sides=None):
        original_sides = original_sides or {}
        self.rows = forecasts
        self.grades = labels
        self.common = np.array([r["common"] for r in forecasts])
        for col in ("category", "week", "game", "player", "role"):
            setattr(self, col, np.array([r[col] or "" for r in forecasts]))
        self.line = np.array([r["line"] for r in forecasts])
        self.actual = np.array([g["actual"] for g in labels], dtype=float)
        self.dnp = np.array([g["state"] == "statistical DNP" for g in labels])
        self.native = np.array([g["native"] for g in labels], dtype=float)
        self.native_bound = np.array([g["native_bound"] for g in labels])
        self.known = np.isfinite(self.actual)
        self.verified_zero = np.array([bool(g["verified_zero"]) for g in labels])
        self.proper = (
            np.array([g["use"] for g in labels])
            & self.known
            & (self.actual != self.line)
        )
        self.truth = (self.actual > self.line).astype(float)
        self.p, self.level, self.sides = {}, {}, {}
        for m in METHODS:
            probs, levels, sides = [], [], []
            for r in forecasts:
                pair = r["p"].get(m)
                if not pair:
                    probs.append(float("nan"))
                    levels.append(-1)
                    sides.append(0)
                    continue
                n, d = pair
                if not 0 <= n <= d or d <= 0:
                    raise ValueError("Invalid exact Over probability")
                probs.append(n / d)
                # Integer percent floors implement all predeclared cutoff intervals exactly.
                levels.append(100 * max(n, d - n) // d)
                direction = (2 * n > d) - (2 * n < d)
                if (r["id"], m) in original_sides:
                    original = original_sides[r["id"], m]
                    if original != direction and (
                        original != 0 or abs(n / d - 0.5) > 1e-12
                    ):
                        raise ValueError(
                            "Archived source direction differs from probability"
                        )
                    direction = original
                sides.append(direction)
            self.p[m], self.level[m], self.sides[m] = (
                np.array(probs),
                np.array(levels),
                np.array(sides),
            )


def population(c, mask):
    return dict(
        games=len(set(c.game[mask])),
        players=len(set(c.player[mask])),
        weeks=len(set(c.week[mask])),
    )


def panel(c, m, eligible, side):
    p, signs = c.p[m], c.sides[m]
    avail = eligible & np.isfinite(p)
    if side == "mixed":
        applicable = avail
    else:
        applicable = avail & ((signs == 1) if side == "over" else (signs == -1))
    issued = applicable & (signs != 0)
    graded = applicable & c.proper
    decided = issued & c.proper
    hit = c.truth == (signs == 1)
    return dict(
        eligible=int(np.sum(eligible)),
        available=int(np.sum(avail)),
        issued=int(np.sum(issued)),
        abstentions=int(np.sum(eligible & ~avail) + np.sum(avail & (signs == 0))),
        eligible_statistical_dnp=int(np.sum(eligible & c.dnp)),
        eligible_known=int(np.sum(eligible & c.known)),
        eligible_unknown=int(np.sum(eligible & ~c.known & ~c.dnp)),
        statistical_dnp=int(np.sum(applicable & c.dnp)),
        unknown=int(np.sum(applicable & ~c.known & ~c.dnp)),
        known=int(np.sum(applicable & c.known)),
        use_unconfirmed=int(np.sum(applicable & c.known & ~c.proper)),
        graded=int(np.sum(graded)),
        decisions=int(np.sum(decided)),
        wins=int(np.sum(decided & hit)),
        losses=int(np.sum(decided & ~hit)),
        accuracy=average(hit[decided]),
        **population(c, graded),
        **probability_metrics(p[graded], c.truth[graded]),
    )


def reliability(c, m, scope, group, lo, hi):
    signs, p = c.sides[m], c.p[m]
    active = scope & (signs != 0) & (c.level[m] >= lo) & (c.level[m] < hi)
    grade = active & c.proper
    conf = np.maximum(p, 1 - p)
    hit = c.truth == (signs == 1)
    gap = hit[grade] - conf[grade]
    return dict(
        group=group,
        eligible=int(np.sum(scope)),
        issued=int(np.sum(active)),
        graded=int(np.sum(grade)),
        **population(c, grade),
        wins=int(np.sum(grade & hit)),
        accuracy=average(hit[grade]),
        mean_issued_confidence=average(conf[active]),
        mean_confidence=average(conf[grade]),
        gap=average(gap),
        game_interval=interval(gap, c.game[grade], 4),
        week_interval=interval(gap, c.week[grade], 3),
        statistical_dnp=int(np.sum(active & c.dnp)),
        unknown=int(np.sum(active & ~c.known & ~c.dnp)),
        use_unconfirmed=int(np.sum(active & c.known & ~c.proper)),
    )


def pair(c, reference):
    a, b = c.p["block_shrink4"], c.p[reference]
    mask = c.common & c.proper & np.isfinite(a) & np.isfinite(b)
    base = c.truth[mask]
    da, db = (a[mask] - base) ** 2, (b[mask] - base) ** 2
    d = da - db
    return dict(
        candidate="block_shrink4",
        reference=reference,
        eligible=int(np.sum(c.common)),
        graded=int(np.sum(mask)),
        **population(c, mask),
        candidate_brier=average(da),
        reference_brier=average(db),
        delta=average(d),
        game_interval=bootstrap(d, c.game[mask]),
        week_interval=bootstrap(d, c.week[mask]),
    )


def dimensions(row, grade):
    f = row["features"]
    ess = f["game_ess"]
    p, d = (Fraction(*row["p"][k]) for k in ("player", "defense"))
    bias = f["earlier_provider_sign"]
    pe = f["personal_mean"] - row["line"]
    sign = Fraction(*row["p"]["p75"]) - Fraction(1, 2)
    return dict(
        all="all",
        category=row["category"],
        role=row["role"],
        original_direction="over" if sign > 0 else "under" if sign < 0 else "tie",
        effective_donor_games="at most 5"
        if ess <= 5
        else "over 5 to 8"
        if ess <= 8
        else "over 8",
        shared_donor_games="yes" if f["overlapping_games"] else "no",
        same_athlete_game="yes" if f["overlapping_appearances"] else "no",
        shared_athlete="yes" if f["shared_athletes"] else "no",
        own_extreme="yes" if p in (0, 1) else "no",
        defense_extreme="yes" if d in (0, 1) else "no",
        component_direction=f["component_direction"],
        personal_point_agreement="tie"
        if pe == 0 or sign == 0
        else "agree"
        if pe * sign > 0
        else "disagree",
        mean_median_straddle="yes" if f["mean_median_different_directions"] else "no",
        workload_history=f["snap_stability"],
        earlier_provider_bias=bias,
        player_variability="zero" if f["personal_sd"] == 0 else "positive",
        grade_state=grade["state"],
        postgrade_production="unknown"
        if not number(grade["actual"])
        else "verified zero"
        if grade["verified_zero"]
        else "nonzero",
    )


def diagnostics(c):
    flags = defaultdict(list)
    for i, (r, g) in enumerate(zip(c.rows, c.grades)):
        if r["common"]:
            for dim, value in dimensions(r, g).items():
                flags[dim, value].append(i)
    result = []
    summaries = []
    for pop, mask in (
        ("common", c.common),
        ("original_90", c.common & (c.level["p75"] >= 90)),
    ):
        for (dim, key), idx in sorted(flags.items()):
            group = np.zeros(len(c.rows), dtype=bool)
            group[idx] = True
            scope = mask & group
            r = reliability(c, "p75", scope, "issued", 50, 101)
            result.append(dict(population=pop, dimension=dim, stratum=key, **r))
        # Independent descriptive support summary for graded, issued source selections.
        ids = np.flatnonzero(mask & c.proper & (c.sides["p75"] != 0))
        for cat in ("all", *CATS):
            chosen = ids if cat == "all" else ids[c.category[ids] == cat]
            for col in (
                "personal_sd",
                "opponent_sd",
                "personal_mean",
                "personal_median",
            ):
                values = [c.rows[i]["features"][col] for i in chosen]
                summaries.append(
                    dict(
                        population=pop,
                        field=col,
                        category=cat,
                        graded=len(values),
                        mean=average(values),
                        median=rounded(np.median(values)) if values else None,
                    )
                )
        for col in (
            "game_ess",
            "player_ess",
            "appearance_ess",
            "personal_games",
            "defensive_games",
            "defensive_peers",
            "unique_donor_games",
            "overlapping_games",
            "overlapping_appearances",
        ):
            values = [c.rows[i]["features"][col] for i in ids]
            summaries.append(
                dict(
                    population=pop,
                    field=col,
                    graded=len(values),
                    mean=average(values),
                    median=rounded(np.median(values)),
                )
            )
    return result, summaries


def matched_grades(c, mask):
    has_literal = mask & np.isfinite(c.native)
    matched = has_literal & c.proper
    native_decisive = matched & (c.native != c.line)
    truth = c.native[native_decisive] > c.line[native_decisive]
    new = c.truth[native_decisive]
    p = c.p["p75"][native_decisive]
    direction = c.sides["p75"][native_decisive]
    return dict(
        eligible=int(np.sum(mask)),
        with_predecessor_binding=int(np.sum(mask & c.native_bound)),
        native_numeric=int(np.sum(has_literal)),
        current_qualified=int(np.sum(mask & c.proper)),
        current_only_qualified=int(np.sum(mask & c.proper & ~has_literal)),
        current_only_verified_zeros=int(
            np.sum(mask & c.proper & ~has_literal & c.verified_zero)
        ),
        current_only_verified_nonzeros=int(
            np.sum(mask & c.proper & ~has_literal & ~c.verified_zero)
        ),
        matched=int(np.sum(native_decisive)),
        changed_values=int(np.sum(c.native[matched] != c.actual[matched])),
        changed_exact_line_decisions=int(np.sum(truth != new)),
        matched_native=probability_metrics(p, truth),
        matched_current=probability_metrics(p, new),
        matched_decided=int(np.sum(direction != 0)),
        native_hits=int(np.sum((direction != 0) & ((direction == 1) == truth))),
        current_hits=int(np.sum((direction != 0) & ((direction == 1) == new))),
    )


def validate_forecast(path):
    # Commit to the logical NDJSON to also permit differently compressed cold copies.
    original = "0fc5c8c02db915c88eefabb8e71775742d483588df5881f1654f9fb28905f0c3"
    with gzip.open(path, "rb") as reader:
        if hashlib.file_digest(reader, "sha256").hexdigest() != original:
            raise ValueError("Changed original confidence case or forecast")


def score(args, offers):
    forecast_path = args.private / FORECAST
    validate_forecast(forecast_path)
    rows = list(gz_records(forecast_path))
    labels = list(covered(forecast_path, offers, args.evidence))
    put(args.private / "grades.ndjson.gz", labels, immutable=True)
    # The saved Section 77 controls declare a tolerance for ties. Preserve their
    # directions even where a stored decimal probability is one ULP from one half.
    side_map = {"over": 1, "under": -1, "abstain": 0}
    original_sides = {
        (cid, SOURCE_METHODS[name]): side_map[side]
        for cid, name, _, p, _, _, side, _ in gz_records(
            args.evidence / "section78/mixtures" / FORECAST
        )
        if name in SOURCE_METHODS and p is not None
    }
    c = Frames(rows, labels, original_sides)
    panels, reliabilities = [], []
    for m in METHODS:
        for cat in ("all", *CATS):
            cat_mask = c.common if cat == "all" else c.common & (c.category == cat)
            for week in (0, *range(5, 13)):
                mask = cat_mask if not week else cat_mask & (c.week == week)
                for side in ("mixed", "over", "under"):
                    panels.append(
                        dict(
                            method=m,
                            category=cat,
                            week=week,
                            side=side,
                            **panel(c, m, mask, side),
                        )
                    )
            for group, lo, hi in BINS:
                reliabilities.append(
                    dict(
                        method=m,
                        category=cat,
                        **reliability(c, m, cat_mask, group, lo, hi),
                    )
                )
    same_tail = c.common & (c.level["p75"] >= 90)
    counts = {}
    for name, scope in (("common", c.common), ("original_90", same_tail)):
        keys = [
            (row["player"], row["game"], row["category"], row["line"])
            for i, row in enumerate(c.rows)
            if scope[i] and c.proper[i]
        ]
        counts[name] = dict(
            graded=len(keys),
            distinct_player_games=len({key[:2] for key in keys}),
            distinct_player_game_categories=len({key[:3] for key in keys}),
            distinct_athlete_event_category_thresholds=len(set(keys)),
        )
    diagnostics_rows, support_rows = diagnostics(c)
    results = dict(
        registration_sha256=REG_SHA,
        freeze_sha256=digest(forecast_path),
        labels_sha256=digest(args.private / "grades.ndjson.gz"),
        inputs=registration()["source_sha256"] | {NATIVE: PINS[NATIVE]},
        scope="2026 exposed W5–12 original board offers. Common source law and literal provider availability gives W6–12. Positive-use statistical outcomes; native and corrected grades are grade-only. No authenticated market/settlement comparison.",
        universe=dict(
            offers=len(rows),
            common=int(np.sum(c.common)),
            graded=int(np.sum(c.common & c.proper)),
            dnp=int(np.sum(c.common & c.dnp)),
            unresolved=int(np.sum(c.common & ~c.dnp & ~c.known)),
            use_unconfirmed=int(np.sum(c.common & c.known & ~c.proper)),
        ),
        metrics="Binary Over Brier; natural log loss; infinite loss stored explicitly. Calibration intercept and slope describe linear probability moments, not a trained or logit recalibration. Unweighted original offer rows, repeated football outcomes and same-game dependence retained. All confidence gaps are observed hit rate minus mean confidence on the same graded selections. Intervals on gaps are two-sided 95% whole-game and whole-week delete-one-cluster normal jackknife; small block counts limit inference. Primary paired Brier differences use 10,000 resampled whole clusters, 95% intervals adjusted over three planned comparisons. Secondary diagnostics descriptive. Magnitudes of raw variation are only comparable within category.",
        panels=panels,
        reliability=reliabilities,
        diagnostics=diagnostics_rows,
        support=support_rows,
        independent_identities=counts,
        original_tail_matched=[
            dict(
                method=m,
                **panel(c, m, same_tail, "mixed"),
                mean_confidence=average(
                    np.maximum(c.p[m], 1 - c.p[m])[same_tail & c.proper]
                ),
            )
            for m in METHODS
        ],
        paired=[pair(c, m) for m in ("p75", "neutral", "earlier_category")],
        matched_grades={
            k: matched_grades(c, mask)
            for k, mask in (
                ("common", c.common),
                ("original_90", c.common & (c.level["p75"] >= 90)),
            )
        },
    )
    args.public.parent.mkdir(parents=True, exist_ok=True)
    args.public.write_text(
        json.dumps(results, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    )
    print(
        json.dumps(
            {
                "public_sha256": digest(args.public),
                "universe": results["universe"],
                "paired": results["paired"],
            }
        )
    )
