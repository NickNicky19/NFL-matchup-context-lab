"""Calculate registered October maximum-law scores and first-six policies from private sufficient records."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .s77_windows import digest, encode, gz_records
from .s83_max import (
    COUNT,
    EMPIRICAL,
    PLAYER,
    LEAGUE,
    NEUTRAL,
    METHODS,
    PROTOCOL,
    ROLES,
    protocol,
)

SCOPES = (
    "WR/TE longest reception",
    "WR longest reception",
    "TE longest reception",
    "QB longest completion",
    "RB longest rush",
)
MASKS = ("matched maximum support", "full with player fallback")
REFS = (EMPIRICAL, PLAYER, LEAGUE, NEUTRAL)
GRADE_STATES = ("over", "under", "unknown", "dnp", "push")


def selected_scope(row, scope):
    return (
        row["position"] in ("WR", "TE")
        if scope == SCOPES[0]
        else row["position"] == scope.split()[0]
    )


def effective(row, method, mask):
    if mask == MASKS[0] and row["support"] != "qualified":
        return None
    if method in row["values"]:
        return method
    if method in (COUNT, EMPIRICAL) and mask == MASKS[1] and PLAYER in row["values"]:
        return PLAYER
    return None


def blocks():
    return defaultdict(lambda: [0.0, 0])


@lru_cache(maxsize=45)
def resamples(n):
    rng = np.random.default_rng(83031)
    idx = rng.integers(0, n, size=(10000, n))
    return np.stack([(idx == i).sum(axis=1) for i in range(n)], axis=1)


def interval(block_values, multiple=1):
    if len(block_values) < 2:
        return None
    arr = np.array([block_values[i] for i in sorted(block_values)], dtype=float)
    samples = resamples(len(arr))
    d = (samples @ arr[:, 0]) / (samples @ arr[:, 1])
    a = 0.025 / multiple
    return np.quantile(d, [a, 1 - a]).tolist()


def event_key(row):
    return row["event"], row["athlete"], row["category"]


def auc(pairs):
    buckets = defaultdict(lambda: [0.0, 0.0])
    for p, y, weight in pairs:
        buckets[p][y] += weight
    total_pos = sum(w[1] for w in buckets.values())
    total_neg = sum(w[0] for w in buckets.values())
    if not total_pos or not total_neg:
        return None
    prev = concordant = 0.0
    for p, (neg, pos) in sorted(buckets.items()):
        concordant += pos * (prev + neg / 2)
        prev += neg
    return concordant / (total_pos * total_neg)


def summarize(full, scope, mask, method):
    sub = [(r, e) for r in full if (e := effective(r, method, mask)) is not None]
    graded = [(r, e) for r, e in sub if r["state"] in ("over", "under")]
    copies = Counter(event_key(r) for r, _ in graded)
    bins = [dict(terms=0, weight=0.0, pr=0.0, hits=0.0) for _ in range(5)]
    scores = labels = confidence = loss = point_weight = abs_total = sd_total = bias = (
        0.0
    )
    inf_events = set()
    infinite = exact_zero = exact_one = 0
    roc = []
    for r, e in graded:
        p = r["values"][e]
        y = int(r["state"] == "over")
        w = 1 / copies[event_key(r)]
        z = float(p)
        j = min(4, int(p * 5))
        b = bins[j]
        b["terms"] += 1
        b["weight"] += w
        b["pr"] += w * z
        b["hits"] += w * y
        scores += w * (z - y) ** 2
        labels += w * y
        confidence += w * z
        assigned = p if y else 1 - p
        if assigned:
            loss -= w * math.log(float(assigned))
        else:
            infinite += 1
            inf_events.add(event_key(r))
        exact_zero += p == 0
        exact_one += p == 1
        roc.append((p, y, w))
        if e in r["point_errors"]:
            err = r["point_errors"][e]
            point_weight += w
            abs_total += w * abs(err)
            sd_total += w * err**2
            bias += w * err
    states = Counter(r["state"] for r, _ in sub)
    m = len(copies)
    n = len(graded)
    summary = dict(
        category=scope,
        mask=mask,
        method=method,
        eligible=len(full),
        supported=len(sub),
        matched=n,
        abstained=len(full) - len(sub),
        events=m,
        athletes=len({r["athlete"] for r, e in graded}),
        games=len({r["event"] for r, e in graded}),
        weeks=sorted({r["week"] for r, e in graded}),
        selection_side="over",
        conditional_on="positive offensive appearance with a credited qualifying play",
        more=states["over"],
        below=states["under"],
        unknown=states["unknown"],
        dnp=states["dnp"],
        push=states["push"],
        direct_maximum_terms=sum(r["support"] == "qualified" for r, e in sub),
        maximum_fallback_terms=sum(e != method for r, e in sub),
        prior_season_league_fallback_terms=sum(
            r["previous_player_fallback"] for r, e in sub if e == PLAYER
        ),
        forecast_coverage=len(sub) / len(full) if full else None,
        outcome_coverage=n / len(sub) if sub else None,
        binary_brier=scores / m if m else None,
        log_loss=loss / m if m and not infinite else None,
        log_loss_infinite=bool(infinite),
        zero_mass_failures=infinite,
        zero_mass_events=len(inf_events),
        predicted_zero=exact_zero,
        predicted_one=exact_one,
        predicted_over=confidence / m if m else None,
        observed_over=labels / m if m else None,
        probability_bias=(confidence - labels) / m if m else None,
        binary_auc=auc(roc),
        mae=abs_total / point_weight if point_weight else None,
        rmse=math.sqrt(sd_total / point_weight) if point_weight else None,
        bias=bias / point_weight if point_weight else None,
    )
    calibration = [
        dict(
            category=scope,
            mask=mask,
            method=method,
            interval=[j / 5, (j + 1) / 5],
            right_closed=j == 4,
            terms=b["terms"],
            event_weight=b["weight"],
            predicted_over=b["pr"] / b["weight"] if b["weight"] else None,
            observed_over=b["hits"] / b["weight"] if b["weight"] else None,
        )
        for j, b in enumerate(bins)
    ]
    return summary, calibration


def brier_effect(full, scope, mask, reference):
    data = defaultdict(list)
    for row in full:
        chal = effective(row, COUNT, mask)
        ref = effective(row, reference, mask)
        if not chal or not ref or row["state"] not in ("over", "under"):
            continue
        y = int(row["state"] == "over")
        data[(row["week"], *event_key(row))].append(
            (
                (float(row["values"][chal]) - y) ** 2,
                (float(row["values"][ref]) - y) ** 2,
            )
        )
    games = blocks()
    weeks = blocks()
    avgs = []
    terms = 0
    for (week, game, ath, cat), pair in sorted(data.items()):
        c, r = map(lambda vals: math.fsum(vals) / len(vals), zip(*pair))
        terms += len(pair)
        avgs.append((c, r))
        for dest, id_ in [(games, game), (weeks, week)]:
            dest[id_][0] += c - r
            dest[id_][1] += 1
    n = len(avgs)
    m = 4 if scope == SCOPES[0] and mask == MASKS[0] else 1
    c, r = [math.fsum(x) / n for x in zip(*avgs)] if n else (None, None)
    return dict(
        category=scope,
        mask=mask,
        endpoint="binary Brier",
        stage="paired probability",
        challenger=COUNT,
        reference=reference,
        challenger_loss=c,
        reference_loss=r,
        delta=c - r if n else None,
        eligible=len(full),
        matched=terms,
        events=n,
        games=len(games),
        athletes=len({row[2] for row in data}),
        weeks=sorted(weeks),
        multiple=m,
        confidence=1 - 0.05 / m,
        game_interval=interval(games, m),
        week_interval=interval(weeks, m),
    )


def rank_boards(full, mask, method, policy):
    boards = defaultdict(list)
    for row in full:
        eligible = boards[row["book"], row["event"], row["week"]]
        used = effective(row, method, mask)
        if used is None:
            continue
        p = row["values"][used]
        if policy == "complete Over" and p <= Fraction(1, 2):
            continue
        eligible.append((-p, row["tie"], row))
    ranked = {}
    for k, cands in sorted(boards.items()):
        members = []
        seen = set()
        for _, _, r in sorted(cands, key=lambda t: t[:2]):
            if r["athlete"] in seen:
                continue
            seen.add(r["athlete"])
            members.append(r)
            if len(members) == 6:
                break
        ranked[k] = (members, len(cands))
    return ranked


def list_stats(boards, full, scope, mask, method, policy, book):
    rows = [r for sel, _ in boards.values() for r in sel]
    g = Counter(r["state"] for r in rows)
    req = 6 * len(boards)
    win = g["over"]
    loss = g["under"]
    dec = win + loss
    return dict(
        category=scope,
        method=method,
        mask=mask,
        stage=policy,
        book=book,
        side="over",
        boards=len(boards),
        eligible=len(full),
        candidate_presentations=sum(n for _, n in boards.values()),
        requested=req,
        filled=len(rows),
        wins=win,
        losses=loss,
        decided=dec,
        unknown=g["unknown"],
        dnp=g["dnp"],
        push=g["push"],
        unfilled=req - len(rows),
        wins_per_slot=win / req if req else None,
        decided_accuracy=win / dec if dec else None,
        confirmed_win_bounds=[win, win + g["unknown"]],
        forecast_coverage=len(rows) / req if req else None,
        outcome_coverage=dec / len(rows) if rows else None,
        completely_filled=sum(len(rr) == 6 for rr, _ in boards.values()),
        completely_graded=sum(
            len(rr) == 6 and all(r["state"] in ("over", "under") for r in rr)
            for rr, _ in boards.values()
        ),
        all_six=sum(
            len(rr) == 6 and all(r["state"] == "over" for r in rr)
            for rr, _ in boards.values()
        ),
        athletes=len({r["athlete"] for r in rows}),
        games=len({r["event"] for r in rows}),
        weeks=sorted({r["week"] for r in rows}),
        denominator_games=len({g for b, g, w in boards}),
        denominator_weeks=sorted({w for b, g, w in boards}),
    )


def selection_effect(sets, scope, mask, policy, ref, book):
    games = blocks()
    weeks = blocks()
    overlap = unique_c = unique_r = diff = low = high = order_change = member_change = 0
    for board, (members, _) in sets[COUNT].items():
        b, g, w = board
        if book != "all sampled books" and b != book:
            continue
        c = {r["case"]: r for r in members}
        q = {r["case"]: r for r in sets[ref][board][0]}
        order_change += list(c) != list(q)
        member_change += c.keys() != q.keys()
        cc = c.keys() - q.keys()
        rr = q.keys() - c.keys()
        overlap += len(c.keys() & q.keys())
        unique_c += len(cc)
        unique_r += len(rr)
        d = sum(c[i]["state"] == "over" for i in cc) - sum(
            q[i]["state"] == "over" for i in rr
        )
        diff += d
        low += d - sum(q[i]["state"] == "unknown" for i in rr)
        high += d + sum(c[i]["state"] == "unknown" for i in cc)
        for dest, k in [(games, g), (weeks, w)]:
            dest[k][0] += d
            dest[k][1] += 6
    n = sum(k[1] for k in games.values())
    return dict(
        category=scope,
        mask=mask,
        stage=policy,
        endpoint="confirmed Over wins per six requested slots",
        book=book,
        challenger=COUNT,
        reference=ref,
        requested=n,
        net_wins=diff,
        common_members=overlap,
        challenger_exclusive=unique_c,
        reference_exclusive=unique_r,
        changed_ordered_lists=order_change,
        changed_membership_lists=member_change,
        net_win_bounds=[low, high],
        delta=diff / n if n else None,
        games=len(games),
        weeks=sorted(weeks),
        game_interval=interval(games),
        week_interval=interval(weeks),
        multiple=1,
        confidence=0.95,
    )


def calculate(capsule):
    manifest = json.loads((capsule / "manifest.json").read_bytes())
    path = capsule / "statistics.ndjson.gz"
    if (
        manifest["protocol"] != PROTOCOL
        or manifest["source_lock"] != protocol()
        or digest(path) != manifest["case_statistics"]
    ):
        raise ValueError("Unverified maximum replay capsule")
    rows = list(gz_records(path))
    if len({r["case"] for r in rows}) != len(rows) or len(
        {r["tie"] for r in rows}
    ) != len(rows):
        raise ValueError("Duplicate case or tie order")
    for r in rows:
        if r["state"] not in GRADE_STATES or r["category"] != ROLES[r["position"]]:
            raise ValueError("Ineligible outcome or model target")
        r["values"] = {m: Fraction(p) for m, p in r["prob"].items()}
        if any(v < 0 or v > 1 for v in r["values"].values()):
            raise ValueError("Invalid binary law")
    scores = []
    effects = []
    selections = []
    reliability = []
    orders = []
    coverage = []
    for scope in SCOPES:
        full = [r for r in rows if selected_scope(r, scope)]
        unique = {event_key(r): r for r in full}
        pos = [r for r in unique.values() if r["support"] == "qualified"]
        coverage.append(
            dict(
                category=scope,
                eligible=len(full),
                events=len(unique),
                games=len({r["event"] for r in full}),
                weeks=sorted({r["week"] for r in full}),
                athletes=len({r["athlete"] for r in full}),
                native_support_terms=dict(
                    sorted(Counter(r["support"] for r in full).items())
                ),
                official_states=dict(sorted(Counter(r["state"] for r in full).items())),
                source_reasons=dict(
                    sorted(Counter(r["grade_basis"] for r in full).items())
                ),
                native_supported_events=len(pos),
                supported_history_states=dict(
                    signed_negative_present=sum(r["negative_plays"] > 0 for r in pos),
                    signed_zero_present=sum(r["zero_plays"] > 0 for r in pos),
                ),
                n_history_plays_range=[
                    min(r["prior_opportunities"] for r in pos),
                    max(r["prior_opportunities"] for r in pos),
                ]
                if pos
                else None,
            )
        )
        for mask in MASKS:
            for method in METHODS:
                s, b = summarize(full, scope, mask, method)
                scores.append(s)
                reliability.extend(b)
            effects.extend(brier_effect(full, scope, mask, r) for r in REFS)
            for policy in ("fixed-side Over", "complete Over"):
                ranked = {m: rank_boards(full, mask, m, policy) for m in METHODS}
                for m, boards in ranked.items():
                    orders.extend(
                        dict(
                            category=scope,
                            mask=mask,
                            method=m,
                            stage=policy,
                            book=b,
                            event=g,
                            week=w,
                            members=[r["case"] for r in mem],
                        )
                        for (b, g, w), (mem, _) in boards.items()
                    )
                    for book in [
                        "all sampled books",
                        *sorted({r["book"] for r in full}),
                    ]:
                        selected = (
                            boards
                            if book == "all sampled books"
                            else {k: v for k, v in boards.items() if k[0] == book}
                        )
                        source = (
                            full
                            if book == "all sampled books"
                            else [r for r in full if r["book"] == book]
                        )
                        selections.append(
                            list_stats(selected, source, scope, mask, m, policy, book)
                        )
                for book in ("all sampled books", "draftkings"):
                    effects.extend(
                        selection_effect(ranked, scope, mask, policy, r, book)
                        for r in REFS
                    )
    primary = [e for e in effects if e["multiple"] == 4]
    matched = next(
        s
        for s in scores
        if (s["mask"], s["category"], s["method"]) == (MASKS[0], SCOPES[0], COUNT)
    )
    gates = dict(
        at_least_fifty_graded_events=matched["events"] >= 50,
        at_least_eight_games=matched["games"] >= 8,
        two_weeks=len(matched["weeks"]) >= 2,
        finite_challenger_log_loss=not matched["log_loss_infinite"],
        practical_gain_against_all=all(
            e["delta"] is not None and e["delta"] <= -0.005 for e in primary
        ),
        favorable_adjusted_game_and_week_intervals=all(
            all(e[k] and e[k][1] < 0 for k in ("game_interval", "week_interval"))
            for e in primary
        ),
    )
    result = dict(
        schema="s83-maximum-actual-line/1",
        registration=PROTOCOL,
        locks=manifest,
        scope="October 2026 exposed game-specific sportsbook Over terms. No native payout, opposite side, authenticated original model clock, prospective validation or market no-vig reference.",
        requested_side="over",
        offer_rows=len(rows),
        matched_model_terms=sum(r["support"] == "qualified" for r in rows),
        coverage=coverage,
        scores=scores,
        reliability=reliability,
        effects=effects,
        selections=selections,
        orders_sha256=hashlib.sha256(encode(orders)).hexdigest(),
        ordered_lists=len(orders),
        decision=dict(
            gates=gates, propose_additional_future_shadow=all(gates.values())
        ),
        weighting="Absolute probabilities, numerical metrics and calibration are averaged within athlete/game/target and then equally across these events. Selection slots use their actual board-specific frequency and are paired/clustered across shared games and weeks.",
    )
    return result, orders


def site_data(report):
    effects = [
        r
        for r in report["effects"]
        if r["stage"] == "paired probability"
        or r["book"] in ("all sampled books", "draftkings")
    ]
    keys = {
        "category",
        "mask",
        "method",
        "eligible",
        "supported",
        "matched",
        "events",
        "athletes",
        "games",
        "weeks",
        "binary_brier",
        "log_loss",
        "log_loss_infinite",
        "zero_mass_failures",
        "predicted_over",
        "observed_over",
        "binary_auc",
        "mae",
        "rmse",
        "forecast_coverage",
        "outcome_coverage",
        "maximum_fallback_terms",
    }
    return dict(
        scores=[{k: v for k, v in r.items() if k in keys} for r in report["scores"]],
        effects=effects,
        selections=[
            r
            for r in report["selections"]
            if r["book"] in ("all sampled books", "draftkings")
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capsule", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--orders", type=Path)
    p.add_argument("--site", type=Path)
    args = p.parse_args()
    report, orders = calculate(args.capsule)
    args.out.write_bytes(encode(report))
    if args.site:
        args.site.write_bytes(encode(site_data(report)))
    if args.orders:
        args.orders.write_bytes(encode(orders))
