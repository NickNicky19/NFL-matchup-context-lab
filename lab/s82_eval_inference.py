"""Paired comparisons retaining whole-game and whole-week dependence."""

from collections import defaultdict
from fractions import Fraction
import numpy as np

from .s81a_recovered_score import scopes
from .s81_saved_scores import group_loss_bounds


def interval(groups, slots=None, multiple=1):
    if len(groups) < 2:
        return None
    values = np.asarray([v for _, v in sorted(groups.items())], dtype=float)
    rng = np.random.default_rng(81051)
    draws = values[rng.integers(len(values), size=(10000, len(values)))].sum(axis=1)
    denominator = slots if slots is not None else draws[:, 1]
    return np.quantile(
        draws[:, 0] / denominator, [0.025 / multiple, 1 - 0.025 / multiple]
    ).tolist()


def brier_pair(rows, labels, reference, challenger, multiple):
    contributions = []

    def loss(r, m, y):
        p = Fraction(1, 2) if m == "neutral" else Fraction(r["laws"][m][2])
        return float((p - y) ** 2)

    for r in rows:
        state = labels[r["case"]]["state"]
        if Fraction(r["law_threshold"]).denominator == 1 or state not in (
            "over",
            "under",
            "attained",
            "missed",
        ):
            continue
        if any(m != "neutral" and m not in r["laws"] for m in (challenger, reference)):
            continue
        y = int(state in ("over", "attained"))
        contributions.append((r, loss(r, reference, y), loss(r, challenger, y)))
    return contributions


def brier_summary(contributions, multiple):
    game = defaultdict(lambda: [0.0, 0])
    week = defaultdict(lambda: [0.0, 0])
    for r, a, b in contributions:
        for groups, k in ((game, r["event"]), (week, r["week"])):
            groups[k][0] += b - a
            groups[k][1] += 1
    n = len(contributions)
    a = sum(i[1] for i in contributions) / n if n else None
    b = sum(i[2] for i in contributions) / n if n else None
    return dict(
        matched=n,
        reference_brier=a,
        challenger_brier=b,
        delta=b - a if n else None,
        game_interval=interval(game, multiple=multiple),
        week_interval=interval(week, multiple=multiple),
        multiplicity=multiple,
        **scopes([r for r, _, _ in contributions]),
    )


def list_pair(orders, labels, lookup, reference, challenger, multiple):
    by_week = defaultdict(dict)
    for o in orders:
        by_week[o["week"]][o["method"]] = set(map(tuple, o["members"]))
    low = high = net = shared = exclusive_a = exclusive_b = athlete_shared = (
        changed_side
    ) = 0
    games = defaultdict(lambda: [0, 0])
    weeks = {}
    union = set()
    for w, pair in sorted(by_week.items()):
        a, b = pair[challenger], pair[reference]
        states = {i: labels[i]["state"] for i, _ in a | b}
        d, lower, upper = group_loss_bounds(a, b, states)
        shared += len(a & b)
        exclusive_a += len(a - b)
        exclusive_b += len(b - a)
        athlete_shared += len(
            {lookup[i]["athlete"] for i, _ in a} & {lookup[i]["athlete"] for i, _ in b}
        )
        changed_side += sum(
            (i, "under" if side == "over" else "over") in b for i, side in a
        )
        net += d
        low += lower
        high += upper
        weeks[w] = [d, 1]
        for i, s in a | b:
            union.add(i)
            games[lookup[i]["event"]][0] += (int((i, s) in a) - int((i, s) in b)) * int(
                states[i] == s
            )
    slots = 6 * len(weeks)
    if sum(z[0] for z in games.values()) != net:
        raise ValueError("Game contributions differ from weekly accounting")
    return dict(
        requested=slots,
        net_wins=net,
        net_unknown_bounds=[low, high],
        delta=net / slots if slots else None,
        overlap=shared,
        athlete_overlap=athlete_shared,
        challenger_only=exclusive_a,
        reference_only=exclusive_b,
        opposite_same_offer=changed_side,
        game_interval=interval(games, slots, multiple),
        week_interval=interval(weeks, slots, multiple),
        multiplicity=multiple,
        **scopes([lookup[i] for i in union]),
    )


def cross_book(contributions):
    events = defaultdict(list)
    for r, a, b in contributions:
        events[r["event"], r["athlete"], r["category"], r["period"]].append((r, a, b))
    averaged = [
        (v[0][0], sum(s[1] for s in v) / len(v), sum(s[2] for s in v) / len(v))
        for v in events.values()
    ]
    return brier_summary(averaged, 1) | dict(
        matched_book_terms=len(contributions),
        distinct_books=len({r["book"] for r, _, _ in contributions}),
    )
